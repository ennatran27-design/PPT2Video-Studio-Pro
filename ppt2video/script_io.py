"""Parse, clean, format, and sync per-slide narration scripts with PowerPoint slides."""

from __future__ import annotations

import re
from pathlib import Path

# Matches markers anywhere in text or at line start:
#   [Slide 1]
#   [Slide 1 – 2 | 0:00 – 0:12 — Mở đầu & Agenda]
#   [Slide 9-11 | ...]
#   Slide 3: ...
#   Trang 4 - ...
_BRACKET_MARKER_RE = re.compile(
    r"\[\s*(?:slide|trang)\s*(\d+)(?:\s*[-–—~]\s*(\d+))?[^\]]*\]",
    re.IGNORECASE,
)

_LINE_MARKER_RE = re.compile(
    r"^\s*(?:[=#*\-]+\s*)?(?:slide|trang)\s*(\d+)(?:\s*[-–—~]\s*(\d+))?(?:\s*[:\-–—.|]\s*|\s*[=#*\-]*\s*$)",
    re.IGNORECASE,
)

_SEPARATOR_LINE_RE = re.compile(r"^\s*-{3,}\s*$")


def clean_narration_for_tts(text: str) -> str:
    """
    Clean beat markers ('/' and '//') and punctuation artifacts so Vietnamese TTS
    reads smoothly without pronouncing 'chấm', 'chấm phẩy', 'hai chấm', or 'gạch ngang'.
    Preserves decimal commas (3,5 / 70,4) and thousand separators (10.000).
    """
    s = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    # Convert '//' pause markers into newline breaks
    s = re.sub(r"\s*//+\s*", "\n", s)
    # Convert standalone '/' beat markers into natural space
    s = re.sub(r"\s+/\s+", " ", s)
    # Convert slash between acronyms/words (e.g. HPT/XPT) into brief pause
    s = re.sub(r"(?<=[A-Za-zÀ-ỹ])/(?=[A-Za-zÀ-ỹ])", ", ", s)
    # Replace underscores (e.g. A_18_4_A) with spaces
    s = s.replace("_", " ")
    # Convert year/number ranges (1950 – 2025) to natural Vietnamese
    s = re.sub(r"\b(\d{4})\s*[–—-]\s*(\d{4})\b", r"\1 đến \2", s)
    # Convert spaced dashes (–, —, -) into comma pause
    s = re.sub(r"\s+[–—-]+\s+", ", ", s)
    # Strip quotation marks and brackets that TTS should not vocalize
    s = re.sub(r'["“”«»()\[\]*#]', "", s)
    # Replace ellipsis ('...' or '…') with single period
    s = re.sub(r"…|\.{2,}", ".", s)
    # Replace semicolons (';' -> ',') so TTS never says 'chấm phẩy'
    s = s.replace(";", ",")
    # Preserve colons between digits (e.g. 16:00, ISO 9001:2015) for subtitles & time parsing; replace other colons with comma
    s = re.sub(r"(?<!\d):|:(?!\d)", ",", s)
    # Remove periods after common abbreviations (Ltd., Tp., Mr., ...)
    s = re.sub(r"\b(Ltd|Inc|Corp|Co|Mr|Mrs|Ms|Dr|Tp|TS|ThS)\.", r"\1", s, flags=re.IGNORECASE)
    # Remove stray spaces before punctuation (prevents TTS from reading 'chấm' / 'phẩy')
    s = re.sub(r"\s+([.,!?])", r"\1", s)
    # Collapse duplicate punctuation combinations (e.g. ',.' or ',,' or '.,')
    s = re.sub(r"([.,!?])(?:\s*[.,!?])+", r"\1", s)
    # Clean whitespace per line
    lines = [" ".join(line.split()) for line in s.split("\n")]
    return "\n".join(line for line in lines if line).strip()


