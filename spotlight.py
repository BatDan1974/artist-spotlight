#!/usr/bin/env python3
"""BatDan daily Artist Spotlight for Instagram.

Mon-Sat: a random cover by that day's artist (from Comic Vine) on a branded card.
Sunday:  the next piece from your own comic art / sketch cover collection.

Commands
  python spotlight.py prepare [--date YYYY-MM-DD] [--force]   build today's card + caption
  python spotlight.py publish                                  post today's card to Instagram
  python spotlight.py preview --date YYYY-MM-DD --cover-file X  offline test render
  python spotlight.py refresh-token                            print a refreshed IG token
"""
from __future__ import annotations

import argparse
import csv
import html
import io
import json
import os
import random
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent
FONTS = ROOT / "assets" / "fonts"
DATA = ROOT / "data"
POSTS = ROOT / "public" / "posts"
COLLECTION = ROOT / "collection"
HISTORY = DATA / "history.json"
CV_BASE = "https://comicvine.gamespot.com/api"
UA = {"User-Agent": "BatDan-Artist-Spotlight/1.0 (+https://github.com/BatDan1974)"}
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_NAMES = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"]

# BatDan look, shared with the Hellblazer countdown cards
W, H = 1080, 1350
BG_TOP, BG_BOTTOM = (6, 9, 14), (13, 27, 42)
WHITE = (242, 245, 248)
MUTED = (138, 151, 166)
BLUE = (23, 150, 210)
GOLD = (255, 200, 61)
PANEL = (15, 26, 39)
PANEL_LINE = (31, 51, 71)

# Colour themes. "theme" in config.json picks one; "midnight" is the original Hellblazer-style look.
THEMES = {
    "midnight": dict(BG_TOP=(6, 9, 14), BG_BOTTOM=(13, 27, 42), MUTED=(138, 151, 166), BLUE=(23, 150, 210),
                     GOLD=(255, 200, 61), PANEL=(15, 26, 39), PANEL_LINE=(31, 51, 71)),
    "batdan-blue": dict(BG_TOP=(8, 52, 128), BG_BOTTOM=(18, 110, 196), MUTED=(190, 214, 240), BLUE=(255, 200, 61),
                        GOLD=(255, 200, 61), PANEL=(10, 45, 110), PANEL_LINE=(60, 120, 200)),
    "crimson": dict(BG_TOP=(92, 6, 18), BG_BOTTOM=(176, 20, 34), MUTED=(245, 190, 190), BLUE=(255, 206, 70),
                    GOLD=(255, 206, 70), PANEL=(80, 6, 16), PANEL_LINE=(150, 40, 50)),
    "pop-purple": dict(BG_TOP=(40, 10, 80), BG_BOTTOM=(118, 32, 160), MUTED=(214, 190, 240), BLUE=(255, 222, 0),
                       GOLD=(255, 222, 0), PANEL=(36, 10, 70), PANEL_LINE=(110, 60, 160)),
}


def apply_theme(name: str | None) -> None:
    globals().update(THEMES.get(name or "midnight", THEMES["midnight"]))


def load_themed_config() -> dict:
    cfg = load_config()
    apply_theme(cfg.get("theme"))
    return cfg
ANTON, BOLD, SEMI, MED, ITALIC = (
    "Anton-Regular.ttf", "FiraSans-Bold.ttf", "FiraSans-SemiBold.ttf", "FiraSans-Medium.ttf", "FiraSans-Italic.ttf",
)


# --------------------------------------------------------------------------- small helpers

def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_config() -> dict:
    return load_json(ROOT / "config.json", {})


def today_for(cfg: dict, override: str | None) -> date:
    if override:
        return date.fromisoformat(override)
    return datetime.now(ZoneInfo(cfg.get("timezone", "Europe/London"))).date()


def clean_text(raw: str | None, limit: int = 0) -> str:
    """Strip Comic Vine HTML and squash whitespace."""
    if not raw:
        return ""
    txt = re.sub(r"<[^>]+>", " ", raw)
    txt = re.sub(r"\s+", " ", html.unescape(txt)).strip()
    if limit and len(txt) > limit:
        cut = txt[:limit].rsplit(" ", 1)[0].rstrip(",;:-")
        txt = cut + "…"
    return txt


def surname(name: str) -> str:
    return name.split()[-1]


# --------------------------------------------------------------------------- Comic Vine

def cv_get(path: str, **params) -> dict:
    key = os.environ.get("COMICVINE_API_KEY")
    if not key:
        sys.exit("COMICVINE_API_KEY secret is missing or empty (Settings > Secrets and variables > Actions)")
    params.update(api_key=key, format="json")
    for attempt in range(4):
        r = requests.get(f"{CV_BASE}/{path}", params=params, headers=UA, timeout=45)
        if r.status_code in (420, 429, 500, 502, 503):
            time.sleep(10 * (attempt + 1))
            continue
        r.raise_for_status()
        body = r.json()
        if body.get("status_code") not in (1, None):
            raise RuntimeError(f"Comic Vine error: {body.get('error')}")
        time.sleep(1.1)  # stay well inside Comic Vine's rate limit
        return body
    raise RuntimeError(f"Comic Vine kept failing for {path}")


