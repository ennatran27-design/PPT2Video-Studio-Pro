"""Merge per-slide edge-tts cues into one SRT file."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from edge_tts.srt_composer import Subtitle, compose
from edge_tts.submaker import SubMaker


def normalize_note_text(text: str) -> str:
    """Collapse PPT note whitespace (incl. vertical tab) for TTS/subtitles."""
    return " ".join(text.replace("\x0b", " ").replace("\r", " ").split())


def merge_submakers(
    segments: list[tuple[float, SubMaker]],
) -> str:
    """
    Merge slide SubMakers into one SRT.

    Args:
        segments: list of (start_offset_seconds, SubMaker) per slide with speech.
    """
    all_cues: list[Subtitle] = []
    for start_sec, maker in segments:
        offset = timedelta(seconds=start_sec)
        for cue in maker.cues:
            all_cues.append(
                Subtitle(
                    index=None,
                    start=cue.start + offset,
                    end=cue.end + offset,
                    content=cue.content,
                )
            )

    for i, cue in enumerate(all_cues, start=1):
        cue.index = i

    return compose(all_cues)


def write_srt(content: str, path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    return out
