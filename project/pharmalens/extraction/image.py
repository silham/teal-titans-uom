"""Image preparation.

The image is normalised once (orientation applied, longest edge capped) and that
normalised copy is what gets stored, sent to the provider and shown to the
pharmacist, so bounding boxes mean the same pixels everywhere.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 12 * 1024 * 1024


class ImageError(ValueError):
    pass


@dataclass(frozen=True)
class PreparedImage:
    data: bytes
    media_type: str
    width: int
    height: int


def prepare_image(raw: bytes, max_edge: int) -> PreparedImage:
    if not raw:
        raise ImageError("The uploaded file is empty.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ImageError("The image is larger than 12 MB.")
    try:
        with Image.open(io.BytesIO(raw)) as opened:
            opened.load()
            upright = opened.getexif().get(0x0112, 1) in (None, 1)
            image = ImageOps.exif_transpose(opened)
            fmt = (opened.format or "").upper()
    except (UnidentifiedImageError, OSError) as exc:
        raise ImageError("The file is not a readable image (use PNG, JPEG or WebP).") from exc

    longest = max(image.size)
    unchanged = longest <= max_edge and upright and fmt in {"PNG", "JPEG"}
    if unchanged:
        # Keep the original bytes: no re-encoding, and fixture images keep their hash.
        return PreparedImage(raw, f"image/{fmt.lower()}", image.width, image.height)

    if longest > max_edge:
        scale = max_edge / longest
        image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))),
                             Image.LANCZOS)
    if image.mode not in {"RGB", "L"}:
        image = image.convert("RGB")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return PreparedImage(buffer.getvalue(), "image/png", image.width, image.height)