def person_id(slot: dict) -> int:
    if slot.get("comicvine_id"):
        return int(slot["comicvine_id"])
    ids = load_json(DATA / "people.json", {})
    name = slot["artist"]
    if name in ids:
        return ids[name]
    res = cv_get("people/", filter=f"name:{name}", field_list="id,name")["results"]
    exact = [p for p in res if p["name"].lower() == name.lower()] or res
    if not exact:
        raise RuntimeError(f"Comic Vine has no person called {name!r}; set comicvine_id in config.json")
    ids[name] = exact[0]["id"]
    save_json(DATA / "people.json", ids)
    return ids[name]


def person_issue_ids(pid: int) -> list[int]:
    """Every issue the artist is credited on; cached for a week."""
    cache = DATA / "cache" / f"person-{pid}.json"
    cached = load_json(cache, None)
    if cached and time.time() - cached["fetched"] < 7 * 86400:
        return cached["issues"]
    res = cv_get(f"person/4040-{pid}/")["results"]
    issues = []
    for field in ("issue_credits", "issues"):
        issues += [i["id"] for i in res.get(field) or [] if isinstance(i, dict) and i.get("id")]
    issues = list(dict.fromkeys(issues))
    if not issues:
        lists = {k: len(v) for k, v in res.items() if isinstance(v, list)}
        raise RuntimeError(f"Comic Vine person {pid} ({res.get('name')}) has no issue credits; list fields: {lists}")
    save_json(cache, {"fetched": time.time(), "issues": issues})
    return issues


ISSUE_FIELDS = "id,name,issue_number,cover_date,store_date,image,associated_images,volume,person_credits,deck,site_detail_url"


COLLECTED = re.compile(r"\b(hc|tpb|hardcover|paperback|trade|omnibus|compendium|collection|collected|deluxe|absolute|vol\.?|volume|book)\b", re.I)


def cover_from_issue(iid: int, pid: int, slot: dict, note: str = "", hint: str = "", image: str = "",
                     allow_collected: bool = False) -> dict | None:
    """Card details for an issue, or None if Comic Vine doesn't confirm this artist drew its cover."""
    issue = cv_get(f"issue/4000-{iid}/", field_list=ISSUE_FIELDS)["results"]
    if not allow_collected and COLLECTED.search(clean_text(issue.get("name"))):
        return None  # hardcovers, trades and other collected editions aren't spotlight material
    roles = [c.get("role", "") for c in issue.get("person_credits") or [] if int(c.get("id") or 0) == pid]
    credited = any("cover" in r.lower() for r in roles)
    img = (image or cover_image_for(issue, pid, slot["artist"], hint)) if credited else None
    if not img:
        return None
    vol = issue.get("volume") or {}
    publisher = ""
    if vol.get("id"):
        v = cv_get(f"volume/4050-{vol['id']}/", field_list="publisher,start_year")["results"]
        publisher = (v.get("publisher") or {}).get("name", "")
    title = clean_text(issue.get("name"))
    if title.lower().replace("#", "").strip() == f"{vol.get('name', '')} {issue.get('issue_number', '')}".lower().strip():
        title = ""  # Comic Vine sometimes just repeats "Series 32" as the story title
    if re.fullmatch(r"(part|chapter|book)\s+\w+", title, re.I) or COLLECTED.search(title):
        title = ""
    return {
        "issue_id": issue["id"],
        "series": vol.get("name", ""),
        "number": issue.get("issue_number") or "",
        "title": title,
        "cover_date": issue.get("cover_date") or issue.get("store_date") or "",
        "publisher": publisher,
        "deck": note or clean_text(issue.get("deck"), 220),
        "image_url": img,
        "url": issue.get("site_detail_url", ""),
        "artist": slot["artist"],
    }


# ---- curated lists: data/covers/<artist>.csv

def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def expand_issues(spec: str) -> list[str]:
    """'1-63' / '1, 5, 9-12' / '1' -> list of issue numbers as strings."""
    out = []
    for part in re.split(r"[,;]", spec):
        part = part.strip()
        m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", part)
        if m:
            out += [str(n) for n in range(int(m.group(1)), int(m.group(2)) + 1)]
        elif part:
            out.append(part.lstrip("#"))
    return out


