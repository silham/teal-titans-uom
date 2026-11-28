#!/usr/bin/env python3
"""Draws the app icon and launch image from the brand mark (the web's 16x16 magnifier). Needs Pillow.

Run from apps/patient, then regenerate the platform files:
    python3 tool/brand_assets.py
    dart run flutter_launcher_icons
    dart run flutter_native_splash:create
These are placeholders until real brand artwork exists.
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).parent / "brand"
TEAL = (15, 118, 110, 255)
TEAL_DARK = (11, 90, 84, 255)
WHITE = (255, 255, 255, 255)


def magnifier(image: Image.Image, share: float) -> None:
    """Draw the mark centred, `share` of the image wide."""
    side = image.width
    # In the 16x16 grid the strokes cover 1.9..14.9.
    low, high = 1.9, 14.9
    s = side * share / (high - low)
    off = side / 2 - (low + high) / 2 * s
    p = lambda v: off + v * s
    width = 1.8 * s
    draw = ImageDraw.Draw(image)
    outer = 4.2 + 0.9
    draw.ellipse([p(7 - outer), p(7 - outer), p(7 + outer), p(7 + outer)], outline=WHITE, width=round(width))
    draw.line([p(10.2), p(10.2), p(14), p(14)], fill=WHITE, width=round(width))
    for x in (10.2, 14):  # round caps
        draw.ellipse([p(x) - width / 2, p(x) - width / 2, p(x) + width / 2, p(x) + width / 2], fill=WHITE)


def render(name: str, size: int, share: float, background=None) -> None:
    big = size * 4  # supersample for smooth edges
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    if background == "gradient":
        ramp = Image.linear_gradient("L").resize((big, big))
        image = Image.composite(Image.new("RGBA", (big, big), TEAL), Image.new("RGBA", (big, big), TEAL_DARK), ramp)
    magnifier(image, share)
    image = image.resize((size, size), Image.LANCZOS)
    if background:
        image = image.convert("RGB")  # iOS icons may not be transparent
    image.save(OUT / name)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    render("icon.png", 1024, 0.56, background="gradient")
    render("icon_foreground.png", 1024, 0.40)  # inside the adaptive icon's safe zone
    render("splash.png", 512, 0.62)
    render("splash_android12.png", 1152, 0.40)
