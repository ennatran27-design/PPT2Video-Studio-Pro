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


def _word_spoken_weight(word: str) -> float:
    """Estimate natural spoken duration weight for Latin/English/Polish/Vietnamese words."""
    clean = _clean_caption_word(word)
    if not clean:
        return 0.5
    # Count vowel groups as an approximation of syllable count, blended with length
    vowels = "aeiouyąęóáàảãạăắằẳẵặâấầẩẫậéèẻẽẹêếềểễệíìỉĩịóòỏõọôốồổỗộơớờởỡợúùủũụưứừửữựýỳỷỹỵ"
    low = clean.lower()
    syllables = 0
    in_v = False
    for ch in low:
        if ch in vowels:
            if not in_v:
                syllables += 1
                in_v = True
        else:
            in_v = False
    syllables = max(1, syllables)
    return 0.65 * syllables + 0.22 * len(clean) + (0.45 if any(c.isdigit() for c in clean) else 0.0)


def _split_words_into_k(words: list[str], k: int) -> list[list[str]]:
    """Split a word list evenly into exactly k balanced chunks (never returning empty chunks if words is non-empty)."""
    if k <= 1:
        return [list(words)]
    n = len(words)
    if n == 0:
        return [[] for _ in range(k)]
    if n < k:
        # Hold the short phrase cleanly across all k sub-segments so the companion line never vanishes
        return [list(words) for _ in range(k)]
    base, rem = divmod(n, k)
    chunks: list[list[str]] = []
    pos = 0
    for idx in range(k):
        sz = base + (1 if idx < rem else 0)
        chunks.append(words[pos : pos + sz])
        pos += sz
    return chunks


def _cue_speech_window(cue: _CueLike) -> tuple[float, float]:
    """Return the exact spoken speech envelope (start_s, end_s) of a cue from PCM/WordBoundary alignment when present."""
    exact_words = getattr(cue, "words", None)
    if exact_words:
        s = float(exact_words[0][1])
        e = max(s + 0.12, float(exact_words[-1][2]))
        return s, e
    s = cue.start.total_seconds()
    e = max(s + 0.12, cue.end.total_seconds())
    return s, e


def _partition_window_weights(
    start_s: float,
    end_s: float,
    weights: list[float],
) -> list[tuple[float, float]]:
    """Partition [start_s, end_s] into contiguous sub-windows proportional to weights."""
    if not weights:
        return []
    total = sum(max(0.1, w) for w in weights) or 1.0
    dur = max(0.06, end_s - start_s)
    out: list[tuple[float, float]] = []
    cur = start_s
    for idx, w in enumerate(weights):
        nxt = end_s if idx == len(weights) - 1 else cur + dur * (max(0.1, w) / total)
        out.append((cur, max(nxt, cur + 0.02)))
        cur = nxt
    return out


def _emit_pop_word_events(
    words: list[str],
    seg_s: float,
    seg_e: float,
    *,
    layer: int,
    style_name: str,
    active_color: str,
    idle_color: str,
    spoken_color: str | None = None,
    pop_scale: int = 104,
) -> list[str]:
    """Emit word-by-word running highlight ASS Dialogue lines across an exact [seg_s, seg_e] window."""
    if not words or seg_e <= seg_s + 0.005:
        return []
    weights = [_word_spoken_weight(w) for w in words]
    slots = _partition_window_weights(seg_s, seg_e, weights)
    events: list[str] = []
    for k, (ts, te) in enumerate(slots):
        if k + 1 < len(slots):
            te = slots[k + 1][0]
        else:
            te = seg_e
        if te <= ts + 0.005:
            continue
        parts: list[str] = []
        for j, raw_w in enumerate(words):
            word_txt = _escape_ass(raw_w)
            if j == k:
                parts.append(
                    f"{{\\c{active_color}\\fscx{pop_scale}\\fscy{pop_scale}}}{word_txt}"
                    f"{{\\c{idle_color}\\fscx100\\fscy100}}"
                )
            elif spoken_color is not None and j < k:
                parts.append(f"{{\\c{spoken_color}}}{word_txt}{{\\c{idle_color}}}")
            else:
                parts.append(word_txt)
        events.append(
            f"Dialogue: {layer},{_format_ass_timestamp(timedelta(seconds=ts))},"
            f"{_format_ass_timestamp(timedelta(seconds=te))},{style_name},,0,0,0,,{' '.join(parts)}"
        )
    return events