def curated_entries(slot: dict) -> list[dict] | None:
    path = DATA / "covers" / f"{slug(slot['artist'])}.csv"
    if not path.exists():
        return None
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = [{k.strip().lower(): (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(fh)]
    entries = []
    for r in rows:
        if not r.get("series") or r["series"].startswith("#"):
            continue
        for n in expand_issues(r.get("issues") or "1"):
            entries.append({"series": r["series"], "year": r.get("start_year", ""), "issue": n,
                            "note": r.get("note", ""), "variant": r.get("variant", ""), "image": r.get("image", ""),
                            "first": (r.get("first") or "").lower() in ("yes", "y", "1", "true")})
    return entries


def find_volume(series: str, year: str) -> int | None:
    key = f"{series}|{year}"
    cache = load_json(DATA / "volumes.json", {})
    if cache.get(key):
        return cache[key]
    fields = "id,name,start_year,count_of_issues"
    res = cv_get("volumes/", filter=f"name:{series}", field_list=fields)["results"]
    if not res:  # Comic Vine punctuates some titles differently ("Batman - One Bad Day: ...")
        res = cv_get("search/", query=series, resources="volume", field_list=fields, limit=20)["results"]
    words = set(re.findall(r"[a-z0-9']+", series.lower())) - {"the", "a", "of"}

    def score(v):
        name = v["name"].lower()
        return (name == series.lower(),
                len(words & set(re.findall(r"[a-z0-9']+", name))),
                not year or str(v.get("start_year") or "") == year,
                v.get("count_of_issues") or 0)
    res = [v for v in res if not year or str(v.get("start_year") or "") == year]
    res = [v for v in res if len(words & set(re.findall(r"[a-z0-9']+", v["name"].lower()))) >= max(1, len(words) - 1)]
    vid = max(res, key=score)["id"] if res else None
    if vid:
        cache[key] = vid
        save_json(DATA / "volumes.json", cache)
    return vid


def find_issue(vid: int, number: str) -> int | None:
    res = cv_get("issues/", filter=f"volume:{vid},issue_number:{number}", field_list="id")["results"]
    return res[0]["id"] if res else None


def pick_curated(slot: dict, entries: list[dict], used: set[int], pid: int, max_tries: int = 30) -> dict:
    done = set(load_json(DATA / "curated_used.json", {}).get(slot["artist"], []))
    pool = [e for e in entries if f"{e['series']}|{e['year']}|{e['issue']}" not in done]
    if not pool:
        pool = entries
        done = set()
    random.shuffle(pool)
    pool.sort(key=lambda e: not e.get("first"))  # rows marked first=yes go out before the random ones
    misses = []
    for e in pool[:max_tries]:
        vid = find_volume(e["series"], e["year"])
        iid = find_issue(vid, e["issue"]) if vid else None
        cover = cover_from_issue(iid, pid, slot, e["note"], e.get("variant", ""), e.get("image", ""), True) if iid and iid not in used else None
        key = f"{e['series']}|{e['year']}|{e['issue']}"
        done.add(key)
        if cover:
            allused = load_json(DATA / "curated_used.json", {})
            allused[slot["artist"]] = sorted(done)
            save_json(DATA / "curated_used.json", allused)
            return cover
        misses.append(f"{e['series']} ({e['year'] or '?'}) #{e['issue']}: "
                      + ("series not found" if not vid else "issue not found" if not iid else "not confirmed as theirs"))
    raise RuntimeError(f"None of {len(pool[:max_tries])} listed {slot['artist']} covers worked: {misses}")


# ---- the Jock Archive (www.jockumentation.com): a fan-built catalogue with exact cover images

SKIP_NOTES = ("collected", "hardcover", "deluxe", "ashcan", "box art", "advance copy", "tpb", "one-shot: hc",
              "one-shot: sc", "blank sketch", "playing card", "bookplate", "reprint", "facsimile")


def archive_date(raw: str) -> str:
    for fmt in ("%d %b %Y", "%b %Y"):
        try:
            return datetime.strptime(raw.strip().title(), fmt).date().isoformat()
        except ValueError:
            pass
    return ""


def pick_from_archive(slot: dict, used: set) -> dict:
    r = requests.get(slot["archive_url"], headers=UA, timeout=60)
    r.raise_for_status()
    pool = []
    for x in r.json():
        notes = (x.get("Notes") or "").strip()
        img = re.search(r"\((https?:[^)]+)\)", x.get("Image of art") or "")
        if (x.get("Category") != "Comics" or "Cover Artist" not in (x.get("Credits") or [])
                or (x.get("Edition") or "First Printing") != "First Printing" or not img
                or not x.get("Issue Number") or any(k in notes.lower() for k in SKIP_NOTES)):
            continue
        pool.append({
            "issue_id": f"archive-{x['id']}",
            "series": x.get("Name", "").strip(),
            "number": str(x.get("Issue Number")).strip(),
            "title": "",
            "variant": notes,
            "cover_date": archive_date(x.get("Date of publication/print") or ""),
            "publisher": x.get("Publisher") or "",
            "deck": "Jock Archive (www.jockumentation.com)",
            "image_url": img.group(1),
            "url": slot["archive_url"].split("/api/")[0],
            "artist": slot["artist"],
        })
    if not pool:
        raise RuntimeError(f"The archive at {slot['archive_url']} returned no usable covers")
    want = os.environ.get("ARCHIVE_ID")  # pin a specific archive entry, e.g. for a sample post
    if want:
        pinned = [c for c in pool if c["issue_id"] == f"archive-{want}"]
        if pinned:
            return pinned[0]
    fresh = [c for c in pool if c["issue_id"] not in used] or pool
    return random.choice(fresh)


def pick_cover(slot: dict, used: set[int], max_tries: int = 40) -> dict:
    """Use the artist's archive or curated list if there is one, otherwise any confirmed cover on Comic Vine."""
    if slot.get("archive_url"):
        return pick_from_archive(slot, used)
    pid = person_id(slot)
    entries = curated_entries(slot)
    if entries:
        try:
            return pick_curated(slot, entries, used, pid)
        except RuntimeError as exc:
            print(f"::warning::{exc} — using a random confirmed cover instead")
    not_cover_path = DATA / "not_cover.json"
    not_cover = set(load_json(not_cover_path, []))
    pool = [i for i in person_issue_ids(pid) if i not in used and i not in not_cover]
    if not pool:  # every cover has been featured: start the cycle again
        pool = [i for i in person_issue_ids(pid) if i not in not_cover]
    random.shuffle(pool)
    for iid in pool[:max_tries]:
        cover = cover_from_issue(iid, pid, slot)
        if cover:
            save_json(not_cover_path, sorted(not_cover))
            return cover
        not_cover.add(iid)
    save_json(not_cover_path, sorted(not_cover))
    raise RuntimeError(f"No usable {slot['artist']} cover found in {max_tries} tries (person {pid}, pool {len(pool)})")


def cover_image_for(issue: dict, pid: int, artist: str, hint: str = "") -> str | None:
    """The cover this artist actually drew.

    Comic Vine credits variant-cover artists with the same "cover" role as the main cover artist,
    but the issue's main image is always the A cover. So: if the artist is the only cover artist,
    use the main image; otherwise look for a variant image whose caption names them; else skip.
    """
    cover_people = {int(c.get("id") or 0) for c in issue.get("person_credits") or []
                    if "cover" in (c.get("role") or "").lower()}
    main = (issue.get("image") or {}).get("original_url") or ""
    if cover_people == {pid} and main and "image_not_available" not in main:
        return main
    name = surname(artist).lower()
    for extra in issue.get("associated_images") or []:
        caption = (extra.get("caption") or "").lower()
        url = extra.get("original_url") or ""
        if url and (name in caption or (hint and hint.lower() in caption)):
            return url
    return None


def fetch_image(url: str) -> Image.Image:
    r = requests.get(url, headers=UA, timeout=60)
    r.raise_for_status()
    return ImageOps.exif_transpose(Image.open(io.BytesIO(r.content)))


# --------------------------------------------------------------------------- Sunday collection

def next_collection_item(history: dict) -> dict | None:
    """Next row of collection/collection.csv not posted yet (restarts when all are used)."""
    path = COLLECTION / "collection.csv"
    if not path.exists():
        return None
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = [{k.strip().lower(): (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(fh)]
    rows = [r for r in rows if r.get("file") and (COLLECTION / r["file"]).is_file()]
    if not rows:
        return None
    done = {h.get("file") for h in history.values() if h.get("kind") == "collection"}
    fresh = [r for r in rows if r["file"] not in done]
    return (fresh or rows)[0]


# --------------------------------------------------------------------------- drawing

def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), size)


def tracked_width(text, f, tracking):
    return sum(f.getlength(c) for c in text) + tracking * max(0, len(text) - 1)


def draw_tracked(d, x, y, text, f, fill, tracking=0.0, align="left"):
    if align == "right":
        x -= tracked_width(text, f, tracking)
    elif align == "center":
        x -= tracked_width(text, f, tracking) / 2
    for ch in text:
        d.text((x, y), ch, font=f, fill=fill, anchor="ls")
        x += f.getlength(ch) + tracking


def wrap_px(text, f, max_w):
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if f.getlength(trial) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines or [""]


def fit_text(text, font_name, max_w, max_h, sizes, line_gap=1.22):
    for size in sizes:
        f = font(font_name, size)
        lines = wrap_px(text, f, max_w)
        if len(lines) * size * line_gap <= max_h:
            return f, lines, size
    size = sizes[-1]
    f = font(font_name, size)
    lines = wrap_px(text, f, max_w)[: max(1, int(max_h // (size * line_gap)))]
    while lines[-1] and f.getlength(lines[-1] + "…") > max_w:
        lines[-1] = lines[-1][:-1]
    lines[-1] = lines[-1].rstrip() + "…"
    return f, lines, size


def fit_one_line(text, font_name, max_w, sizes):
    for size in sizes:
        f = font(font_name, size)
        if f.getlength(text) <= max_w:
            return f
    return font(font_name, sizes[-1])


def make_bg() -> Image.Image:
    grad = Image.linear_gradient("L").resize((W, H))
    bg = ImageOps.colorize(grad, black=BG_TOP, white=BG_BOTTOM).convert("RGB")
    bg = Image.blend(bg, Image.effect_noise((W, H), 38).convert("RGB"), 0.045)
    vig = Image.radial_gradient("L").resize((W, H)).point(lambda v: int(max(0, v - 90) * 0.9))
    bg.paste((0, 0, 0), mask=vig)
    return bg.convert("RGBA")


def badge(img, x, y, size):
    logo = ROOT / "assets" / "logo.png"
    if not logo.exists():
        return
    pic = ImageOps.fit(Image.open(logo).convert("RGBA"), (size, size), Image.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    img.paste(pic, (x, y), mask)


def framed(img, box, pic: Image.Image, mode: str = "fit"):
    """Paste a picture in a rounded, shadowed, blue-edged frame. mode 'fit' crops, 'contain' letterboxes."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    if mode == "contain":
        inner = ImageOps.contain(pic.convert("RGB"), (w, h), Image.LANCZOS)
        w, h = inner.size
        x0 += (x1 - x0 - w) // 2
        y0 += (y1 - y0 - h) // 2
        x1, y1 = x0 + w, y0 + h
    else:
        inner = ImageOps.fit(pic.convert("RGB"), (w, h), Image.LANCZOS, centering=(0.5, 0.35))
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((x0 + 8, y0 + 14, x1 + 8, y1 + 14), 16, fill=(0, 0, 0, 190))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(16)))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), 16, fill=255)
    img.paste(inner, (x0, y0), mask)
    ImageDraw.Draw(img).rounded_rectangle((x0, y0, x1 - 1, y1 - 1), 16, outline=BLUE, width=5)


def header(img, d, kicker: str, name: str):
    draw_tracked(d, 62, 92, kicker, font(SEMI, 26), BLUE, 4)
    f = fit_one_line(name.upper(), ANTON, W - 60 - 60 - 170, [104, 96, 88, 80, 72])
    d.text((56, 204), name.upper(), font=f, fill=WHITE, anchor="ls")
    badge(img, W - 56 - 150, 44, 150)


def week_dots(d, weekday: int):
    """M T W T F S S along the footer, today's lit up in brand blue."""
    x = W - 60
    for i in reversed(range(7)):
        lit = i == weekday
        label = "MTWTFSS"[i]
        r = 22
        cx = x - r
        if lit:
            d.ellipse((cx - r, 1314 - r, cx + r, 1314 + r), fill=BLUE)
        d.text((cx, 1324), label, font=font(BOLD, 24), fill=(BG_TOP if sum(BLUE) > 500 else WHITE) if lit else MUTED, anchor="ms")
        x -= 2 * r + 10


def quote_panel(d, text, box=(60, 1100, W - 60, 1262)):
    bx0, by0, bx1, by1 = box
    d.rounded_rectangle(box, 18, fill=PANEL, outline=PANEL_LINE, width=2)
    d.rounded_rectangle((bx0, by0, bx0 + 10, by1), 5, fill=BLUE)
    f, lines, size = fit_text(text, ITALIC, bx1 - bx0 - 80, by1 - by0 - 36, [38, 34, 31, 28, 26])
    block = len(lines) * size * 1.22
    y = by0 + (by1 - by0 - block) / 2 + size * 0.95
    for i, ln in enumerate(lines):
        d.text((bx0 + 44, y + i * size * 1.22), ln, font=f, fill=WHITE, anchor="ls")


def nice_date(iso: str) -> str:
    try:
        dt = date.fromisoformat(iso[:10])
        return dt.strftime("%b %Y").upper()
    except ValueError:
        return iso[:4]


def render_spotlight(cover: dict, pic: Image.Image, weekday: int, featured: int, cfg: dict, out: Path) -> Path:
    img = make_bg()
    d = ImageDraw.Draw(img)
    header(img, d, f"{DAY_NAMES[weekday]}  ·  ARTIST SPOTLIGHT", cover["artist"])

    # big cover on the left, comic-book proportions
    top, bottom = 240, 1250
    framed(img, (60, top, 60 + int((bottom - top) / 1.545), bottom), pic)
    d = ImageDraw.Draw(img)

    rx = 60 + int((bottom - top) / 1.545) + 36
    rw = W - 60 - rx
    y = top + 30
    draw_tracked(d, rx, y, "SERIES", font(SEMI, 22), MUTED, 4)
    f, lines, size = fit_text(cover["series"].upper() or "—", ANTON, rw, 230, [52, 46, 40, 36, 32, 28], 1.08)
    for ln in lines:
        y += int(size * 1.08)
        d.text((rx, y), ln, font=f, fill=WHITE, anchor="ls")

    y += 64
    draw_tracked(d, rx, y, "ISSUE", font(SEMI, 22), MUTED, 4)
    num = f"#{cover['number']}" if cover["number"] else "—"
    fn = fit_one_line(num, ANTON, rw, [124, 108, 94, 80, 68])
    y += fn.size + 4
    d.text((rx - 3, y), num, font=fn, fill=WHITE, anchor="ls")
    if cover["cover_date"]:
        y += 46
        draw_tracked(d, rx, y, nice_date(cover["cover_date"]), font(SEMI, 28), BLUE, 4)
    if cover["publisher"]:
        y += 40
        fp = fit_one_line(cover["publisher"].upper(), MED, rw, [26, 22, 19])
        d.text((rx, y), cover["publisher"].upper(), font=fp, fill=MUTED, anchor="ls")

    # pinned to the bottom of the column: source credit (Jock Archive), then the counter
    floor = 1100
    if str(cover.get("issue_id", "")).startswith("archive-"):
        fc, cl, cs = fit_text("Image: Jock Archive (www.jockumentation.com)", ITALIC, rw, 90, [22, 20, 18], 1.25)
        cy = floor - 24 - int(len(cl) * cs * 1.25)
        for i, ln in enumerate(cl):
            d.text((rx, cy + int((i + 1) * cs * 1.25)), ln, font=fc, fill=MUTED, anchor="ls")
        floor = cy - 6

    label = f"“{cover['title']}”" if cover["title"] else cover.get("variant", "")
    if label and floor - y > 60:
        y += 20
        ft, tl, ts = fit_text(label, BOLD, rw, floor - y - 10, [30, 27, 24, 21], 1.2)
        for ln in tl:
            y += int(ts * 1.2)
            d.text((rx, y), ln, font=ft, fill=BLUE, anchor="ls")

    d.line((rx, 1110, W - 60, 1110), fill=PANEL_LINE, width=2)
    d.text((rx, 1150), f"{surname(cover['artist']).upper()} COVERS", font=fit_one_line(
        f"{surname(cover['artist']).upper()} COVERS", SEMI, rw - 70, [22, 19, 17]), fill=MUTED, anchor="ls")
    d.text((rx, 1180), "FEATURED", font=font(SEMI, 22), fill=MUTED, anchor="ls")
    d.text((rx, 1210), "SO FAR", font=font(SEMI, 22), fill=MUTED, anchor="ls")
    d.text((W - 60, 1250), str(featured), font=font(ANTON, 96), fill=GOLD, anchor="rs")

    d.text((60, 1324), cfg.get("handle", ""), font=font(SEMI, 26), fill=BLUE, anchor="ls")
    week_dots(d, weekday)
    return save_card(img, out)


def render_collection(item: dict, pic: Image.Image, number: int, cfg: dict, out: Path) -> Path:
    img = make_bg()
    d = ImageDraw.Draw(img)
    header(img, d, "SUNDAY  ·  FROM THE COLLECTION", item.get("artist") or "From the collection")
    framed(img, (60, 262, W - 60, 1000), pic, mode="contain")
    d = ImageDraw.Draw(img)

    bits = [b for b in (item.get("type", "").upper(), item.get("year", "")) if b]
    title = item.get("title") or ""
    f = fit_one_line(title.upper(), ANTON, W - 120 - 160, [58, 50, 44, 38])
    d.text((60, 1046), title.upper(), font=f, fill=WHITE, anchor="ls")
    d.text((W - 60, 1046), f"No. {number}", font=font(ANTON, 50), fill=GOLD, anchor="rs")
    quote_panel(d, item.get("notes") or "  ·  ".join(bits) or "From the BatDan collection.", (60, 1100, W - 60, 1262))
    if bits and item.get("notes"):
        draw_tracked(d, 62, 1080, "  ·  ".join(bits), font(SEMI, 22), BLUE, 3)
    d.text((60, 1324), cfg.get("handle", ""), font=font(SEMI, 26), fill=BLUE, anchor="ls")
    week_dots(d, 6)
    return save_card(img, out)


def save_card(img, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out, "JPEG", quality=92, subsampling=0, optimize=True)
    return out


# --------------------------------------------------------------------------- captions

def spotlight_caption(cover: dict, slot: dict, cfg: dict) -> str:
    year = cover["cover_date"][:4]
    line = f"{cover['series']} #{cover['number']}" + (f" ({year})" if year else "")
    parts = [
        f"🎨 ARTIST SPOTLIGHT: {cover['artist'].upper()}",
        f"{line}, cover by {cover['artist']}." + (f"\n“{cover['title']}”" if cover["title"] else "")
        + (f"\n{cover['variant']}" if cover.get("variant") else ""),
    ]
    if cover["deck"] and not str(cover.get("issue_id", "")).startswith("archive-"):
        parts.append(cover["deck"])
    parts += [
        f"Got a favourite {surname(cover['artist'])} cover? Drop it in the comments 👇",
        ("Cover image and details via the Jock Archive (www.jockumentation.com)."
         if str(cover.get("issue_id", "")).startswith("archive-")
         else "Cover image and issue details via Comic Vine (comicvine.gamespot.com)."),
        " ".join(slot.get("hashtags", []) + cfg.get("hashtags", [])),
    ]
    return "\n\n".join(parts)


def collection_caption(item: dict, cfg: dict) -> str:
    bits = ", ".join(b for b in (item.get("type"), item.get("year")) if b)
    who = f" by {item['artist']}" if item.get("artist") else ""
    parts = [
        "🖼️ SUNDAY: FROM THE COLLECTION",
        f"{item.get('title') or 'This week’s piece'}{who}" + (f" ({bits})" if bits else "") + ".",
    ]
    if item.get("notes"):
        parts.append(item["notes"])
    parts += ["Which piece should I show next Sunday? 👇", " ".join(cfg.get("sunday_hashtags", []))]
    return "\n\n".join(parts)


# --------------------------------------------------------------------------- commands

def cmd_prepare(args):
    cfg = load_themed_config()
    day = today_for(cfg, args.date)
    key = day.isoformat()
    history = load_json(HISTORY, {})
    if cfg.get("start_date") and key < cfg["start_date"]:
        print(f"{key} is before the start date {cfg['start_date']} — nothing to post.")
        return
    if key in history and not args.force:
        print(f"{key} already prepared: {history[key]['image']}")
        caption_path = ROOT / history[key]["caption"]
        if caption_path.exists():  # point NEXT_POST.md at today's ready-made post
            write_next_post(key, history[key], caption_path.read_text(encoding="utf-8").strip())
        return
    weekday = day.weekday()
    slot = cfg["schedule"][DAYS[weekday]]
    stem = f"{key}"

    if slot == "collection":
        item = next_collection_item(history)
        if not item:
            print("Sunday: no collection pieces yet (add some to collection/) — nothing to post today.")
            return
        number = sum(1 for h in history.values() if h.get("kind") == "collection") + 1
        pic = ImageOps.exif_transpose(Image.open(COLLECTION / item["file"]))
        out = render_collection(item, pic, number, cfg, POSTS / f"{stem}.jpg")
        caption = collection_caption(item, cfg)
        entry = {"kind": "collection", "file": item["file"], "title": item.get("title", "")}
    else:
        used = {h["issue_id"] for k, h in history.items()
                if k != key and h.get("artist") == slot["artist"] and h.get("issue_id")}
        cover = pick_cover(slot, used)
        out, caption = draw_post(cover, slot, weekday, featured_before(history, slot["artist"], key) + 1, cfg, stem)
        entry = {"kind": "spotlight", "artist": slot["artist"], "issue_id": cover["issue_id"],
                 "series": cover["series"], "number": cover["number"], "url": cover["url"], "cover": cover}

    (POSTS / f"{stem}.txt").write_text(caption + "\n", encoding="utf-8")
    entry.update(image=f"public/posts/{stem}.jpg", caption=f"public/posts/{stem}.txt", published=False)
    history[key] = entry
    save_json(HISTORY, history)
    write_next_post(key, entry, caption)
    print(f"prepared {out}")


def featured_before(history: dict, artist: str, key: str) -> int:
    """How many of this artist's covers were posted on earlier dates."""
    return sum(1 for k, h in history.items() if k < key and h.get("artist") == artist)


def draw_post(cover: dict, slot: dict, weekday: int, featured: int, cfg: dict, stem: str):
    pic = fetch_image(cover["image_url"])
    out = render_spotlight(cover, pic, weekday, featured, cfg, POSTS / f"{stem}.jpg")
    return out, spotlight_caption(cover, slot, cfg)


def rebuild_cover(entry: dict, slot: dict) -> dict:
    """Re-create the card details for an already-chosen cover (for entries made before details were stored)."""
    iid = entry["issue_id"]
    if str(iid).startswith("archive-"):
        os.environ["ARCHIVE_ID"] = str(iid).split("-", 1)[1]
        try:
            return pick_from_archive(slot, set())
        finally:
            os.environ.pop("ARCHIVE_ID", None)
    note = image = hint = ""
    for e in curated_entries(slot) or []:
        if e["issue"] == str(entry.get("number")) and e["series"].lower() == str(entry.get("series", "")).lower():
            note, image, hint = e["note"], e.get("image", ""), e.get("variant", "")
    cover = cover_from_issue(int(iid), person_id(slot), slot, note, hint, image)
    if not cover:
        raise RuntimeError(f"Could not rebuild issue {iid}")
    return cover


def cmd_rerender(args):
    """Redraw already-chosen posts (same covers) after a design change or a counter fix."""
    cfg = load_themed_config()
    history = load_json(HISTORY, {})
    for key in args.dates:
        entry = history.get(key)
        if not entry or entry.get("kind") != "spotlight":
            print(f"{key}: nothing to redraw")
            continue
        day = date.fromisoformat(key)
        slot = cfg["schedule"][DAYS[day.weekday()]]
        cover = entry.get("cover") or rebuild_cover(entry, slot)
        _, caption = draw_post(cover, slot, day.weekday(), featured_before(history, entry["artist"], key) + 1, cfg, key)
        (POSTS / f"{key}.txt").write_text(caption + "\n", encoding="utf-8")
        entry["cover"] = cover
        print(f"redrew {key}")
    save_json(HISTORY, history)


def cmd_pin(args):
    """Put a specific issue on a given day, e.g. pin 2026-12-14 "Animal Man" 1988 21."""
    cfg = load_themed_config()
    history = load_json(HISTORY, {})
    day = date.fromisoformat(args.date)
    slot = cfg["schedule"][DAYS[day.weekday()]]
    vid = find_volume(args.series, args.year or "")
    iid = find_issue(vid, args.issue) if vid else None
    if not iid:
        raise RuntimeError(f"Comic Vine has no {args.series} ({args.year}) #{args.issue}")
    entry = {"issue_id": iid, "series": args.series, "number": args.issue}
    cover = rebuild_cover(entry, slot)
    _, caption = draw_post(cover, slot, day.weekday(), featured_before(history, slot["artist"], args.date) + 1,
                           cfg, args.date)
    (POSTS / f"{args.date}.txt").write_text(caption + "\n", encoding="utf-8")
    history[args.date] = {"kind": "spotlight", "artist": slot["artist"], "issue_id": cover["issue_id"],
                          "series": cover["series"], "number": cover["number"], "url": cover["url"],
                          "cover": cover, "image": f"public/posts/{args.date}.jpg",
                          "caption": f"public/posts/{args.date}.txt", "published": False}
    save_json(HISTORY, history)
    key = f"{args.series}|{args.year or ''}|{args.issue}"
    allused = load_json(DATA / "curated_used.json", {})
    allused[slot["artist"]] = sorted(set(allused.get(slot["artist"], [])) | {key})
    save_json(DATA / "curated_used.json", allused)
    print(f"pinned {args.date}: {cover['series']} #{cover['number']}")


def write_next_post(key, entry, caption):
    md = [f"# Next spotlight post: {key}", "", f"![card]({entry['image']})", "", "## Caption", "",
          "```", caption, "```", ""]
    (ROOT / "NEXT_POST.md").write_text("\n".join(md), encoding="utf-8")


def ig_call(method, path, cfg, **params):
    params["access_token"] = os.environ["IG_ACCESS_TOKEN"]
    # Unified-login system-user tokens use graph.facebook.com; older Instagram-login tokens use graph.instagram.com
    url = f"https://{cfg.get('api_host', 'graph.facebook.com')}/{cfg.get('api_version', 'v23.0')}/{path}"
    r = requests.request(method, url, params=params, timeout=60)
    if r.status_code >= 400:
        raise RuntimeError(f"Instagram API {r.status_code}: {r.text}")
    return r.json()


def cmd_publish(args):
    cfg = load_config()
    if not os.environ.get("IG_ACCESS_TOKEN"):
        print("No IG_ACCESS_TOKEN set — skipping auto-publish (post NEXT_POST.md by hand).")
        return
    key = today_for(cfg, args.date).isoformat()
    start = cfg.get("auto_publish_from") or ""
    if not start or key < start:
        print(f"Auto-publishing starts {start or '(not set)'} — {key} is for posting by hand.")
        return
    history = load_json(HISTORY, {})
    entry = history.get(key)
    if not entry:
        print(f"Nothing prepared for {key}.")
        return
    if entry.get("published"):
        print(f"{key} already published ({entry.get('media_id')}).")
        return
    user = os.environ.get("IG_USER_ID") or cfg.get("ig_user_id") or ig_call("GET", "me", cfg, fields="user_id")["user_id"]
    image_url = f"https://raw.githubusercontent.com/{cfg['repo']}/{cfg.get('branch', 'main')}/{entry['image']}"
    for _ in range(12):  # the fresh commit can take a moment to appear on raw.githubusercontent.com
        if requests.head(image_url, timeout=30).status_code == 200:
            break
        time.sleep(10)
    caption = (ROOT / entry["caption"]).read_text(encoding="utf-8").strip()
    container = ig_call("POST", f"{user}/media", cfg, image_url=image_url, caption=caption)["id"]
    for _ in range(30):
        status = ig_call("GET", container, cfg, fields="status_code").get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not process the image ({status})")
        time.sleep(5)
    media = ig_call("POST", f"{user}/media_publish", cfg, creation_id=container)["id"]
    entry.update(published=True, media_id=media)
    save_json(HISTORY, history)
    print(f"published {key} as {media}")


def cmd_check(args):
    """Confirm the token can see the Instagram account, without posting anything."""
    cfg = load_config()
    user = cfg.get("ig_user_id") or os.environ.get("IG_USER_ID")
    info = ig_call("GET", user, cfg, fields="username,media_count")
    print(f"::notice::Instagram connection OK: @{info.get('username')} ({info.get('media_count')} posts)")


def cmd_refresh_token(args):
    r = requests.get("https://graph.instagram.com/refresh_access_token",
                     params={"grant_type": "ig_refresh_token", "access_token": os.environ["IG_ACCESS_TOKEN"]},
                     timeout=30)
    r.raise_for_status()
    print(r.json()["access_token"])


def cmd_preview(args):
    """Offline render with a local image and made-up details, to check the layout."""
    cfg = load_themed_config()
    if getattr(args, "theme", None):
        apply_theme(args.theme)
    day = date.fromisoformat(args.date)
    wd = day.weekday()
    pic = Image.open(args.cover_file)
    out = Path(args.out or f"preview-{day}.jpg")
    if cfg["schedule"][DAYS[wd]] == "collection":
        item = {"title": "Sample piece", "artist": "Sample Artist", "type": "Sketch cover", "year": "2024",
                "notes": "Commissioned at a convention. Example notes text for the layout test."}
        render_collection(item, pic, 3, cfg, out)
        print(collection_caption(item, cfg))
    else:
        slot = cfg["schedule"][DAYS[wd]]
        cover = {"artist": slot["artist"], "series": "Sample Series Title", "number": "12", "title": "Sample Story",
                 "cover_date": "1989-03-01", "publisher": "DC Comics", "deck": "Example deck text for the layout test.",
                 "issue_id": 0, "url": "", "image_url": ""}
        render_spotlight(cover, pic, wd, 7, cfg, out)
        print(spotlight_caption(cover, slot, cfg))
    print(f"wrote {out}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare"); p.add_argument("--date"); p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_prepare)
    p = sub.add_parser("publish"); p.add_argument("--date"); p.set_defaults(fn=cmd_publish)
    p = sub.add_parser("pin"); p.add_argument("date"); p.add_argument("series"); p.add_argument("year")
    p.add_argument("issue"); p.set_defaults(fn=cmd_pin)
    p = sub.add_parser("rerender"); p.add_argument("dates", nargs="+"); p.set_defaults(fn=cmd_rerender)
    p = sub.add_parser("check"); p.set_defaults(fn=cmd_check)
    p = sub.add_parser("refresh-token"); p.set_defaults(fn=cmd_refresh_token)
    p = sub.add_parser("preview"); p.add_argument("--date", required=True)
    p.add_argument("--cover-file", required=True); p.add_argument("--out"); p.add_argument("--theme")
    p.set_defaults(fn=cmd_preview)
    args = ap.parse_args()
    try:
        args.fn(args)
    except SystemExit as exc:
        if exc.code not in (0, None):
            print(f"::error::{exc.code}")
        raise
    except Exception as exc:
        # surfaces the real reason on the run's summary page
        print(f"::error::{type(exc).__name__}: {str(exc)[:900]}".replace("\n", " "))
        raise


if __name__ == "__main__":
    main()
