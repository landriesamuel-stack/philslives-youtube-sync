"""Generate a square transparent watermark PNG in the book palette.

Motif matches the banner: brown wooden cross, olive serpent coil at its
base, on transparency so it sits cleanly over video (upper-right corner).
watermarks.set accepts JPEG/PNG up to 10MB; square 150-1920px recommended.
Local only, no credentials, no uploads. Output: samples/watermark.png
Usage: python3 make_watermark.py
"""
from common import HERE

S = 800
BROWN = (74, 53, 32, 255)    # #4A3520 wood brown
OLIVE = (102, 113, 58, 255)  # #66713A serpent/olive green


def main():
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, top, bottom, arm_y, half_w, arm_half = 400, 90, 640, 300, 48, 190
    d.rectangle([cx - half_w, top, cx + half_w, bottom], fill=BROWN)
    d.rectangle([cx - arm_half, arm_y - half_w, cx + arm_half, arm_y + half_w], fill=BROWN)
    for i, r in enumerate((170, 132, 94)):
        d.arc([cx - r, bottom - 110 - i * 30, cx + r, bottom + 60 - i * 30],
              start=15, end=345, fill=OLIVE, width=28)
    out = HERE / "samples" / "watermark.png"
    out.parent.mkdir(exist_ok=True)
    img.save(out, "PNG")
    print(f"Watermark: {out} ({S}x{S})")


if __name__ == "__main__":
    main()
