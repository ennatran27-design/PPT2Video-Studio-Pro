"""Detect slides that need animated (video) export instead of static PNG."""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE


def slide_has_embedded_media(pptx_path: str | Path, slide_index: int) -> bool:
    """True if slide (0-based index) contains embedded video/audio shapes."""
    prs = Presentation(str(pptx_path))
    if slide_index < 0 or slide_index >= len(prs.slides):
        return False
    slide = prs.slides[slide_index]
    for shape in slide.shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.MEDIA:
            return True
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            for child in shape.shapes:
                if child.shape_type == MSO_SHAPE_TYPE.MEDIA:
                    return True
    return False


def slides_needing_animation(pptx_path: str | Path) -> set[int]:
    """Return 0-based slide indices that should use PowerPoint CreateVideo export."""
    prs = Presentation(str(pptx_path))
    result: set[int] = set()
    for i, slide in enumerate(prs.slides):
        for shape in slide.shapes:
            if shape.shape_type == MSO_SHAPE_TYPE.MEDIA:
                result.add(i)
                break
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                if any(
                    c.shape_type == MSO_SHAPE_TYPE.MEDIA for c in shape.shapes
                ):
                    result.add(i)
                    break
    return result
