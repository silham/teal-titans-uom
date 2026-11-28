#!/usr/bin/env python3
"""Makes every PharmaLens logo file from brand/logo-original.png. Needs Pillow and numpy.

Run from the repository root:
    python3 scripts/make_brand_assets.py
then, in each of mobile/apps/patient and mobile/apps/pharmacy_scanner:
    dart run flutter_launcher_icons
    dart run flutter_native_splash:create
    git checkout ios/Runner.xcodeproj/project.pbxproj ios/Runner/Info.plist   # unwanted rewrites by those tools

The original has a ragged, speckled edge left by background removal. Its outline is two overlapping
capsules, so the edge is redrawn from that geometry; the artwork inside is not changed. If the logo
file is replaced, update OUTLINE to match it (or remove the cleaning step if its edge is clean).
"""
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / "brand"
WHITE = (255, 255, 255)

# Pixel positions in logo-original.png: each capsule is a line segment and a radius.
OUTLINE = [
    ((625.0, 374.3), (625.0, 897.7), 204.5),  # upright
    ((363.6, 647.0), (886.0, 647.0), 206.5),  # across
]
INSET = 1.0  # pixels trimmed off the outline, to drop the fringe


def distance_outside(width: int, height: int) -> np.ndarray:
    """Signed distance of every pixel centre from the outline: negative inside."""
    y, x = np.mgrid[0:height, 0:width] + 0.5
    best = np.full((height, width), np.inf)
    for (ax, ay), (bx, by), radius in OUTLINE:
        dx, dy = bx - ax, by - ay
        t = np.clip(((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy), 0, 1)
        best = np.minimum(best, np.hypot(x - ax - t * dx, y - ay - t * dy) - radius)
    return best


def clean(original: Image.Image) -> Image.Image:
    pixels = np.asarray(original.convert("RGBA"), dtype=np.float64)
    distance = distance_outside(original.width, original.height)
    alpha = np.clip(0.5 - (distance + INSET), 0, 1)

    # Take colour only from well inside the shape, and spread it outwards to the new edge.
    known = (distance < -6) & (pixels[..., 3] >= 240)
    colour = np.where(known[..., None], pixels[..., :3], 0)
    while ((alpha > 0) & ~known).any():
        total = np.zeros_like(colour)
        count = np.zeros(known.shape)
        for shift in [(dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx]:
            total += np.roll(colour * known[..., None], shift, axis=(0, 1))
            count += np.roll(known, shift, axis=(0, 1))
        new = ~known & (count > 0) & (alpha > 0)
        if not new.any():
            break
        colour[new] = total[new] / count[new][:, None]
        known |= new

    out = np.dstack([colour, alpha * 255]).round().astype(np.uint8)
    out[alpha == 0] = 0
    return Image.fromarray(out)


def master(image: Image.Image) -> Image.Image:
    """A tight 1024px square around the shape."""
    left, top, right, bottom = image.getchannel("A").getbbox()
    side = max(right - left, bottom - top) + 2
    x, y = (left + right - side) / 2, (top + bottom - side) / 2
    return image.resize((1024, 1024), Image.LANCZOS, box=(x, y, x + side, y + side))


def place(logo: Image.Image, path: Path, size: int, share: float, background=None) -> None:
    """The logo centred on a `size` square, `share` of it wide; transparent unless `background`."""
    mark = logo.resize((round(size * share),) * 2, Image.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (*background, 255) if background else (0, 0, 0, 0))
    offset = (size - mark.width) // 2
    canvas.alpha_composite(mark, (offset, offset))
    path.parent.mkdir(parents=True, exist_ok=True)
    (canvas.convert("RGB") if background else canvas).save(path, optimize=True)


def main() -> None:
    logo = master(clean(Image.open(BRAND / "logo-original.png")))
    logo.save(BRAND / "logo.png", optimize=True)

    web = ROOT / "web"
    place(logo, web / "app/icon.png", 256, 1.0)  # browser tab
    place(logo, web / "app/apple-icon.png", 180, 0.78, WHITE)  # iOS home screen; may not be transparent
    place(logo, web / "public/logo.png", 192, 1.0)  # beside the name

    place(logo, ROOT / "mobile/packages/pharmalens_flutter/assets/logo.png", 384, 1.0)

    apps = BRAND / "app"  # sources for both apps' icons and launch screens
    place(logo, apps / "icon.png", 1024, 0.76, WHITE)
    place(logo, apps / "icon_foreground.png", 1024, 0.50)  # Android masks it to about two thirds of the square
    place(logo, apps / "splash.png", 512, 0.94)
    place(logo, apps / "splash_android12.png", 1152, 0.52)  # inside Android 12's circle


if __name__ == "__main__":
    main()