def _split_text_across_range(text: str, count: int) -> list[str]:
    """Split a block of narration evenly across `count` consecutive slides at natural boundaries."""
    cleaned = clean_narration_for_tts(text)
    if count <= 1:
        return [cleaned]
    if not cleaned:
        return [""] * count

    # First try splitting by existing paragraphs / '//' breaks
    units = [u.strip() for u in re.split(r"\n+", cleaned) if u.strip()]
    if len(units) < count:
        # Split further into individual sentences
        units = [
            s.strip()
            for s in re.split(r"(?<=[.!?…])\s+|\n+", cleaned)
            if s.strip()
        ]
    if len(units) < count:
        # Split further by clauses (commas/semicolons/colons)
        units = [
            c.strip()
            for c in re.split(r"(?<=[,;:.!?…])\s+|\n+", cleaned)
            if c.strip()
        ]

    if len(units) <= count:
        out = [""] * count
        for i, u in enumerate(units):
            out[i] = u
        return out

    # Balanced greedy partition by character length so slides stay proportional
    total_len = sum(len(u) for u in units)
    buckets: list[list[str]] = [[] for _ in range(count)]
    idx = 0
    for b in range(count):
        remaining_buckets = count - b
        remaining_units = len(units) - idx
        if b == count - 1:
            buckets[b].extend(units[idx:])
            break
        target = sum(len(u) for u in units[idx:]) / remaining_buckets
        acc = 0
        while idx < len(units) and (len(units) - idx) > (remaining_buckets - 1):
            u = units[idx]
            if buckets[b] and acc + len(u) * 0.6 > target:
                break
            buckets[b].append(u)
            acc += len(u)
            idx += 1
        if not buckets[b] and idx < len(units):
            buckets[b].append(units[idx])
            idx += 1

    _ = total_len
    return [" ".join(b).strip() for b in buckets]


def parse_script_text(
    raw_text: str,
    slide_count: int,
    *,
    clean_slashes: bool = True,
) -> list[str]:
    """
    Parse a narration script into a list of exactly `slide_count` strings,
    one per PowerPoint slide.

    Handles:
    1. Bracket markers anywhere (even inline on 1 line):
       [Slide 1], [Slide 1 – 2 | 0:00 – 0:12 — Mở đầu], [Slide 9 – 11 | ...]
    2. Line-start markers: Slide 1:, Trang 2:, # Slide 3
    3. Divider lines (`---`)
    4. Blank-line separated paragraphs
    """
    if slide_count <= 0:
        return []

    text = raw_text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return [""] * slide_count

    # Mode 1: Bracket markers [Slide N ...] or [Slide A - B ...] (works even inline!)
    bracket_hits = list(_BRACKET_MARKER_RE.finditer(text))
    if bracket_hits:
        scripts = [""] * slide_count
        for pos, match in enumerate(bracket_hits):
            start_num = int(match.group(1))
            end_num = int(match.group(2)) if match.group(2) else start_num
            if end_num < start_num:
                start_num, end_num = end_num, start_num

            body_start = match.end()
            body_end = (
                bracket_hits[pos + 1].start()
                if pos + 1 < len(bracket_hits)
                else len(text)
            )
            body = text[body_start:body_end].strip()
            if clean_slashes:
                body = clean_narration_for_tts(body)

            clamped_start = max(1, min(slide_count, start_num))
            clamped_end = max(clamped_start, min(slide_count, end_num))
            span = clamped_end - clamped_start + 1
            parts = _split_text_across_range(body, span) if span > 1 else [body]
            for offset, part in enumerate(parts):
                s_idx = (clamped_start - 1) + offset
                if 0 <= s_idx < slide_count and part:
                    if scripts[s_idx]:
                        scripts[s_idx] = f"{scripts[s_idx]}\n{part}".strip()
                    else:
                        scripts[s_idx] = part
        return scripts

    lines = text.split("\n")

    # Mode 2: Line-start `Slide N:` / `Trang N:` markers
    line_hits: list[tuple[int, int, int, str]] = []
    for line_idx, line in enumerate(lines):
        m = _LINE_MARKER_RE.match(line)
        if m:
            s_num = int(m.group(1))
            e_num = int(m.group(2)) if m.group(2) else s_num
            rest = line[m.end() :].strip()
            line_hits.append((line_idx, s_num, e_num, rest))

    if line_hits:
        scripts = [""] * slide_count
        for pos, (start_line, s_num, e_num, first_rest) in enumerate(line_hits):
            end_line = (
                line_hits[pos + 1][0] if pos + 1 < len(line_hits) else len(lines)
            )
            body_lines: list[str] = []
            if first_rest:
                body_lines.append(first_rest)
            body_lines.extend(lines[start_line + 1 : end_line])
            body = "\n".join(body_lines).strip()
            if clean_slashes:
                body = clean_narration_for_tts(body)

            if e_num < s_num:
                s_num, e_num = e_num, s_num
            clamped_start = max(1, min(slide_count, s_num))
            clamped_end = max(clamped_start, min(slide_count, e_num))
            span = clamped_end - clamped_start + 1
            parts = _split_text_across_range(body, span) if span > 1 else [body]
            for offset, part in enumerate(parts):
                idx = (clamped_start - 1) + offset
                if 0 <= idx < slide_count and part:
                    scripts[idx] = f"{scripts[idx]}\n{part}".strip() if scripts[idx] else part
        return scripts

    # Mode 3: Explicit `---` separators
    if any(_SEPARATOR_LINE_RE.match(line) for line in lines):
        chunks: list[str] = []
        buf: list[str] = []
        for line in lines:
            if _SEPARATOR_LINE_RE.match(line):
                c = "\n".join(buf).strip()
                chunks.append(clean_narration_for_tts(c) if clean_slashes else c)
                buf = []
            else:
                buf.append(line)
        c = "\n".join(buf).strip()
        chunks.append(clean_narration_for_tts(c) if clean_slashes else c)
        return _fit_chunks_to_slides(chunks, slide_count)

    # Mode 4: Blank-line separated paragraphs
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", text) if p.strip()]
    if clean_slashes:
        paragraphs = [clean_narration_for_tts(p) for p in paragraphs]
    return _fit_chunks_to_slides(paragraphs, slide_count)


