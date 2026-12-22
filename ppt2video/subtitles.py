"""Merge per-slide TTS cues into SRT and ToonCraft-style burned-in ASS animated subtitles."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Iterable, Protocol


class _CueLike(Protocol):
    start: timedelta
    end: timedelta
    content: str


def normalize_note_text(text: str) -> str:
    """Collapse PPT note whitespace (incl. vertical tab) for TTS/subtitles."""
    return " ".join(text.replace("\x0b", " ").replace("\r", " ").split())


def _format_srt_timestamp(td: timedelta) -> str:
    total_ms = max(0, int(round(td.total_seconds() * 1000)))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{ms:03d}"


def _format_ass_timestamp(td: timedelta) -> str:
    total_cs = max(0, int(round(td.total_seconds() * 100)))
    hours, rem = divmod(total_cs, 360_000)
    minutes, rem = divmod(rem, 6_000)
    seconds, cs = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{seconds:02d}.{cs:02d}"


def _hex_to_ass_bgr(hex_color: str, alpha: str = "00") -> str:
    h = (hex_color or "#FACC15").strip().lstrip("#")
    if len(h) != 6:
        h = "FACC15"
    return f"&H{alpha}{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def _escape_ass(text: str) -> str:
    return (
        text.replace("\\", r"\\")
        .replace("{", r"\{")
        .replace("}", r"\}")
        .replace("\n", r"\N")
    )


def merge_cues(
    segments: list[tuple[float, Iterable[_CueLike]]],
) -> str:
    """Merge per-slide timed cues into one SRT string."""
    blocks: list[str] = []
    idx = 1
    for start_sec, cues in segments:
        offset = timedelta(seconds=start_sec)
        for cue in cues:
            content = (cue.content or "").strip()
            if not content:
                continue
            start_str = _format_srt_timestamp(cue.start + offset)
            end_str = _format_srt_timestamp(cue.end + offset)
            blocks.append(f"{idx}\n{start_str} --> {end_str}\n{content}")
            idx += 1
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def write_srt(content: str, path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    return out


import sys

_EDGE_PUNCT = ".,;:!?…\"'“”‘’«»()[]{}"
_STANDALONE_PUNCT = {"-", "–", "—", "/", "|", "•", "·", "\\"}


def _clean_caption_word(word: str) -> str:
    """Strip outer punctuation for clean pro-channel subtitles while keeping numbers like 3,5 / 10.000 / 9001:2015."""
    w = word.strip(_EDGE_PUNCT)
    if not w or w in _STANDALONE_PUNCT:
        return ""
    return w


def _clean_caption_line(text: str) -> str:
    words = [_clean_caption_word(tok) for tok in (text or "").split()]
    return " ".join(w for w in words if w)


def find_bundled_fonts_dir() -> Path | None:
    """Locate bundled TTF/OTF font folder (works in dev and frozen PyInstaller app)."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "ppt2video" / "assets" / "fonts")
        candidates.append(Path(sys.executable).resolve().parent / "assets" / "fonts")
    candidates.append(Path(__file__).resolve().parent / "assets" / "fonts")
    for folder in candidates:
        if folder.is_dir() and any(folder.glob("*.ttf")):
            return folder
    return None


def resolve_caption_font() -> str:
    """Use Be Vietnam Pro Bold when bundled, falling back cleanly to Arial."""
    fdir = find_bundled_fonts_dir()
    if fdir and any("bevietnampro" in p.name.lower() for p in fdir.glob("*.ttf")):
        return "Be Vietnam Pro"
    return "Arial"


