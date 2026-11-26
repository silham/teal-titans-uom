"""Offline mock provider.

Recognises the bundled fixture images by their SHA-256 and returns what a
careful reader would produce for them. Any other image yields an empty
extraction, so the confirmation step asks staff to type the lines in. No image
leaves the machine.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..contracts.extraction import ExtractedField, ExtractedItem, ExtractionOutput
from ..kb.loader import KnowledgeBase
from .base import ExtractionProvider

_FORM_ABBREVIATION = {"tablet": "Tab.", "capsule": "Cap.", "syrup": "Syr.", "inhaler": "Inh."}


def written_line(item: dict) -> dict[str, str | None]:
    """How each field is written on the rendered fixture image."""
    strength = item.get("strength")
    duration = item.get("duration")
    return {
        "form": _FORM_ABBREVIATION.get(item.get("form") or "", item.get("form")),
        "drug_name": item.get("drug_name"),
        "strength": strength.replace(" mg", "mg").replace(" ml", "ml") if strength else None,
        "dose": item.get("dose"),
        "frequency": item.get("frequency"),
        "duration": f"x {duration}" if duration else None,
    }


class MockProvider(ExtractionProvider):
    name = "mock"
    external = False

    def __init__(self, data_dir: Path) -> None:
        self._dir = Path(data_dir) / "fixtures" / "prescriptions"

    def _manifest(self) -> dict:
        path = self._dir / "manifest.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"images": {}}

    def _labels(self) -> dict[str, dict]:
        payload = json.loads((self._dir / "labels.json").read_text(encoding="utf-8"))
        return {p["prescription_id"]: p for p in payload["prescriptions"]}

    async def extract(
        self, *, image: bytes, media_type: str, width: int, height: int, prescription_id: str,
        source_image: str | None, kb: KnowledgeBase,
    ) -> ExtractionOutput:
        digest = hashlib.sha256(image).hexdigest()
        entry = self._manifest()["images"].get(digest)
        label = self._labels().get(entry["prescription_id"]) if entry else None
        if not entry or not label:
            return ExtractionOutput(
                prescription_id=prescription_id,
                source_image=source_image,
                items=[],
                unreadable_regions=[
                    "Offline demo reader: this image is not one of the bundled samples, so nothing "
                    "was read automatically. Enter the medication lines by hand."
                ],
                image_quality="fair",
            )
        boxes = {int(k): v for k, v in entry.get("bboxes", {}).items()}
        items = []
        for raw in label["items"]:
            written = written_line(raw)
            fields = {
                name: ExtractedField(value=raw.get(name), raw_text=written.get(name), confidence="high")
                for name in ("drug_name", "strength", "form", "dose", "frequency", "duration")
            }
            items.append(ExtractedItem(line_no=raw["line_no"], bbox=boxes.get(raw["line_no"]), **fields))
        return ExtractionOutput(
            prescription_id=prescription_id,
            source_image=source_image,
            prescriber=ExtractedField(value=label.get("prescriber"), raw_text=label.get("prescriber")),
            date=ExtractedField(value=label.get("date"), raw_text=label.get("date")),
            items=items,
            image_quality="good",
        )