def _fit_chunks_to_slides(chunks: list[str], slide_count: int) -> list[str]:
    scripts = [""] * slide_count
    if len(chunks) <= slide_count:
        for i, chunk in enumerate(chunks):
            scripts[i] = chunk
    else:
        for i in range(slide_count - 1):
            scripts[i] = chunks[i]
        scripts[slide_count - 1] = "\n\n".join(c for c in chunks[slide_count - 1 :] if c)
    return scripts


def load_script_file(script_path: str | Path, slide_count: int) -> list[str]:
    raw = Path(script_path).read_text(encoding="utf-8-sig")
    return parse_script_text(raw, slide_count)


def format_script_text(scripts: list[str]) -> str:
    """Format per-slide scripts into an editable `[Slide N]` text document."""
    blocks: list[str] = []
    for i, text in enumerate(scripts, start=1):
        body = (text or "").strip()
        blocks.append(f"[Slide {i}]\n{body}" if body else f"[Slide {i}]\n")
    return "\n\n".join(blocks).rstrip() + "\n"


def save_notes_to_pptx(
    pptx_path: str | Path,
    scripts: list[str],
    output_pptx: str | Path | None = None,
) -> Path:
    """Write per-slide narration scripts back into the PowerPoint Speaker Notes."""
    from pptx import Presentation

    src = Path(pptx_path).resolve()
    dst = Path(output_pptx).resolve() if output_pptx else src
    prs = Presentation(str(src))
    for i, slide in enumerate(prs.slides):
        if i >= len(scripts):
            break
        notes_slide = slide.notes_slide
        tf = notes_slide.notes_text_frame
        if tf is not None:
            tf.text = (scripts[i] or "").strip()
    prs.save(str(dst))
    return dst