def _build_karaoke_from_words(words: list[str], duration_sec: float) -> str:
    """Wrap clean words in ASS \\kf sweep tags weighted by spoken length."""
    if not words:
        return ""
    total_cs = max(8, int(round(duration_sec * 100)))
    weights = [_word_spoken_weight(w) for w in words]
    total_w = sum(weights) or 1.0
    parts: list[str] = []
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
    top_texts: list[str] | None = None,
    bottom_texts: list[str] | None = None,
) -> Path:
    """
    Write an ASS subtitle file for burning pro-channel animated captions onto video.

    Supports both:
    - Single-language captions (`bottom_texts is None`), using exact PCM word timings when
      `top_texts is None`, or exact clause speech envelopes when `top_texts` is translated.
    - Lockstep bilingual dual-track captions (`top_texts` + `bottom_texts`, e.g. English on top
      with accent highlight + Polish right below in comfortable readable white), synchronized
      down to the exact same [start, end] sub-segment windows with zero vertical overlap.

    Styles:
    - 'tooncraft_pop': Clean broadcast/YouTube style (Be Vietnam Pro, crisp thin outline,
      soft shadow, NO black box by default, word-synced highlight, punctuation-free).
    - 'karaoke': Smooth word-by-word karaoke sweep (\\kf).
    - 'box': Corporate-grade crisp text on a subtle semi-transparent dark bar.
    - 'ticker': Smooth horizontal scrolling text bar (right-to-left news ticker) at bottom.
    """
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    raw_cues = list(cues)

    # Keep cue indices aligned with optional translated text lists
    indexed: list[tuple[int, _CueLike]] = [
        (idx, c) for idx, c in enumerate(raw_cues) if (c.content or "").strip()
    ]
    cue_list = [c for _, c in indexed]

    font_name = resolve_caption_font()
    hc = _hex_to_ass_bgr(highlight_color)
    pc = "&H00F8FAFC"  # Crisp warm broadcast white (no harsh clipping)

    # Comfortable readable white palette for bottom (Polish) companion running line
    bot_idle = "&H00C6D0DC"    # Soft readable off-white (upcoming words)
    bot_spoken = "&H00E8EEF5"  # Warm clean white (already spoken words)
    bot_active = "&H00FFFFFF"  # Crisp bright white (active running word)

    is_dual = bottom_texts is not None and any((t or "").strip() for t in bottom_texts)

    if is_dual:
        # Dual-track layout: larger comfortable broadcast sizing with generous gap — zero vertical overlap
        top_size = max(25, int(round(height * 0.040)))      # ~43px at 1080p
        bot_size = max(20, int(round(height * 0.031)))      # ~33px at 1080p
        margin_h = max(56, int(round(width * 0.065)))       # ~125px at 1920w
        top_margin_v = max(68, int(round(height * 0.098)))  # ~106px from bottom
        bot_margin_v = max(24, int(round(height * 0.034)))  # ~37px from bottom (~28px clean gap!)

        if style == "box" or (show_bg and style in ("tooncraft_pop", "karaoke")):
            top_border = "3,7,0"
            bot_border = "3,6,0"
            top_out_c = "&H55090D16"
            top_back_c = "&H55090D16"
            bot_out_c = "&H50090D16"
            bot_back_c = "&H50090D16"
        else:
            top_border = "1,2.5,1.6"
            bot_border = "1,2.2,1.4"
            top_out_c = "&H280F172A"
            top_back_c = "&H78000000"
            bot_out_c = "&H280F172A"
            bot_back_c = "&H78000000"

        if style == "karaoke":
            top_style = (
                f"Style: TopLine,{font_name},{top_size},"
                f"{hc},{pc},{top_out_c},{top_back_c},"
                f"-1,0,0,0,100,100,0.3,0,{top_border},2,{margin_h},{margin_h},{top_margin_v},1"
            )
            bot_style = (
                f"Style: BotLine,{font_name},{bot_size},"
                f"{bot_active},{bot_idle},{bot_out_c},{bot_back_c},"
                f"-1,0,0,0,100,100,0.3,0,{bot_border},2,{margin_h},{margin_h},{bot_margin_v},1"
            )
        elif style == "ticker":
            top_style = (
                f"Style: TopLine,{font_name},{max(24, int(round(height * 0.037)))},"
                f"{hc},{pc},&H280F172A,&H78000000,"
                f"-1,0,0,0,100,100,0.3,0,1,2.3,1.4,1,0,0,{top_margin_v},1"
            )
            bot_style = (
                f"Style: BotLine,{font_name},{max(19, int(round(height * 0.029)))},"
                f"{bot_spoken},{bot_idle},&H280F172A,&H78000000,"
                f"-1,0,0,0,100,100,0.3,0,1,2.0,1.2,1,0,0,{bot_margin_v},1"
            )
        else:
            top_style = (
                f"Style: TopLine,{font_name},{top_size},"
                f"{pc},{hc},{top_out_c},{top_back_c},"
                f"-1,0,0,0,100,100,0.3,0,{top_border},2,{margin_h},{margin_h},{top_margin_v},1"
            )
            bot_style = (
                f"Style: BotLine,{font_name},{bot_size},"
                f"{bot_idle},{bot_active},{bot_out_c},{bot_back_c},"
                f"-1,0,0,0,100,100,0.3,0,{bot_border},2,{margin_h},{margin_h},{bot_margin_v},1"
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
            top_style,
            bot_style,
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]

        if cue_list:
            # Resolve top & bottom cleaned text per cue
            resolved_pairs: list[tuple[_CueLike, list[str], list[str]]] = []
            for orig_idx, cue in indexed:
                raw_top = (
                    top_texts[orig_idx]
                    if (top_texts is not None and orig_idx < len(top_texts))
                    else cue.content
                )
                raw_bot = (
                    bottom_texts[orig_idx]
                    if (bottom_texts is not None and orig_idx < len(bottom_texts))
                    else ""
                )
                tw = [w for w in (_clean_caption_word(tok) for tok in (raw_top or "").split()) if w]
                bw = [w for w in (_clean_caption_word(tok) for tok in (raw_bot or "").split()) if w]
                if tw or bw:
                    resolved_pairs.append((cue, tw, bw))

            if style == "ticker" and resolved_pairs:
                top_full = "   •   ".join(" ".join(tw) for _, tw, _ in resolved_pairs if tw)
                bot_full = "   •   ".join(" ".join(bw) for _, _, bw in resolved_pairs if bw)
                start_td = resolved_pairs[0][0].start
                end_td = resolved_pairs[-1][0].end
                y_top = int(height - max(88, height * 0.100))
                y_bot = int(height - max(32, height * 0.038))
                if top_full:
                    est_top = int(len(top_full) * max(24, height * 0.037) * 0.56)
                    lines.append(
                        f"Dialogue: 0,{_format_ass_timestamp(start_td)},{_format_ass_timestamp(end_td)},"
                        f"TopLine,,0,0,0,,{{\\q2\\move({width + 40},{y_top},{-est_top - 80},{y_top})}}"
                        f"{_escape_ass(top_full)}"
                    )
                if bot_full:
                    est_bot = int(len(bot_full) * max(19, height * 0.029) * 0.54)
                    lines.append(
                        f"Dialogue: 1,{_format_ass_timestamp(start_td)},{_format_ass_timestamp(end_td)},"
                        f"BotLine,,0,0,0,,{{\\q2\\move({width + 40},{y_bot},{-est_bot - 80},{y_bot})}}"
                        f"{_escape_ass(bot_full)}"
                    )
            else:
                # Strict 1-line budget for larger 43px/33px fonts so TopLine & BotLine NEVER wrap into each other
                max_top_w = 7 if width >= height else 4
                max_bot_w = 8 if width >= height else 4
                max_top_ch = 46 if width >= height else 23
                max_bot_ch = 54 if width >= height else 27

                # Build synchronized segments across all cues
                sync_segs: list[tuple[float, float, list[str], list[str]]] = []
                for p_idx, (cue, tw, bw) in enumerate(resolved_pairs):
                    c_start, c_end = _cue_speech_window(cue)
                    next_start = (
                        _cue_speech_window(resolved_pairs[p_idx + 1][0])[0]
                        if p_idx + 1 < len(resolved_pairs)
                        else None
                    )
                    # Gentle breath hold without ever overlapping the next clause
                    if next_start is not None:
                        c_end = min(c_end + 0.06, next_start)
                    else:
                        c_end = c_end + 0.06
                    if c_end <= c_start + 0.04:
                        c_end = c_start + 0.04
                        if next_start is not None:
                            c_end = min(c_end, next_start)
                    if c_end <= c_start:
                        continue

                    top_str = " ".join(tw)
                    bot_str = " ".join(bw)
                    k_top = max(
                        1,
                        (len(tw) + max_top_w - 1) // max_top_w if tw else 1,
                        (len(top_str) + max_top_ch - 1) // max_top_ch if top_str else 1,
                    )
                    k_bot = max(
                        1,
                        (len(bw) + max_bot_w - 1) // max_bot_w if bw else 1,
                        (len(bot_str) + max_bot_ch - 1) // max_bot_ch if bot_str else 1,
                    )
                    k = max(1, k_top, k_bot)
                    # Avoid degenerate over-splitting when both lines are very short
                    max_possible = max(len(tw), len(bw), 1)
                    k = min(k, max_possible)

                    top_chunks = _split_words_into_k(tw, k)
                    bot_chunks = _split_words_into_k(bw, k)

                    seg_weights: list[float] = []
                    for tc, bc in zip(top_chunks, bot_chunks):
                        wt = sum(_word_spoken_weight(w) for w in tc) if tc else 0.0
                        wb = sum(_word_spoken_weight(w) for w in bc) if bc else 0.0
                        seg_weights.append(max(1.0, (wt + wb) * 0.5))

                    windows = _partition_window_weights(c_start, c_end, seg_weights)
                    for (ws, we), tc, bc in zip(windows, top_chunks, bot_chunks):
                        sync_segs.append((ws, we, tc, bc))

                for seg_s, seg_e, tc, bc in sync_segs:
                    dur = max(0.06, seg_e - seg_s)
                    if style == "tooncraft_pop":
                        if tc:
                            lines.extend(
                                _emit_pop_word_events(
                                    tc,
                                    seg_s,
                                    seg_e,
                                    layer=0,
                                    style_name="TopLine",
                                    active_color=hc,
                                    idle_color=pc,
                                    spoken_color=None,
                                    pop_scale=104,
                                )
                            )
                        if bc:
                            lines.extend(
                                _emit_pop_word_events(
                                    bc,
                                    seg_s,
                                    seg_e,
                                    layer=1,
                                    style_name="BotLine",
                                    active_color=bot_active,
                                    idle_color=bot_idle,
                                    spoken_color=bot_spoken,
                                    pop_scale=103,
                                )
                            )
                    elif style == "karaoke":
                        s_str = _format_ass_timestamp(timedelta(seconds=seg_s))
                        e_str = _format_ass_timestamp(timedelta(seconds=seg_e))
                        if tc:
                            lines.append(
                                f"Dialogue: 0,{s_str},{e_str},TopLine,,0,0,0,,{_build_karaoke_from_words(tc, dur)}"
                            )
                        if bc:
                            lines.append(
                                f"Dialogue: 1,{s_str},{e_str},BotLine,,0,0,0,,{_build_karaoke_from_words(bc, dur)}"
                            )
                    else:
                        s_str = _format_ass_timestamp(timedelta(seconds=seg_s))
                        e_str = _format_ass_timestamp(timedelta(seconds=seg_e))
                        if tc:
                            lines.append(
                                f"Dialogue: 0,{s_str},{e_str},TopLine,,0,0,0,,{_escape_ass(' '.join(tc))}"
                            )
                        if bc:
                            lines.append(
                                f"Dialogue: 1,{s_str},{e_str},BotLine,,0,0,0,,{_escape_ass(' '.join(bc))}"
                            )

        out.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
        return out

    # ---------------- Single-language caption mode ----------------
    # Larger comfortable broadcast proportion: ~45px at 1080p, ~30px at 720p
    font_size = max(26, int(round(height * 0.042)))
    margin_v = max(28, int(round(height * 0.048)))
    margin_h = max(56, int(round(width * 0.068)))

    if style == "tooncraft_pop":
        if show_bg:
            style_line = (
                f"Style: Default,{font_name},{font_size},"
                f"{pc},{hc},&H55090D16,&H55090D16,"
                f"-1,0,0,0,100,100,0.4,0,3,7,0,2,{margin_h},{margin_h},{margin_v},1"
            )
        else:
            # BorderStyle=1: NO black box — sleek thin dark edge + subtle cinema drop-shadow
            style_line = (
                f"Style: Default,{font_name},{font_size},"
                f"{pc},{hc},&H280F172A,&H78000000,"
                f"-1,0,0,0,100,100,0.4,0,1,2.5,1.6,2,{margin_h},{margin_h},{margin_v},1"
            )
    elif style == "box":
        style_line = (
            f"Style: Default,{font_name},{font_size},"
            f"{pc},{pc},&H55090D16,&H55090D16,"
            f"-1,0,0,0,100,100,0.4,0,3,8,0,2,{margin_h},{margin_h},{margin_v},1"
        )
    elif style == "ticker":
        ticker_size = max(24, int(round(height * 0.037)))
        style_line = (
            f"Style: Default,{font_name},{ticker_size},"
            f"{pc},{pc},&H280F172A,&H78000000,"
            f"-1,0,0,0,100,100,0.4,0,1,2.3,1.4,1,0,0,{max(18, int(height * 0.032))},1"
        )
    else:
        # 'karaoke': sweeps SecondaryColour (White) -> PrimaryColour (highlight_color)
        if show_bg:
            style_line = (
                f"Style: Default,{font_name},{font_size},"
                f"{hc},{pc},&H55090D16,&H55090D16,"
                f"-1,0,0,0,100,100,0.4,0,3,7,0,2,{margin_h},{margin_h},{margin_v},1"
            )
        else:
            style_line = (
                f"Style: Default,{font_name},{font_size},"
                f"{hc},{pc},&H280F172A,&H78000000,"
                f"-1,0,0,0,100,100,0.4,0,1,2.5,1.6,2,{margin_h},{margin_h},{margin_v},1"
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

    # When single-language translated text (`top_texts`) is provided, align translated words to each cue's spoken envelope
    use_translated_single = top_texts is not None

    if style == "tooncraft_pop" and cue_list:
        if use_translated_single:
            max_w = 7 if width >= height else 4
            max_ch = 48 if width >= height else 23
            for p_idx, (orig_idx, cue) in enumerate(indexed):
                txt = top_texts[orig_idx] if orig_idx < len(top_texts) else cue.content
                tw = [w for w in (_clean_caption_word(tok) for tok in (txt or "").split()) if w]
                if not tw:
                    continue
                c_start, c_end = _cue_speech_window(cue)
                next_start = (
                    _cue_speech_window(indexed[p_idx + 1][1])[0]
                    if p_idx + 1 < len(indexed)
                    else None
                )
                if next_start is not None:
                    c_end = min(c_end + 0.06, next_start)
                else:
                    c_end = c_end + 0.06
                if c_end <= c_start:
                    continue
                joined = " ".join(tw)
                k = max(
                    1,
                    (len(tw) + max_w - 1) // max_w,
                    (len(joined) + max_ch - 1) // max_ch,
                )
                k = min(k, len(tw))
                chunks = _split_words_into_k(tw, k)
                seg_w = [max(1.0, sum(_word_spoken_weight(w) for w in ch)) for ch in chunks]
                for (ws, we), ch in zip(_partition_window_weights(c_start, c_end, seg_w), chunks):
                    lines.extend(
                        _emit_pop_word_events(
                            ch,
                            ws,
                            we,
                            layer=0,
                            style_name="Default",
                            active_color=hc,
                            idle_color=pc,
                            pop_scale=104,
                        )
                    )
        else:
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
        if use_translated_single:
            cleaned_chunks = [
                _clean_caption_line(top_texts[orig_idx] if orig_idx < len(top_texts) else cue.content)
                for orig_idx, cue in indexed
            ]
        else:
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
        for orig_idx, cue in indexed:
            start_str = _format_ass_timestamp(cue.start)
            end_str = _format_ass_timestamp(cue.end)
            dur = max(0.2, (cue.end - cue.start).total_seconds())
            disp_text = (
                top_texts[orig_idx]
                if (use_translated_single and orig_idx < len(top_texts))
                else cue.content.strip()
            )
            if style == "karaoke":
                body = _build_karaoke_text(
                    disp_text,
                    dur,
                    exact_words=None if use_translated_single else getattr(cue, "words", None),
                )
            else:
                body = _escape_ass(_clean_caption_line(disp_text))
            if body:
                lines.append(f"Dialogue: 0,{start_str},{end_str},Default,,0,0,0,,{body}")

    out.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    return out

