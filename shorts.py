#!/usr/bin/env python3
"""
Weekly Artist Spotlight YouTube Short (1080x1920, no audio).

  python shorts.py --week-ending 2026-12-20     # Mon 14 - Sun 20 December
  python shorts.py --auto                       # on a Sunday: this week, if all seven cards exist

Reuses the seven daily cards in public/posts/, adds an intro and an outro with all
seven covers, and encodes public/shorts/spotlight-YYYY-MM-DD.mp4 with crossfades.
Ends with the BatDan Like/Subscribe outro (assets/batdan-outro.mp4). No sound at all:
add a track in the YouTube app when you upload.
A matching .txt holds a ready-to-paste YouTube title, description and tags.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
from datetime import date, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps

import spotlight as S

SW, SH = 1080, 1920
SHORTS_DIR = S.ROOT / "public" / "shorts"
FPS = 30
D_INTRO, D_CARD, D_PICK, D_OUTRO, XFADE = 2.6, 4.2, 5.5, 5.0, 0.5
PICKS = S.DATA / "picks.csv"   # your pick of the week: week_ending,day  (day = mon..sun or a date)

HASHTAGS = ("#Shorts #ComicArt #ComicCovers #CoverArt #ArtistSpotlight #ComicBooks "
            "#ComicCollector #DCComics #BatDan")
TAGS = ("comic art, comic covers, comic book covers, cover art, artist spotlight, comic artists, "
        "comic books, comic collecting, comic book youtube, dc comics, marvel comics, vertigo, "
        "brian bolland, jock, frank miller, mike allred, neal adams, norm breyfogle, lee bermejo, batdan")


# --------------------------------------------------------------------------- frame helpers

def vgrad() -> Image.Image:
    grad = Image.linear_gradient("L").resize((SW, SH))
    bg = ImageOps.colorize(grad, black=S.BG_TOP, white=S.BG_BOTTOM).convert("RGB")
    bg = Image.blend(bg, Image.effect_noise((SW, SH), 38).convert("RGB"), 0.045)
    vig = Image.radial_gradient("L").resize((SW, SH)).point(lambda v: int(max(0, v - 90) * 0.9))
    bg.paste((0, 0, 0), mask=vig)
    return bg.convert("RGBA")


def shadowed(img: Image.Image, card: Image.Image, x: int, y: int, radius: int = 26) -> None:
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sh.paste(Image.new("RGBA", card.size, (0, 0, 0, 170)), (x, y + 10))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(radius)))
    img.alpha_composite(card.convert("RGBA"), (x, y))


def save(img: Image.Image, path: Path) -> Path:
    img.convert("RGB").save(path, "JPEG", quality=94, subsampling=0)
    return path


def cover_from_card(card_path: Path) -> Image.Image:
    """The cover art cut back out of a daily card (same box the card renderer uses)."""
    card = Image.open(card_path).convert("RGB")
    top, bottom = 240, 1250
    right = 60 + int((bottom - top) / 1.545)
    return card.crop((60 + 5, top + 5, right - 5, bottom - 5))


def week_label(days: list[date]) -> str:
    a, b = days[0], days[-1]
    if a.month == b.month:
        return f"{a.day}–{b.day} {b.strftime('%b %Y').upper()}"
    return f"{a.day} {a.strftime('%b').upper()} – {b.day} {b.strftime('%b %Y').upper()}"


# --------------------------------------------------------------------------- frames

def intro_frame(cfg: dict, days: list[date], posts: list[dict], tmp: Path) -> Path:
    img = vgrad()
    S.badge(img, SW // 2 - 110, 260, 220)
    d = ImageDraw.Draw(img)
    S.draw_tracked(d, SW / 2, 640, "ARTIST", S.font(S.ANTON, 150), S.WHITE, 6, "center")
    S.draw_tracked(d, SW / 2, 800, "SPOTLIGHT", S.font(S.ANTON, 150), S.WHITE, 6, "center")
    S.draw_tracked(d, SW / 2, 880, "THE WEEK IN COVERS", S.font(S.SEMI, 36), S.BLUE, 6, "center")
    S.draw_tracked(d, SW / 2, 950, week_label(days), S.font(S.BOLD, 40), S.MUTED, 4, "center")
    # fanned strip of this week's covers
    thumbs = [cover_from_card(S.ROOT / p["image"]) for p in posts]
    tw = 200
    n = len(thumbs)
    total_w = tw + (n - 1) * 128
    x0 = (SW - total_w) // 2
    for i, t in enumerate(thumbs):
        t = t.resize((tw, round(t.height * tw / t.width)), Image.LANCZOS)
        framed = Image.new("RGBA", (t.width + 8, t.height + 8), S.BLUE + (255,))
        framed.paste(t, (4, 4))
        rot = framed.rotate((i - (n - 1) / 2) * -5, expand=True, resample=Image.BICUBIC)
        lift = abs(i - (n - 1) / 2) * 22
        shadowed(img, rot, x0 + i * 128 - (rot.width - framed.width) // 2, int(1120 + lift), 18)
    d = ImageDraw.Draw(img)
    S.draw_tracked(d, SW / 2, 1660, f"{len(posts)} ARTISTS  ·  {len(posts)} COVERS", S.font(S.SEMI, 34), S.MUTED, 5, "center")
    return save(img, tmp / "00_intro.jpg")


def card_frame(cfg: dict, post: dict, idx: int, total: int, day: date, tmp: Path) -> Path:
    img = vgrad()
    S.badge(img, 56, 70, 96)
    d = ImageDraw.Draw(img)
    S.draw_tracked(d, 176, 118, "ARTIST SPOTLIGHT", S.font(S.ANTON, 44), S.WHITE, 4)
    S.draw_tracked(d, 178, 150, f"{S.DAY_NAMES[day.weekday()]}  ·  {idx} OF {total}", S.font(S.SEMI, 26), S.BLUE, 4)
    card = Image.open(S.ROOT / post["image"]).convert("RGBA")
    cw = 1000
    card = card.resize((cw, round(card.height * cw / card.width)), Image.LANCZOS)
    cy = 232
    shadowed(img, card, (SW - cw) // 2, cy)
    d = ImageDraw.Draw(img)
    fy = cy + card.height + 60
    d.line((80, fy, SW - 80, fy), fill=S.PANEL_LINE, width=2)
    S.draw_tracked(d, SW / 2, fy + 70, post["artist"].upper(), S.font(S.ANTON, 64), S.WHITE, 3, "center")
    sub = f"{post.get('series', '')} #{post.get('number', '')}".strip()
    f = S.fit_one_line(sub, S.BOLD, SW - 160, [40, 34, 30, 26])
    d.text((SW / 2, fy + 130), sub, font=f, fill=S.BLUE, anchor="ms")
    return save(img, tmp / f"{idx:02d}_{day.isoformat()}.jpg")


def pick_for(days: list[date], posts: list[dict]) -> tuple[date, dict] | None:
    """Your pick of the week from data/picks.csv, if you've made one."""
    if not PICKS.exists():
        return None
    want = None
    for line in PICKS.read_text(encoding="utf-8").splitlines():
        parts = [x.strip() for x in line.split(",")]
        if len(parts) >= 2 and parts[0] == days[-1].isoformat():
            want = parts[1].lower()
    if not want:
        return None
    for d, p in zip(days, posts):
        if want in (d.isoformat(), S.DAYS[d.weekday()], S.DAY_NAMES[d.weekday()].lower()):
            return d, p
    return None