def _cues_to_timed_words(cues: list[_CueLike]) -> list[dict[str, float | str]]:
    """
    Convert TimedCues into cleaned word-level timestamps.
    Uses exact millisecond `cue.words` directly when provided by PCM/WordBoundary alignment.
    """
    words_out: list[dict[str, float | str]] = []
    for cue in cues:
        exact_words = getattr(cue, "words", None)
        if exact_words:
            n_ew = len(exact_words)
            for idx, (raw_w, ws, we) in enumerate(exact_words):
                clean_w = _clean_caption_word(str(raw_w))
                is_last = idx == n_ew - 1
                clause_break = 1.0 if (is_last or (raw_w and raw_w[-1] in ".,;:!?…")) else 0.0
                sent_end = 1.0 if (is_last and (not raw_w or raw_w[-1] in ".!?…")) else 0.0
                if clean_w:
                    words_out.append(
                        {
                            "w": clean_w,
                            "s": float(ws),
                            "e": max(float(we), float(ws) + 0.03),
                            "clause_end": clause_break,
                            "sent_end": sent_end,
                        }
                    )
                elif words_out:
                    words_out[-1]["e"] = max(float(words_out[-1]["e"]), float(we))
                    if clause_break:
                        words_out[-1]["clause_end"] = 1.0
                    if sent_end:
                        words_out[-1]["sent_end"] = 1.0
            continue

        raw_words = (cue.content or "").strip().split()
        if not raw_words:
            continue
        start_s = cue.start.total_seconds()
        end_s = max(start_s + 0.15, cue.end.total_seconds())
        dur = end_s - start_s
        try:
            from .tts import _vietnamese_spoken_weight

            weights = [
                _vietnamese_spoken_weight(w) + (0.35 if w and w[-1] in ".,;:!?…" else 0.0)
                for w in raw_words
            ]
        except Exception:
            weights = [
                max(len(w.strip(_EDGE_PUNCT)), 1) + (2.0 if w and w[-1] in ".,;:!?…" else 0.0)
                for w in raw_words
            ]
        total_w = sum(weights) or 1.0
        cur = start_s
        for idx, (raw_w, weight) in enumerate(zip(raw_words, weights)):
            w_end = end_s if idx == len(raw_words) - 1 else cur + dur * (weight / total_w)
            clean_w = _clean_caption_word(raw_w)
            clause_break = 1.0 if (idx == len(raw_words) - 1 or (raw_w and raw_w[-1] in ".,;:!?…")) else 0.0
            sent_end = 1.0 if (idx == len(raw_words) - 1 or (raw_w and raw_w[-1] in ".!?…")) else 0.0
            if clean_w:
                words_out.append(
                    {
                        "w": clean_w,
                        "s": cur,
                        "e": max(w_end, cur + 0.03),
                        "clause_end": clause_break,
                        "sent_end": sent_end,
                    }
                )
            elif words_out:
                words_out[-1]["e"] = max(float(words_out[-1]["e"]), w_end)
                if clause_break:
                    words_out[-1]["clause_end"] = 1.0
            cur = w_end
    return words_out


def _split_balanced_groups(
    timed_words: list[dict[str, float | str]],
    max_words: int = 8,
) -> list[list[dict[str, float | str]]]:
    """Group timed words along natural pauses/clauses and split long clauses evenly."""
    if not timed_words:
        return []

    # First partition into natural spoken clauses (by clause_end / sent_end / audible pause >= 0.24s)
    clauses: list[list[dict[str, float | str]]] = []
    cur: list[dict[str, float | str]] = []
    for i, w in enumerate(timed_words):
        cur.append(w)
        next_gap = (
            float(timed_words[i + 1]["s"]) - float(w["e"])
            if i + 1 < len(timed_words)
            else 1.0
        )
        if w["sent_end"] or w["clause_end"] or next_gap >= 0.24:
            clauses.append(cur)
            cur = []
    if cur:
        clauses.append(cur)

    # Split any clause longer than max_words evenly (e.g., 10 -> 5+5 instead of 8+2)
    groups: list[list[dict[str, float | str]]] = []
    for cl in clauses:
        n = len(cl)
        if n <= max_words:
            groups.append(cl)
        else:
            num_chunks = (n + max_words - 1) // max_words
            base = n // num_chunks
            rem = n % num_chunks
            pos = 0
            for c_idx in range(num_chunks):
                sz = base + (1 if c_idx < rem else 0)
                groups.append(cl[pos : pos + sz])
                pos += sz

    # Merge tiny 1–2 word orphan groups ONLY when gap to neighbor is short (< 0.28s)
    merged: list[list[dict[str, float | str]]] = []
    for grp in groups:
        if (
            merged
            and len(grp) <= 2
            and len(merged[-1]) + len(grp) <= max_words + 1
            and (float(grp[0]["s"]) - float(merged[-1][-1]["e"])) < 0.28
        ):
            merged[-1].extend(grp)
        else:
            merged.append(grp)
    return merged


