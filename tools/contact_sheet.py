"""Contact sheets of an artist's curated cover images, to check them by eye."""
import csv, io, sys, requests
from PIL import Image, ImageDraw, ImageFont
rows = [r for r in csv.DictReader(open(sys.argv[1])) if r.get("image")]
W, H, T, C, P, PER = 260, 396, 44, 6, 10, 18
font = ImageFont.truetype("assets/fonts/Anton-Regular.ttf", 28) if __import__("os").path.exists("assets/fonts/Anton-Regular.ttf") else ImageFont.load_default()
ua = {"User-Agent": "BatDan artist-spotlight contact sheet"}
for s in range(0, len(rows), PER):
    chunk = rows[s:s + PER]; nr = -(-len(chunk) // C)
    sheet = Image.new("RGB", (C * (W + P) + P, nr * (H + T + P) + P), (11, 42, 92)); d = ImageDraw.Draw(sheet)
    for k, r in enumerate(chunk):
        x = P + (k % C) * (W + P); y = P + (k // C) * (H + T + P)
        try:
            im = Image.open(io.BytesIO(requests.get(r["image"].replace("/original/", "/scale_large/"), headers=ua, timeout=60).content)).convert("RGB")
            sc = max(W / im.width, H / im.height); im = im.resize((round(im.width * sc), round(im.height * sc)))
            im = im.crop(((im.width - W) // 2, (im.height - H) // 2, (im.width - W) // 2 + W, (im.height - H) // 2 + H)); sheet.paste(im, (x, y))
        except Exception as e:
            d.rectangle([x, y, x + W, y + H], fill=(140, 0, 0)); print("fail", r["issues"], e)
        name = ("TMWSL" if "Joker" in r["series"] else "Detective") + " #" + r["issues"]
        d.text((x + W / 2, y + H + 6), f"{s + k + 1}. {name}", font=font, fill="white", anchor="ma")
    out = f"public/check/bermejo-{s // PER + 1}.jpg"; __import__("os").makedirs("public/check", exist_ok=True)
    sheet.save(out, quality=85); print(out, sheet.size)