def full_cover(post: dict) -> Image.Image:
    """The original cover image if it can be fetched, otherwise the cover cut from the card."""
    url = (post.get("cover") or {}).get("image_url")
    if url:
        try:
            return S.fetch_image(url).convert("RGB")
        except Exception as exc:  # offline or moved: fall back to the card's copy
            print(f"(using the card's cover: {exc})")
    return cover_from_card(S.ROOT / post["image"])


def star(d: ImageDraw.ImageDraw, cx: float, cy: float, r: float, fill) -> None:
    import math
    pts = []
    for k in range(10):
        rad = r if k % 2 == 0 else r * 0.45
        a = -math.pi / 2 + k * math.pi / 5
        pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
    d.polygon(pts, fill=fill)


def pick_frame(cfg: dict, day: date, post: dict, tmp: Path) -> Path:
    img = vgrad()
    d = ImageDraw.Draw(img)
    S.draw_tracked(d, SW / 2, 120, "BATDAN'S PICK", S.font(S.ANTON, 92), S.WHITE, 4, "center")
    label_font = S.font(S.SEMI, 40)
    S.draw_tracked(d, SW / 2, 186, "OF THE WEEK", label_font, S.GOLD, 8, "center")
    half = S.tracked_width("OF THE WEEK", label_font, 8) / 2
    for cx in (SW / 2 - half - 44, SW / 2 + half + 44):
        star(d, cx, 172, 18, S.GOLD)
    cover = full_cover(post)
    cw = 960
    ch = min(1430, round(cover.height * cw / cover.width))
    cover = ImageOps.fit(cover, (cw, ch), Image.LANCZOS, centering=(0.5, 0.4))
    framed = Image.new("RGBA", (cw + 12, ch + 12), S.GOLD + (255,))
    framed.paste(cover, (6, 6))
    x, y = (SW - framed.width) // 2, 238
    shadowed(img, framed, x, y, 30)
    # gold rosette badge on the top-right corner
    d = ImageDraw.Draw(img)
    bx, by, r = x + framed.width - 78, y + 70, 84
    d.ellipse((bx - r, by - r, bx + r, by + r), fill=S.GOLD, outline=S.WHITE, width=6)
    d.text((bx, by - 14), "MY", font=S.font(S.ANTON, 42), fill=S.BG_TOP, anchor="mm")
    d.text((bx, by + 30), "PICK", font=S.font(S.ANTON, 42), fill=S.BG_TOP, anchor="mm")
    ty = y + framed.height + 70
    S.draw_tracked(d, SW / 2, ty, post["artist"].upper(), S.font(S.ANTON, 64), S.WHITE, 3, "center")
    sub = f"{post.get('series', '')} #{post.get('number', '')}"
    f = S.fit_one_line(sub, S.BOLD, SW - 120, [40, 34, 30, 26])
    d.text((SW / 2, ty + 58), sub, font=f, fill=S.GOLD, anchor="ms")
    return save(img, tmp / "98_pick.jpg")