def _build_karaoke_text(
    content: str,
    duration_sec: float,
    exact_words: list[tuple[str, float, float]] | None = None,
) -> str:
    """Wrap words with ASS \\kf karaoke highlight sweep tags (exact word timings when available)."""
    if exact_words:
        cleaned = [(_clean_caption_word(w), ws, we) for w, ws, we in exact_words]
        cleaned = [(w, ws, we) for w, ws, we in cleaned if w]
        if cleaned:
            parts: list[str] = []
            for idx, (word, ws, we) in enumerate(cleaned):
                nxt_s = cleaned[idx + 1][1] if idx + 1 < len(cleaned) else we
                span = max(0.03, max(we, nxt_s) - ws)
                cs = max(1, int(round(span * 100)))
                parts.append(f"{{\\kf{cs}}}{_escape_ass(word)}")
            return " ".join(parts)

    words = [_clean_caption_word(w) for w in content.split()]
    words = [w for w in words if w]
    if not words:
        return ""
    total_cs = max(10, int(round(duration_sec * 100)))
    weights = [max(len(w), 1) for w in words]
    total_w = sum(weights)
    parts = []
    used = 0
    for idx, (word, w) in enumerate(zip(words, weights)):
        if idx == len(words) - 1:
            cs = max(1, total_cs - used)
        else:
            cs = max(1, int(round(total_cs * w / total_w)))
            used += cs
        parts.append(f"{{\\kf{cs}}}{_escape_ass(word)}")
    return " ".join(parts)


