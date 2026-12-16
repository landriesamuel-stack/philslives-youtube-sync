"""Generate a 2560x1440 YouTube channel banner mock in the book palette.

Colours/motif come from the *Treasure and Genius in Genesis* cover
(see config.json "branding"): parchment cream to light-green gradient,
brown wooden cross, green serpent/olive accents, brown serif-style title.
Local only, no credentials, no uploads. Output: samples/banner-mock.jpg
Text is kept inside YouTube's 1546x423 centre safe area.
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

    # Wooden cross motif, right of the safe area text block.
    cx, top, bottom, arm_y, half_w, arm_half = 1980, 330, 1110, 560, 55, 210
    d.rectangle([cx - half_w, top, cx + half_w, bottom], fill=BROWN)
    d.rectangle([cx - arm_half, arm_y - half_w, cx + arm_half, arm_y + half_w], fill=BROWN)
    # Serpent coil at the base (stylised olive arcs).
    for i, r in enumerate((190, 150, 110)):
        d.arc([cx - r, bottom - 130 - i * 34, cx + r, bottom + 60 - i * 34],
              start=15, end=345, fill=OLIVE, width=30)

    bold, regular = style["font_bold_candidates"], style["font_regular_candidates"]
    d.text((507, 520), "SCRIPTURE &", font=font(bold, 120), fill=DARK)
    d.text((507, 660), "DISCIPLESHIP", font=font(bold, 120), fill=DARK)
    d.text((510, 820), "with Dr. Phil Heath", font=font(regular, 64), fill=BROWN)
    d.text((510, 910), "Author of Treasure and Genius in Genesis",
           font=font(regular, 46), fill=OLIVE)

    out = HERE / "samples" / "banner-mock.jpg"
    out.parent.mkdir(exist_ok=True)
    img.save(out, "JPEG", quality=90)
    print(f"Banner mock: {out} ({W}x{H})")


if __name__ == "__main__":
    main()