def outro_frame(cfg: dict, days: list[date], posts: list[dict], tmp: Path) -> Path:
    img = vgrad()
    S.badge(img, SW // 2 - 80, 110, 160)
    d = ImageDraw.Draw(img)
    S.draw_tracked(d, SW / 2, 400, "WHICH WAS", S.font(S.ANTON, 96), S.WHITE, 4, "center")
    S.draw_tracked(d, SW / 2, 506, "YOUR FAVOURITE?", S.font(S.ANTON, 96), S.WHITE, 4, "center")
    S.draw_tracked(d, SW / 2, 572, "TELL ME IN THE COMMENTS", S.font(S.SEMI, 32), S.BLUE, 5, "center")
    # 4 + 3 grid of the week's covers, each labelled with its artist
    tw, gap = 220, 28
    for i, (post, day) in enumerate(zip(posts, days)):
        row, col = divmod(i, 4)
        per_row = 4 if row == 0 else len(posts) - 4
        x0 = (SW - (per_row * tw + (per_row - 1) * gap)) // 2
        t = cover_from_card(S.ROOT / post["image"])
        t = t.resize((tw, round(t.height * tw / t.width)), Image.LANCZOS)
        framed = Image.new("RGBA", (t.width + 6, t.height + 6), S.BLUE + (255,))
        framed.paste(t, (3, 3))
        x, y = x0 + col * (tw + gap), 650 + row * 470
        shadowed(img, framed, x, y, 16)
        d = ImageDraw.Draw(img)
        name = S.surname(post["artist"]).upper()
        fn = S.fit_one_line(name, S.SEMI, tw, [26, 22, 19])
        d.text((x + framed.width / 2, y + framed.height + 36), name, font=fn, fill=S.MUTED, anchor="ms")
    d = ImageDraw.Draw(img)
    S.draw_tracked(d, SW / 2, 1660, "A NEW COVER EVERY DAY", S.font(S.SEMI, 30), S.MUTED, 5, "center")
    S.draw_tracked(d, SW / 2, 1730, cfg.get("handle", ""), S.font(S.ANTON, 64), S.BLUE, 2, "center")
    S.draw_tracked(d, SW / 2, 1810, "COMIC ART & REVIEWS ON YOUTUBE · BATDAN", S.font(S.SEMI, 28), S.MUTED, 4, "center")
    return save(img, tmp / "99_outro.jpg")


# --------------------------------------------------------------------------- encode

OUTRO = S.ROOT / "assets" / "batdan-outro.mp4"   # the BatDan Like/Subscribe end card from the design system


def encode(frames: list[Path], durations: list[float], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    inputs: list[str] = []
    for f, dur in zip(frames, durations):
        inputs += ["-loop", "1", "-t", f"{dur:.3f}", "-i", str(f)]
    parts = [f"[{i}:v]scale={SW}:{SH},fps={FPS},setsar=1,settb=AVTB,format=yuv420p[v{i}]" for i in range(len(frames))]
    label, running = "v0", durations[0]
    for i in range(1, len(durations)):
        parts.append(f"[{label}][v{i}]xfade=transition=fade:duration={XFADE}:offset={running - XFADE:.3f}[x{i}]")
        label = f"x{i}"
        running += durations[i] - XFADE
    parts.append(f"[{label}]fade=t=in:st=0:d=0.4[main]")
    maps = ["-map", "[vout]"]
    if OUTRO.exists():
        n = len(frames)
        inputs += ["-i", str(OUTRO)]
        start = running - XFADE
        parts.append(f"[{n}:v]scale={SW}:{SH}:force_original_aspect_ratio=increase,crop={SW}:{SH},"
                     f"fps={FPS},setsar=1,settb=AVTB,format=yuv420p[outro]")
        parts.append(f"[main][outro]xfade=transition=fade:duration={XFADE}:offset={start:.3f}[vout]")
        maps += ["-an"]  # silent throughout, outro included
    else:
        parts.append(f"[main]fade=t=out:st={running - 0.5:.3f}:d=0.5[vout]")
    cmd = ["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(parts), *maps,
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           "-pix_fmt", "yuv420p", "-r", str(FPS), "-movflags", "+faststart", str(out)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode:
        raise RuntimeError(f"ffmpeg failed: {res.stderr[-1500:]}")


# --------------------------------------------------------------------------- command

def week_posts(week_ending: date) -> tuple[list[date], list[dict]] | None:
    history = S.load_json(S.HISTORY, {})
    days = [week_ending - timedelta(days=6 - i) for i in range(7)]
    posts = [history.get(d.isoformat()) for d in days]
    missing = [d.isoformat() for d, p in zip(days, posts)
               if not p or p.get("kind") != "spotlight" or not (S.ROOT / p["image"]).exists()]
    if missing:
        print(f"Week ending {week_ending}: no card for {missing} — skipping.")
        return None
    return days, posts


def write_meta(cfg: dict, days: list[date], posts: list[dict], out_txt: Path) -> None:
    names = ", ".join(S.surname(p["artist"]) for p in posts)
    title = f"Artist Spotlight: The Week in Comic Covers ({week_label(days).title()}) | {names}"
    if len(title) > 100:
        title = f"Artist Spotlight: The Week in Comic Covers | {week_label(days).title()}"
    lines = [f"{S.DAY_NAMES[d.weekday()].title()}: {p['artist']}, {p.get('series', '')} #{p.get('number', '')}"
             for d, p in zip(days, posts)]
    pick = pick_for(days, posts)
    pick_line = (f"My pick this week: {pick[1]['artist']}'s {pick[1].get('series', '')} #{pick[1].get('number', '')}. "
                 "Which was yours? Tell me in the comments." if pick
                 else "Which was your favourite? Tell me in the comments.")
    credits = ["Cover details via Comic Vine (comicvine.gamespot.com)."]
    if any(str(p.get("issue_id", "")).startswith("archive-") for p in posts):
        credits.append("Jock covers via the Jock Archive (www.jockumentation.com).")
    desc = ("Seven artists, seven covers: this week's daily Artist Spotlight.\n\n"
            + "\n".join(lines) + "\n\n" + pick_line + "\n\n"
            + f"A new cover every day on Instagram → {cfg.get('handle', '')}\n"
            + "Comic art, reviews & collecting → BatDan on YouTube\n\n"
            + " ".join(credits) + "\n\n" + HASHTAGS)
    out_txt.write_text(
        f"==================  TITLE  (copy)  ==================\n{title}\n\n"
        f"==============  DESCRIPTION  (copy)  ================\n{desc}\n\n"
        f"=================  TAGS  (copy)  ====================\n{TAGS}\n", encoding="utf-8")


def build(week_ending: date, force: bool = False) -> Path | None:
    cfg = S.load_themed_config()
    out = SHORTS_DIR / f"spotlight-{week_ending.isoformat()}.mp4"
    if out.exists() and not force:
        print(f"{out.name} already built.")
        return out
    found = week_posts(week_ending)
    if not found:
        return None
    days, posts = found
    tmp = Path(tempfile.mkdtemp())
    frames = [intro_frame(cfg, days, posts, tmp)]
    durs = [D_INTRO]
    for k, (d, p) in enumerate(zip(days, posts), 1):
        frames.append(card_frame(cfg, p, k, len(posts), d, tmp))
        durs.append(D_CARD)
    pick = pick_for(days, posts)
    if pick:
        frames.append(pick_frame(cfg, pick[0], pick[1], tmp))
        durs.append(D_PICK)
    frames.append(outro_frame(cfg, days, posts, tmp))
    durs.append(D_OUTRO)
    encode(frames, durs, out)
    shutil.rmtree(tmp, ignore_errors=True)
    write_meta(cfg, days, posts, out.with_suffix(".txt"))
    print(f"Short -> {out}")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--week-ending", help="the Sunday the week ends on (YYYY-MM-DD)")
    ap.add_argument("--auto", action="store_true", help="on Sundays, build this week's Short")
    ap.add_argument("--date", help="treat this as today (for --auto)")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if args.week_ending:
        build(date.fromisoformat(args.week_ending), args.force)
    elif args.auto:
        today = S.today_for(S.load_config(), args.date)
        if today.weekday() == 6:
            build(today, args.force)
        else:
            print("Not Sunday — no weekly Short today.")
    else:
        ap.error("give --week-ending or --auto")


if __name__ == "__main__":
    main()
