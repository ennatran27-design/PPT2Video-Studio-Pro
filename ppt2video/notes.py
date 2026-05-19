"""Extract speaker notes from each slide."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pptx import Presentation


@dataclass
class SlideNotes:
    index: int
    notes: str


def extract_notes(pptx_path: str | Path) -> list[SlideNotes]:
    prs = Presentation(str(pptx_path))
    result: list[SlideNotes] = []

    for i, slide in enumerate(prs.slides):
        text = ""
        if slide.has_notes_slide:
            notes_frame = slide.notes_slide.notes_text_frame
            if notes_frame is not None:
                text = (notes_frame.text or "").strip()
        result.append(SlideNotes(index=i, notes=text))

    return result
