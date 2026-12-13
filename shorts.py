#!/usr/bin/env python3
"""
Weekly Artist Spotlight YouTube Short (1080x1920, no audio).

  python shorts.py --week-ending 2026-12-20     # Mon 14 - Sun 20 December
  python shorts.py --auto                       # on a Sunday: this week, if all seven cards exist

Reuses the seven daily cards in public/posts/, adds an intro and an outro with all
seven covers, and encodes public/shorts/spotlight-YYYY-MM-DD.mp4 with crossfades.
Ends with the BatDan Like/Subscribe outro (assets/batdan-outro.mp4), which keeps its own sound;
the rest is silent, so add a track in the YouTube app when you upload.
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
D_INTRO, D_CARD, D_OUTRO, XFADE = 2.6, 4.2, 5.0, 0.5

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
        # the outro keeps its own sound; silence before it
        parts.append(f"[{n}:a]adelay={int(start * 1000)}:all=1[aout]")
        maps += ["-map", "[aout]", "-c:a", "aac", "-b:a", "160k"]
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
    credits = ["Cover details via Comic Vine (comicvine.gamespot.com)."]
    if any(str(p.get("issue_id", "")).startswith("archive-") for p in posts):
        credits.append("Jock covers via the Jock Archive (jock-archive.vercel.app).")
    desc = ("Seven artists, seven covers: this week's daily Artist Spotlight.\n\n"
            + "\n".join(lines) + "\n\nWhich was your favourite? Tell me in the comments.\n\n"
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