def write_ass_subtitles(
    cues: Iterable[_CueLike],
    path: str | Path,
    *,
    style: str = "tooncraft_pop",
    highlight_color: str = "#FACC15",
    show_bg: bool = False,
    width: int = 1920,
    height: int = 1080,
) -> Path:
    """
    Write an ASS subtitle file for burning pro-channel animated captions onto video.

    Styles:
    - 'tooncraft_pop': Clean broadcast/YouTube style (Be Vietnam Pro, crisp thin outline,
      soft shadow, NO black box by default, millisecond word-synced highlight, punctuation-free).
    - 'karaoke': Smooth word-by-word karaoke sweep (\\kf).
    - 'box': Corporate-grade crisp text on a subtle semi-transparent dark bar.
    - 'ticker': Smooth horizontal scrolling text bar (right-to-left news ticker) at bottom.
    """
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    cue_list = [c for c in cues if (c.content or "").strip()]

    font_name = resolve_caption_font()
    # Pro YouTube / Netflix / VTV broadcast proportion: ~37px at 1080p, ~24px at 720p
    font_size = max(22, int(round(height * 0.034)))
    margin_v = max(24, int(round(height * 0.044)))
    margin_h = max(64, int(round(width * 0.08)))
    pc = "&H00F8FAFC"  # Crisp warm broadcast white (no harsh clipping)
    hc = _hex_to_ass_bgr(highlight_color)

    if style == "tooncraft_pop":
        if show_bg:
            style_line = (
                f"Style: Default,{font_name},{font_size},"
                f"{pc},{hc},&H55090D16,&H55090D16,"
                f"-1,0,0,0,100,100,0.4,0,3,6,0,2,{margin_h},{margin_h},{margin_v},1"
            )
        else:
            # BorderStyle=1: NO black box — sleek thin dark edge + subtle cinema drop-shadow
            style_line = (
                f"Style: Default,{font_name},{font_size},"
                f"{pc},{hc},&H280F172A,&H78000000,"
                f"-1,0,0,0,100,100,0.4,0,1,2.2,1.4,2,{margin_h},{margin_h},{margin_v},1"
            )
    elif style == "box":
        style_line = (
            f"Style: Default,{font_name},{font_size},"
            f"{pc},{pc},&H55090D16,&H55090D16,"
            f"-1,0,0,0,100,100,0.4,0,3,8,0,2,{margin_h},{margin_h},{margin_v},1"
        )
    elif style == "ticker":
        ticker_size = max(20, int(round(height * 0.031)))
        style_line = (
            f"Style: Default,{font_name},{ticker_size},"
            f"{pc},{pc},&H280F172A,&H78000000,"
            f"-1,0,0,0,100,100,0.4,0,1,2.0,1.2,1,0,0,{max(16, int(height * 0.028))},1"
        )
    else:
        # 'karaoke': sweeps SecondaryColour (White) -> PrimaryColour (highlight_color)
        if show_bg:
            style_line = (
                f"Style: Default,{font_name},{font_size},"
                f"{hc},{pc},&H55090D16,&H55090D16,"
                f"-1,0,0,0,100,100,0.4,0,3,6,0,2,{margin_h},{margin_h},{margin_v},1"
            )
        else:
            style_line = (
                f"Style: Default,{font_name},{font_size},"
                f"{hc},{pc},&H280F172A,&H78000000,"
                f"-1,0,0,0,100,100,0.4,0,1,2.2,1.4,2,{margin_h},{margin_h},{margin_v},1"
            )

    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        style_line,
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    if style == "tooncraft_pop" and cue_list:
        timed_words = _cues_to_timed_words(cue_list)
        max_words = 8 if width >= height else 4
        groups = _split_balanced_groups(timed_words, max_words=max_words)

        for g_idx, grp in enumerate(groups):
            next_grp_start = (
                float(groups[g_idx + 1][0]["s"])
                if g_idx + 1 < len(groups)
                else None
            )
            for k, cw in enumerate(grp):
                ts = float(cw["s"])
                if k + 1 < len(grp):
                    te = float(grp[k + 1]["s"])
                else:
                    # Hold last word cleanly through its spoken end without ever overlapping next group
                    te = max(float(cw["e"]), ts + 0.08)
                    if next_grp_start is not None:
                        te = min(te + 0.08, next_grp_start)
                if te <= ts + 0.01:
                    te = ts + 0.03
                    if next_grp_start is not None and k == len(grp) - 1:
                        te = min(te, next_grp_start)
                if te <= ts:
                    continue
                parts = []
                for j, item in enumerate(grp):
                    word_txt = _escape_ass(str(item["w"]))
                    if j == k:
                        # Subtle refined 104% active-word emphasis (no clunky jump)
                        parts.append(f"{{\\c{hc}\\fscx104\\fscy104}}{word_txt}{{\\c{pc}\\fscx100\\fscy100}}")
                    else:
                        parts.append(word_txt)
                lines.append(
                    f"Dialogue: 0,{_format_ass_timestamp(timedelta(seconds=ts))},"
                    f"{_format_ass_timestamp(timedelta(seconds=te))},Default,,0,0,0,,{' '.join(parts)}"
                )
    elif style == "ticker" and cue_list:
        cleaned_chunks = [_clean_caption_line(c.content) for c in cue_list]
        full_text = "   •   ".join(c for c in cleaned_chunks if c)
        start_td = cue_list[0].start
        end_td = cue_list[-1].end
        y_pos = int(height - max(28, height * 0.04))
        est_px = int(len(full_text) * max(20, height * 0.031) * 0.56)
        start_x = width + 40
        end_x = -est_px - 80
        moved = f"{{\\q2\\move({start_x},{y_pos},{end_x},{y_pos})}}{_escape_ass(full_text)}"
        lines.append(
            f"Dialogue: 0,{_format_ass_timestamp(start_td)},{_format_ass_timestamp(end_td)},Default,,0,0,0,,{moved}"
        )
    else:
        for cue in cue_list:
            start_str = _format_ass_timestamp(cue.start)
            end_str = _format_ass_timestamp(cue.end)
            dur = max(0.2, (cue.end - cue.start).total_seconds())
            if style == "karaoke":
                body = _build_karaoke_text(
                    cue.content.strip(),
                    dur,
                    exact_words=getattr(cue, "words", None),
                )
            else:
                body = _escape_ass(_clean_caption_line(cue.content))
            if body:
                lines.append(f"Dialogue: 0,{start_str},{end_str},Default,,0,0,0,,{body}")

    out.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    return out
