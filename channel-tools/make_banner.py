"""Generate a 2560x1440 YouTube channel banner mock in the book palette.

Colours/motif come from the *Treasure and Genius in Genesis* cover
(see config.json "branding"): parchment cream to light-green gradient,
brown wooden cross, green serpent/olive accents, brown serif-style title.
Local only, no credentials, no uploads. Output: samples/banner-mock.jpg
All text/motif kept inside the 1235x338 centre safe area (x 662-1897,
y 551-889) so mobile/TV crops never cut it.
Usage: python3 make_banner.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from common import CONFIG, HERE

W, H = 2560, 1440
CREAM = (244, 236, 216)      # #F4ECD8 parchment
LIGHT_GREEN = (205, 216, 178)  # cover gradient foot
BROWN = "#4A3520"
DARK = "#38271A"
OLIVE = "#66713A"


def font(candidates, size):
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def main():
    style = CONFIG["style"]
    img = Image.new("RGB", (W, H), CREAM)
    px = img.load()
    for y in range(H):
        t = y / H
        row = tuple(int(CREAM[i] + (LIGHT_GREEN[i] - CREAM[i]) * t) for i in range(3))
        for x in range(0, W, 4):
            for dx in range(4):
                px[x + dx, y] = row
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 26], fill=OLIVE)
    d.rectangle([0, H - 26, W, H], fill=BROWN)

    # Safe area: 1235x338 centred -> x 662..1897, y 551..889.
    # Small wooden cross motif inside safe area, left of text.
    cx, top, bottom, arm_y, half_w, arm_half = 760, 575, 865, 665, 20, 75
    d.rectangle([cx - half_w, top, cx + half_w, bottom], fill=BROWN)
    d.rectangle([cx - arm_half, arm_y - half_w, cx + arm_half, arm_y + half_w], fill=BROWN)
    for i, r in enumerate((70, 52, 36)):
        d.arc([cx - r, bottom - 48 - i * 14, cx + r, bottom + 22 - i * 14],
              start=15, end=345, fill=OLIVE, width=12)

    bold, regular = style["font_bold_candidates"], style["font_regular_candidates"]
    tx = 880
    d.text((tx, 565), "SCRIPTURE &", font=font(bold, 76), fill=DARK)
    d.text((tx, 650), "DISCIPLESHIP", font=font(bold, 76), fill=DARK)
    d.text((tx + 2, 745), "with Dr. Phil Heath", font=font(regular, 44), fill=BROWN)
    d.text((tx + 2, 805), "Author of Treasure and Genius in Genesis",
           font=font(regular, 32), fill=OLIVE)

    out = HERE / "samples" / "banner-mock.jpg"
    out.parent.mkdir(exist_ok=True)
    img.save(out, "JPEG", quality=90)
    print(f"Banner mock: {out} ({W}x{H})")


if __name__ == "__main__":
    main()
