"""Generate consistent 1280x720 thumbnails from state.json titles.

Local only, no credentials, no uploads. Output: channel-tools/thumbnails/<youtube_id or fb_id>.jpg
Usage: python3 make_thumbnails.py [--uploaded-only] [--contact-sheet]
"""
import argparse
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from common import CONFIG, HERE, classify, load_videos, short_title

W, H = 1280, 720


def font(candidates, size):
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def wrap(draw, text, fnt, max_width):
    lines, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=fnt) <= max_width or not current:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def make(entry, out_path):
    style, series = CONFIG["style"], classify(entry)
    img = Image.new("RGB", (W, H), style["background"])
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 18], fill=style["accent"])
    d.rectangle([0, H - 110, W, H], fill=style["panel"])
    d.rectangle([64, 120, 84, 560], fill=series["colour"])  # series colour bar

    brand_f = font(style["font_bold_candidates"], 40)
    d.text((64, 52), CONFIG["short_brand"], font=brand_f, fill=style["accent"])

    title = short_title(entry)
    size = 92
    while size > 44:
        fnt = font(style["font_bold_candidates"], size)
        lines = wrap(d, title, fnt, W - 220)
        if len(lines) <= 4 and len(lines) * (size + 14) <= 430:
            break
        size -= 8
    y = 150
    for line in lines[:4]:
        d.text((130, y), line, font=fnt, fill=style["text"])
        y += size + 14

    foot_f = font(style["font_regular_candidates"], 38)
    d.text((64, H - 82), "with Dr. Phil Heath", font=foot_f, fill=style["muted"])
    tag = series["name"].split(" — ")[0].upper()
    tw = d.textlength(tag, font=foot_f)
    d.text((W - 64 - tw, H - 82), tag, font=foot_f, fill=style["muted"])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "JPEG", quality=90)
    return out_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uploaded-only", action="store_true")
    ap.add_argument("--contact-sheet", action="store_true")
    args = ap.parse_args()
    videos = load_videos()
    if args.uploaded_only:
        videos = [v for v in videos if v["uploaded"]]
    paths = []
    for v in videos:
        name = v["youtube_id"] if v["uploaded"] else f"backlog-{v['fb_id']}"
        paths.append(make(v, HERE / "thumbnails" / f"{name}.jpg"))
    print(f"Wrote {len(paths)} thumbnails to {HERE / 'thumbnails'}")
    if args.contact_sheet and paths:
        cols, tw = 4, 400
        th = tw * 9 // 16
        rows = (len(paths) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * tw, rows * th), "#000000")
        for i, p in enumerate(paths):
            sheet.paste(Image.open(p).resize((tw, th)), ((i % cols) * tw, (i // cols) * th))
        out = HERE / "samples" / "contact-sheet.jpg"
        out.parent.mkdir(exist_ok=True)
        sheet.save(out, "JPEG", quality=88)
        print(f"Contact sheet: {out}")


if __name__ == "__main__":
    main()
