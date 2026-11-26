"""Render the development fixture prescriptions as printed-style images.

    docker compose run --rm -v "$PWD:/repo" api python /repo/scripts/make_fixture_images.py /repo/data

Reads data/fixtures/prescriptions/labels.json and writes one PNG per prescription
plus manifest.json (image SHA-256 -> prescription and per-line bounding boxes),
which is what the offline mock extraction provider looks images up in.

These are synthetic, typed samples. They exercise the pipeline; they say nothing
about accuracy on real handwriting. The real image set is Ashfak's deliverable.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "project"))
from pharmalens.extraction.mock import written_line  # noqa: E402

WIDTH, HEIGHT = 1000, 640
INK, FAINT = (25, 30, 45), (120, 125, 140)


def font(size: int) -> ImageFont.ImageFont:
    return ImageFont.load_default(size=size)


def render(label: dict) -> tuple[Image.Image, dict[int, list[int]]]:
    image = Image.new("RGB", (WIDTH, HEIGHT), (253, 252, 248))
    draw = ImageDraw.Draw(image)
    draw.text((60, 40), label.get("prescriber") or "", font=font(30), fill=INK)
    draw.text((60, 84), "General Practice Clinic (synthetic sample)", font=font(18), fill=FAINT)
    draw.text((WIDTH - 250, 48), f"Date: {label.get('date') or ''}", font=font(20), fill=INK)
    draw.line((60, 122, WIDTH - 60, 122), fill=FAINT, width=2)
    draw.text((60, 150), "Rx", font=font(40), fill=INK)

    boxes: dict[int, list[int]] = {}
    y = 230
    for item in label["items"]:
        written = written_line(item)
        left = f"{item['line_no']}.  {written['form'] or ''} {written['drug_name']} {written['strength'] or ''}"
        right = "   ".join(p for p in (written["dose"], written["frequency"], written["duration"]) if p)
        text = f"{left}     {right}"
        draw.text((80, y), text, font=font(26), fill=INK)
        x1, y1, x2, y2 = draw.textbbox((80, y), text, font=font(26))
        boxes[item["line_no"]] = [x1 - 10, y1 - 8, x2 + 10, y2 + 8]
        y += 70
    draw.line((60, HEIGHT - 110, WIDTH - 60, HEIGHT - 110), fill=FAINT, width=1)
    draw.text((60, HEIGHT - 90), "SYNTHETIC SAMPLE FOR SOFTWARE TESTING. NOT A REAL PRESCRIPTION.",
              font=font(16), fill=FAINT)
    return image, boxes


def main(data_dir: Path) -> None:
    folder = data_dir / "fixtures" / "prescriptions"
    labels = json.loads((folder / "labels.json").read_text(encoding="utf-8"))["prescriptions"]
    manifest: dict = {
        "_synthetic_fixture": True,
        "_about": "Written by scripts/make_fixture_images.py. Maps image SHA-256 to its label and line boxes.",
        "images": {},
    }
    for label in labels:
        image, boxes = render(label)
        path = folder / label["image"]
        image.save(path, format="PNG", optimize=True)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest["images"][digest] = {
            "prescription_id": label["prescription_id"],
            "image": label["image"],
            "width": WIDTH,
            "height": HEIGHT,
            "bboxes": {str(k): v for k, v in boxes.items()},
        }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(labels)} images and manifest.json to {folder}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "data")
