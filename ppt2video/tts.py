"""Text-to-speech via VieNeu-TTS (Vietnamese v3 Turbo) and edge-tts with speed & target WPM control."""

from __future__ import annotations

import asyncio
import math
import re
import subprocess
import tempfile
import wave
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

from .pronunciation import (
    normalize_vietnamese_datetime_for_tts,
    phoneticize_english_for_vieneu,
)
from .script_io import clean_narration_for_tts
from .voices import DEFAULT_VOICE, EngineType, resolve_voice


@dataclass
class TimedCue:
    start: timedelta
    end: timedelta
    content: str
    # Optional exact word-level timestamps: list of (word, start_sec, end_sec)
    words: list[tuple[str, float, float]] | None = field(default=None)


_VIENEU_CACHE: dict[tuple[str, str], Any] = {}


def _get_vieneu(mode: str = "v3turbo", precision: str = "fp32") -> Any:
    """Lazy-load and cache the VieNeu-TTS instance so the model loads only once."""
    key = (mode, precision)
    if key in _VIENEU_CACHE:
        return _VIENEU_CACHE[key]

    import io
    import os
    import sys

    class _SafeNull(io.TextIOBase):
        encoding = "utf-8"

        def write(self, s: str) -> int:
            return len(s) if s else 0

        def flush(self) -> None:
            pass

        def isatty(self) -> bool:
            return False

    if sys.stdout is None:
        sys.stdout = _SafeNull()
    if sys.stderr is None:
        sys.stderr = _SafeNull()
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("TQDM_DISABLE", "1")

    try:
        from vieneu import Vieneu  # type: ignore[import-untyped]
    except ImportError as exc:
        raise RuntimeError(
            "Chưa cài thư viện VieNeu-TTS. Hãy chạy:\n"
            "  pip install vieneu\n"
            "Hoặc dùng giọng Edge-TTS online với --voice 26 (Nam Minh) / --voice 27 (Hoài My)."
        ) from exc

    kwargs: dict[str, Any] = {"mode": mode}
    if mode == "v3turbo" and precision in ("fp32", "int8"):
        kwargs["precision"] = precision
    instance = Vieneu(**kwargs)
    _VIENEU_CACHE[key] = instance
    return instance


def speed_to_edge_rate(speed: float = 1.0, rate: str | None = None) -> str:
    """Convert a multiplier (e.g. 1.50x) or legacy '+10%' rate string into Edge-TTS rate."""
    if rate and rate.strip() not in ("", "+0%", "0%"):
        return rate.strip()
    clamped = max(0.5, min(2.0, float(speed)))
    pct = int(round((clamped - 1.0) * 100))
    return f"{pct:+d}%"


def resolve_tempo(speed: float = 1.0, rate: str | None = None) -> float:
    """Resolve multiplier tempo from speed (0.50..2.00) or legacy '+10%' string."""
    if rate and rate.strip() not in ("", "+0%", "0%"):
        s = rate.strip()
        if s.endswith("%"):
            try:
                return max(0.5, min(2.0, 1.0 + float(s[:-1]) / 100.0))
            except ValueError:
                pass
    return max(0.5, min(2.0, float(speed)))


def _build_atempo_chain(tempo: float) -> str:
    """Build chained ffmpeg atempo filters safely supporting any factor."""
    t = max(0.5, min(2.5, float(tempo)))
    filters: list[str] = []
    while t > 2.0:
        filters.append("atempo=2.0")
        t /= 2.0
    while t < 0.5:
        filters.append("atempo=0.5")
        t /= 0.5
    filters.append(f"atempo={t:.4f}")
    return ",".join(filters)


def _apply_atempo_audio(audio_path: Path, tempo: float) -> None:
    """Adjust WAV/MP3 playback speed in-place using ffmpeg atempo."""
    if abs(tempo - 1.0) < 0.015:
        return
    from .video import _find_binary

    ffmpeg = _find_binary("ffmpeg")
    if not ffmpeg:
        return
    tmp_path = audio_path.with_name(f"{audio_path.stem}.tempo{audio_path.suffix}")
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(audio_path),
        "-filter:a",
        _build_atempo_chain(tempo),
        str(tmp_path),
    ]
    import sys

    no_win = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    subprocess.run(cmd, check=True, capture_output=True, **no_win)
    tmp_path.replace(audio_path)


def _apply_target_wpm(audio_path: Path, text: str, target_wpm: int) -> None:
    """Adjust audio speed so actual speaking pace matches target words-per-minute."""
    if target_wpm <= 0:
        return
    words = len(text.split())
    if words < 3:
        return
    from .video import audio_duration

    dur = audio_duration(audio_path)
    if dur <= 0.2:
        return
    desired_dur = words / (target_wpm / 60.0)
    factor = max(0.6, min(2.0, dur / desired_dur))
    _apply_atempo_audio(audio_path, factor)


# ---------------------------------------------------------------------------
# Vietnamese spoken-syllable weighting & PCM acoustic word alignment
# ---------------------------------------------------------------------------

_VI_FAST_WORDS = {
    "và", "là", "của", "từ", "ở", "có", "đã", "với", "cho", "tại", "các",
    "để", "về", "ra", "lên", "đến", "khi", "theo", "bằng", "qua", "này",
    "đó", "mà", "như", "hay", "hoặc", "thì", "vào", "lại", "còn", "cùng",
    "nên", "rồi", "được", "trong", "trên", "dưới", "một", "hai", "ba",
}

_VI_DIACRITIC_RE = re.compile(r"[À-ỹ]")
_LONG_VI_CODA_RE = re.compile(r"(?:ương|uyên|oang|oanh|iêng|uông|ươn|iên|uôn|anh|ang|ông|ưng|ung)", re.IGNORECASE)
_PRONOUNCED_ACRONYMS = {"SMETA", "UNESCO", "ASEAN", "NASA", "NATO"}
_STRIP_P = ".,;:!?…\"'“”‘’«»()[]{}"


def _int_syllables_vi(n: int) -> float:
    if n <= 10:
        return 1.0
    if n < 20:
        return 2.0
    if n < 100:
        return 2.0 if n % 10 == 0 else 3.0
    if n < 1000:
        rem = n % 100
        if rem == 0:
            return 2.0
        return 3.4 if rem < 10 else 4.0
    if 1800 <= n <= 2099:
        return 5.2
    if n < 10000:
        return 4.5
    return 3.0


def _vietnamese_spoken_weight(raw_word: str) -> float:
    """Estimate realistic Vietnamese spoken syllable duration weight for a token."""
    w = raw_word.strip(_STRIP_P)
    if not w:
        return 0.2

    # Hyphenated compound (e.g. bu-lông, R-KEM, R-TFIX, A18-4)
    if "-" in w and len(w) > 2:
        parts = [p for p in w.split("-") if p]
        if len(parts) >= 2:
            return sum(_vietnamese_spoken_weight(p) for p in parts)

    # Percentages (95%, 98%, 70%)
    if w.endswith("%") and w[:-1].replace(",", ".").replace(".", "", 1).isdigit():
        num_part = w[:-1]
        return _vietnamese_spoken_weight(num_part) + 2.0

    # Thousands separator (10.000, 100.000)
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", w):
        head = int(w.split(".")[0])
        groups = w.count(".")
        return _int_syllables_vi(head) + 1.2 * groups

    # Decimal comma/dot (3,5 / 70,4)
    if re.fullmatch(r"\d+[,.]\d+", w):
        a, b = re.split(r"[,.]", w, maxsplit=1)
        return _int_syllables_vi(int(a)) + 1.0 + sum(1.0 for _ in b)

    # Pure integer (year / count / long tax ID like 3702919505)
    if w.isdigit():
        if len(w) >= 5:
            return len(w) * 0.92
        return _int_syllables_vi(int(w))

    # Number + unit letter (18V, 4P, 3D)
    m_unit = re.fullmatch(r"(\d+)([A-Za-z]+)", w)
    if m_unit:
        return _int_syllables_vi(int(m_unit.group(1))) + len(m_unit.group(2)) * 1.0

    # Letter + number code (A18, II)
    m_code = re.fullmatch(r"([A-Za-z]+)(\d+)", w)
    if m_code:
        return len(m_code.group(1)) * 1.0 + _int_syllables_vi(int(m_code.group(2)))

    # Roman numerals (II, III, IV)
    if w in ("II", "III", "IV", "VI"):
        return 1.2

    # ALL-CAPS acronyms (ISO, ITB, IMM, WBS, ETI, SAP, QA, QC, COC, COA, HR, DIN)
    if w.isupper() and w.isascii() and w.isalpha() and len(w) >= 2:
        if w in _PRONOUNCED_ACRONYMS:
            return 2.8
        if len(w) <= 4:
            return len(w) * 1.05
        return max(2.2, len(re.findall(r"[AEIOUY]+", w)) * 1.05)

    # Vietnamese native syllable (contains diacritics or short Vietnamese spelling)
    low = w.lower()
    if low in _VI_FAST_WORDS:
        return 0.85

    if _VI_DIACRITIC_RE.search(w):
        return 1.12 if _LONG_VI_CODA_RE.search(low) else 1.0

    # Pure ASCII word: distinguish 1-syllable Vietnamese (nha, may, cong, ty, nam, son)
    # from multi-syllable English/brand words (Rawlplug, container, Company, Siniakiewicz)
    vowel_groups = re.findall(r"[aeiouy]+", low)
    if len(vowel_groups) >= 2:
        # Ignore silent trailing 'e' in English (e.g. 'core', 'line')
        syl = len(vowel_groups)
        if low.endswith("e") and not low.endswith("le") and syl > 1:
            syl -= 1
        # Vietnamese single-syllable ASCII words with diphthongs (khai, doanh, thanh, quang, ngoai, hoan, toan, luon, chuyen)
        if re.fullmatch(
            r"(?:ngh|ng|nh|ch|tr|th|ph|kh|gh|qu|[bcdfghklmnpqrstvx])?"
            r"(?:uyê|iêu|yêu|ươu|uôi|ươi|oai|oay|oeo|uay|uây|uya|ai|ao|au|âu|ay|ây|eo|êu|ia|iê|iu|oa|oă|oe|oi|ôi|ơi|ua|uâ|uê|ui|uô|ươ|uy|ưa|ưi|ưu|[aeiouy])"
            r"(?:ng|nh|ch|[cmnpt])?",
            low,
        ):
            return 1.05
        return max(1.1, syl * 1.05)

    return 1.0


def _split_clauses_for_sync(text: str) -> list[tuple[str, float]]:
    """
    Split slide narration into natural Vietnamese clauses (typically 4–12 words each)
    paired with the natural pause duration (seconds) after each clause.
    Synthesizing per-clause anchors timing every ~2–3.5s with ZERO cumulative drift.
    """
    paragraphs = [p.strip() for p in re.split(r"\n+", text) if p.strip()]
    clauses: list[tuple[str, float]] = []

    for p_idx, para in enumerate(paragraphs):
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", para) if s.strip()]
        for s_idx, sent in enumerate(sentences):
            is_last_sent = s_idx == len(sentences) - 1
            end_pause = 0.60 if (is_last_sent and p_idx < len(paragraphs) - 1) else 0.42
            words = sent.split()
            if len(words) <= 10 or "," not in sent:
                clauses.append((sent, end_pause))
                continue

            # Split long sentence at commas, merging tiny <3-word fragments to keep natural prosody
            raw_parts = [c.strip() for c in re.split(r"(?<=,)\s+", sent) if c.strip()]
            merged: list[str] = []
            for part in raw_parts:
                if merged and (len(part.split()) < 3 or len(merged[-1].split()) < 3):
                    merged[-1] = f"{merged[-1]} {part}"
                else:
                    merged.append(part)
            for c_idx, piece in enumerate(merged):
                pause = end_pause if c_idx == len(merged) - 1 else 0.20
                clauses.append((piece, pause))

    return clauses or [(text.strip(), 0.0)]


def _read_wav_pcm(path: Path) -> tuple[int, int, int, bytes, list[float]]:
    """Read WAV returning (nch, sampwidth, samplerate, raw_bytes, 10ms_rms_envelope)."""
    try:
        with wave.open(str(path), "rb") as wf:
            nch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            nframes = wf.getnframes()
            raw = wf.readframes(nframes)
    except wave.Error:
        # Handle IEEE float32 or 24-bit WAV via soundfile (installed with vieneu)
        import numpy as np  # type: ignore[import-untyped]
        import soundfile as sf  # type: ignore[import-untyped]

        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
        nch = int(data.shape[1])
        sw = 2
        clipped = np.clip(data, -1.0, 1.0)
        pcm16 = (clipped * 32767.0).astype("<i2")
        raw = pcm16.tobytes()
        nframes = int(data.shape[0])

    frame_samples = max(1, int(round(sr * 0.01)))  # 10 ms resolution
    try:
        import numpy as np  # type: ignore[import-untyped]

        if sw == 2:
            arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        elif sw == 4:
            arr = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
        elif sw == 1:
            arr = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
        else:
            raise ValueError(f"Unsupported sample width {sw}")
        if nch > 1:
            arr = arr.reshape(-1, nch).mean(axis=1)
        pad = (-len(arr)) % frame_samples
        if pad:
            arr = np.pad(arr, (0, pad))
        blocks = arr.reshape(-1, frame_samples)
        env = np.sqrt((blocks * blocks).mean(axis=1)).tolist()
    except Exception:
        import array

        if sw == 2:
            arr_py = array.array("h")
            arr_py.frombytes(raw)
            scale = 32768.0
        else:
            return nch, sw, sr, raw, [0.1] * max(1, int(round(nframes / frame_samples)))
        mono = arr_py[::nch] if nch > 1 else arr_py
        env = []
        for i in range(0, len(mono), frame_samples):
            chunk = mono[i : i + frame_samples]
            if not chunk:
                break
            rms = math.sqrt(sum((x / scale) ** 2 for x in chunk) / len(chunk))
            env.append(rms)

    return nch, sw, sr, raw, env


def _trim_and_align_clause(
    wav_path: Path,
    clause_text: str,
    offset_sec: float,
) -> tuple[int, int, int, bytes, float, list[tuple[str, float, float]]]:
    """
    Trim dead leading/trailing silence from a clause WAV and align every word
    directly onto the real 10ms PCM speech-activity curve.
    """
    nch, sw, sr, raw, env = _read_wav_pcm(wav_path)
    step = 0.01
    n_env = len(env)
    bytes_per_frame = nch * sw
    total_samples = len(raw) // max(1, bytes_per_frame)

    if n_env == 0 or total_samples == 0:
        return nch, sw, sr, raw, 0.0, []

    sorted_env = sorted(env)
    peak = sorted_env[min(n_env - 1, int(n_env * 0.98))] or max(env) or 1e-6
    thr = max(0.008, 0.075 * peak)

    active_idx = [i for i, v in enumerate(env) if v > thr]
    if active_idx:
        first_speech = active_idx[0]
        last_speech = active_idx[-1] + 1
    else:
        first_speech = 0
        last_speech = n_env

    # Keep crisp 30ms lead-in and 40ms tail so plosives/vowels are never clipped
    trim_f0 = max(0, first_speech - 3)
    trim_f1 = min(n_env, last_speech + 4)
    sample_0 = min(total_samples, int(round(trim_f0 * step * sr)))
    sample_1 = min(total_samples, int(round(trim_f1 * step * sr)))
    if sample_1 <= sample_0:
        sample_0, sample_1 = 0, total_samples
        trim_f0, trim_f1 = 0, n_env

    trimmed_pcm = raw[sample_0 * bytes_per_frame : sample_1 * bytes_per_frame]
    trimmed_dur = (sample_1 - sample_0) / float(sr)

    # Exact speech span inside trimmed clip
    speech_f0 = max(trim_f0, first_speech)
    speech_f1 = max(speech_f0 + 1, min(trim_f1, last_speech))
    sub_env = env[speech_f0:speech_f1]

    # Build cumulative speech-activity curve (skips internal breath dips automatically)
    voiced_thr = max(0.012, 0.14 * peak)
    cdf: list[float] = [0.0]
    acc = 0.0
    for v in sub_env:
        if v > voiced_thr:
            act = 1.0
        elif v > thr:
            act = 0.45
        else:
            act = 0.06
        acc += act
        cdf.append(acc)
    total_act = acc if acc > 1e-6 else float(len(sub_env) or 1)
    speech_start_rel = (speech_f0 - trim_f0) * step

    def _time_for_frac(frac: float) -> float:
        target = max(0.0, min(1.0, frac)) * total_act
        # Binary search in monotonic cdf
        lo, hi = 0, len(cdf) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if cdf[mid] < target:
                lo = mid + 1
            else:
                hi = mid
        if lo == 0:
            return speech_start_rel
        prev_v = cdf[lo - 1]
        cur_v = cdf[lo]
        frac_in = (target - prev_v) / max(1e-9, cur_v - prev_v)
        return speech_start_rel + (lo - 1 + frac_in) * step

    raw_words = clause_text.split()
    word_weights: list[float] = []
    pause_after_word: list[float] = []
    for idx, tok in enumerate(raw_words):
        wt = _vietnamese_spoken_weight(tok)
        word_weights.append(wt)
        # Small pause budget for internal commas inside a long clause
        p_wt = 0.35 if (idx < len(raw_words) - 1 and tok.endswith(",")) else 0.0
        pause_after_word.append(p_wt)

    total_wt = sum(word_weights) + sum(pause_after_word)
    if total_wt <= 0:
        total_wt = 1.0

    aligned_words: list[tuple[str, float, float]] = []
    wt_cur = 0.0
    for tok, wt, p_wt in zip(raw_words, word_weights, pause_after_word):
        ws = offset_sec + _time_for_frac(wt_cur / total_wt)
        we = offset_sec + _time_for_frac((wt_cur + wt) / total_wt)
        if we <= ws + 0.03:
            we = ws + 0.03
        aligned_words.append((tok, ws, we))
        wt_cur += wt + p_wt

    return nch, sw, sr, trimmed_pcm, trimmed_dur, aligned_words


def _scale_cues(cues: list[TimedCue], ratio: float) -> list[TimedCue]:
    """Scale all cue and per-word timestamps uniformly after ffmpeg atempo."""
    if abs(ratio - 1.0) < 0.002:
        return cues
    scaled: list[TimedCue] = []
    for c in cues:
        new_words = (
            [(w, ws * ratio, we * ratio) for (w, ws, we) in c.words]
            if c.words
            else None
        )
        scaled.append(
            TimedCue(
                start=timedelta(seconds=c.start.total_seconds() * ratio),
                end=timedelta(seconds=c.end.total_seconds() * ratio),
                content=c.content,
                words=new_words,
            )
        )
    return scaled


def _split_sentences_for_srt(text: str, max_chars: int = 72) -> list[str]:
    """Split Vietnamese narration text into readable subtitle lines."""
    raw_parts = [p.strip() for p in re.split(r"(?<=[.!?…])\s+|\n+", text) if p.strip()]
    chunks: list[str] = []
    for part in raw_parts:
        if len(part) <= max_chars:
            chunks.append(part)
            continue
        subparts = [s.strip() for s in re.split(r"(?<=[,;:])\s+", part) if s.strip()]
        buf = ""
        for sub in subparts:
            if not buf:
                buf = sub
            elif len(buf) + 1 + len(sub) <= max_chars:
                buf = f"{buf} {sub}"
            else:
                chunks.append(buf)
                buf = sub
        if buf:
            chunks.append(buf)
    final_chunks: list[str] = []
    for c in chunks:
        if len(c) <= max_chars:
            final_chunks.append(c)
            continue
        words = c.split()
        cur = ""
        for w in words:
            if not cur:
                cur = w
            elif len(cur) + 1 + len(w) <= max_chars:
                cur = f"{cur} {w}"
            else:
                final_chunks.append(cur)
                cur = w
        if cur:
            final_chunks.append(cur)
    return final_chunks or [text.strip()]


def build_proportional_cues(text: str, duration_sec: float) -> list[TimedCue]:
    """Create syllable-weighted cues scaled proportionally to audio duration (fallback)."""
    sentences = _split_sentences_for_srt(text)
    if not sentences or duration_sec <= 0:
        return []
    sent_weights = [
        max(0.5, sum(_vietnamese_spoken_weight(w) for w in s.split()))
        for s in sentences
    ]
    total_weight = sum(sent_weights) or 1.0
    cues: list[TimedCue] = []
    cursor = 0.0
    for idx, (sentence, weight) in enumerate(zip(sentences, sent_weights)):
        end = duration_sec if idx == len(sentences) - 1 else cursor + duration_sec * (weight / total_weight)
        words = sentence.split()
        w_wts = [_vietnamese_spoken_weight(w) for w in words]
        w_tot = sum(w_wts) or 1.0
        w_cur = cursor
        word_tuples: list[tuple[str, float, float]] = []
        for wi, (tok, wt) in enumerate(zip(words, w_wts)):
            w_end = end if wi == len(words) - 1 else w_cur + (end - cursor) * (wt / w_tot)
            word_tuples.append((tok, w_cur, max(w_end, w_cur + 0.03)))
            w_cur = w_end
        cues.append(
            TimedCue(
                start=timedelta(seconds=cursor),
                end=timedelta(seconds=end),
                content=sentence,
                words=word_tuples,
            )
        )
        cursor = end
    return cues


def audio_extension_for(voice: str, engine: str = "auto") -> str:
    _, resolved_engine = resolve_voice(voice, engine=engine)
    return ".wav" if resolved_engine == "vieneu" else ".mp3"


async def synthesize_edge(
    text: str,
    output_path: str | Path,
    *,
    voice: str,
    rate: str = "+0%",
) -> Path:
    import edge_tts

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    communicate = edge_tts.Communicate(text, voice, rate=rate)
    await communicate.save(str(out))
    return out


async def synthesize_edge_with_subs(
    text: str,
    output_path: str | Path,
    *,
    voice: str,
    rate: str = "+0%",
) -> tuple[Path, list[TimedCue]]:
    """Synthesize Edge-TTS audio with true millisecond WordBoundary timestamps."""
    import edge_tts
    from edge_tts import SubMaker

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        communicate = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    except TypeError:
        communicate = edge_tts.Communicate(text, voice, rate=rate)

    submaker = SubMaker()
    raw_words: list[tuple[str, float, float]] = []

    with out.open("wb") as audio_file:
        async for chunk in communicate.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                audio_file.write(chunk["data"])
            elif ctype == "WordBoundary":
                submaker.feed(chunk)
                w_txt = str(chunk.get("text", "")).strip()
                if w_txt:
                    ws = float(chunk.get("offset", 0)) / 10_000_000.0
                    wd = float(chunk.get("duration", 0)) / 10_000_000.0
                    raw_words.append((w_txt, ws, max(ws + 0.04, ws + wd)))
            elif ctype == "SentenceBoundary":
                submaker.feed(chunk)

    if raw_words:
        # Group exact Microsoft WordBoundary timestamps into clean ~8-word phrase cues
        cues: list[TimedCue] = []
        buf: list[tuple[str, float, float]] = []
        for idx, item in enumerate(raw_words):
            buf.append(item)
            nxt_gap = (raw_words[idx + 1][1] - item[2]) if idx + 1 < len(raw_words) else 1.0
            if (
                len(buf) >= 8
                or nxt_gap >= 0.22
                or item[0][-1:] in ".!?"
                or idx == len(raw_words) - 1
            ):
                cues.append(
                    TimedCue(
                        start=timedelta(seconds=buf[0][1]),
                        end=timedelta(seconds=buf[-1][2]),
                        content=" ".join(w for w, _, _ in buf),
                        words=list(buf),
                    )
                )
                buf = []
        return out, cues

    cues = [
        TimedCue(start=c.start, end=c.end, content=c.content)
        for c in submaker.cues
    ]
    return out, cues


def _prepare_spoken_vieneu(text: str, english_phonetics: bool) -> str:
    spoken = normalize_vietnamese_datetime_for_tts(text)
    if english_phonetics:
        spoken = phoneticize_english_for_vieneu(spoken)
    return spoken


def synthesize_vieneu(
    text: str,
    output_path: str | Path,
    *,
    voice: str = DEFAULT_VOICE,
    speed: float = 1.0,
    rate: str | None = None,
    target_wpm: int = 0,
    vieneu_mode: str = "v3turbo",
    vieneu_precision: str = "fp32",
    english_phonetics: bool = True,
) -> Path:
    """Synthesize Vietnamese speech locally with VieNeu-TTS."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tts = _get_vieneu(mode=vieneu_mode, precision=vieneu_precision)
    spoken = _prepare_spoken_vieneu(text, english_phonetics)
    audio = tts.infer(spoken, voice=voice)
    tts.save(audio, str(out))
    if target_wpm > 0:
        _apply_target_wpm(out, text, target_wpm)
    else:
        tempo = resolve_tempo(speed=speed, rate=rate)
        _apply_atempo_audio(out, tempo)
    return out


def synthesize_vieneu_with_subs(
    text: str,
    output_path: str | Path,
    *,
    voice: str = DEFAULT_VOICE,
    speed: float = 1.0,
    rate: str | None = None,
    target_wpm: int = 0,
    vieneu_mode: str = "v3turbo",
    vieneu_precision: str = "fp32",
    english_phonetics: bool = True,
) -> tuple[Path, list[TimedCue]]:
    """
    Synthesize Vietnamese speech clause-by-clause with VieNeu-TTS and align
    every single word to the exact PCM speech-activity envelope (zero drift).
    """
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tts = _get_vieneu(mode=vieneu_mode, precision=vieneu_precision)
    clauses = _split_clauses_for_sync(text)

    pcm_chunks: list[bytes] = []
    cues: list[TimedCue] = []
    fmt: tuple[int, int, int] | None = None
    cursor_sec = 0.0

    try:
        with tempfile.TemporaryDirectory(prefix="vieneu_sync_") as td:
            td_path = Path(td)
            for idx, (clause_txt, pause_after) in enumerate(clauses):
                if not clause_txt.strip():
                    continue
                tmp_wav = td_path / f"c_{idx:03d}.wav"
                spoken_clause = _prepare_spoken_vieneu(clause_txt, english_phonetics)
                audio = tts.infer(spoken_clause, voice=voice)
                tts.save(audio, str(tmp_wav))
                nch, sw, sr, trimmed_pcm, trimmed_dur, aligned_words = _trim_and_align_clause(
                    tmp_wav, clause_txt, cursor_sec
                )
                if fmt is None:
                    fmt = (nch, sw, sr)
                elif (nch, sw, sr) != fmt:
                    # Sample format changed unexpectedly -> fall back safely
                    raise RuntimeError("WAV format mismatch across clauses")

                pcm_chunks.append(trimmed_pcm)
                if aligned_words:
                    cues.append(
                        TimedCue(
                            start=timedelta(seconds=aligned_words[0][1]),
                            end=timedelta(seconds=aligned_words[-1][2]),
                            content=clause_txt,
                            words=aligned_words,
                        )
                    )
                cursor_sec += trimmed_dur

                # Add natural pause between clauses (except after very last clause)
                if idx < len(clauses) - 1 and pause_after > 0.01:
                    pause_samples = int(round(pause_after * sr))
                    pcm_chunks.append(b"\x00" * (pause_samples * nch * sw))
                    cursor_sec += pause_samples / float(sr)

        if fmt is None or not pcm_chunks:
            raise RuntimeError("Empty clause synthesis")

        nch, sw, sr = fmt
        with wave.open(str(out), "wb") as wf:
            wf.setnchannels(nch)
            wf.setsampwidth(sw)
            wf.setframerate(sr)
            wf.writeframes(b"".join(pcm_chunks))

        raw_total_dur = max(cursor_sec, 0.05)
        if target_wpm > 0:
            _apply_target_wpm(out, text, target_wpm)
            from .video import audio_duration

            final_dur = audio_duration(out)
            cues = _scale_cues(cues, final_dur / raw_total_dur)
        else:
            tempo = resolve_tempo(speed=speed, rate=rate)
            if abs(tempo - 1.0) >= 0.015:
                _apply_atempo_audio(out, tempo)
                from .video import audio_duration

                final_dur = audio_duration(out)
                cues = _scale_cues(cues, final_dur / raw_total_dur)

        return out, cues
    except Exception:
        # Seamless fallback to single-pass synthesis + syllable-weighted cues
        out = synthesize_vieneu(
            text,
            output_path,
            voice=voice,
            speed=speed,
            rate=rate,
            target_wpm=target_wpm,
            vieneu_mode=vieneu_mode,
            vieneu_precision=vieneu_precision,
            english_phonetics=english_phonetics,
        )
        from .video import audio_duration

        return out, build_proportional_cues(text, audio_duration(out))


def text_to_speech(
    text: str,
    output_path: str | Path,
    *,
    voice: str = DEFAULT_VOICE,
    speed: float = 1.0,
    rate: str | None = None,
    target_wpm: int = 0,
    engine: str = "auto",
    vieneu_mode: str = "v3turbo",
    vieneu_precision: str = "fp32",
    english_phonetics: bool = True,
) -> Path:
    cleaned = clean_narration_for_tts(text)
    voice_id, resolved_engine = resolve_voice(voice, engine=engine)
    if resolved_engine == "vieneu":
        return synthesize_vieneu(
            cleaned,
            output_path,
            voice=voice_id,
            speed=speed,
            rate=rate,
            target_wpm=target_wpm,
            vieneu_mode=vieneu_mode,
            vieneu_precision=vieneu_precision,
            english_phonetics=english_phonetics,
        )
    edge_rate = "+0%" if target_wpm > 0 else speed_to_edge_rate(speed=speed, rate=rate)
    spoken_edge = normalize_vietnamese_datetime_for_tts(cleaned)
    out = asyncio.run(
        synthesize_edge(spoken_edge, output_path, voice=voice_id, rate=edge_rate)
    )
    if target_wpm > 0:
        _apply_target_wpm(out, cleaned, target_wpm)
    return out


def text_to_speech_with_subs(
    text: str,
    output_path: str | Path,
    *,
    voice: str = DEFAULT_VOICE,
    speed: float = 1.0,
    rate: str | None = None,
    target_wpm: int = 0,
    engine: str = "auto",
    vieneu_mode: str = "v3turbo",
    vieneu_precision: str = "fp32",
    english_phonetics: bool = True,
) -> tuple[Path, list[TimedCue]]:
    cleaned = clean_narration_for_tts(text)
    voice_id, resolved_engine = resolve_voice(voice, engine=engine)
    if resolved_engine == "vieneu":
        return synthesize_vieneu_with_subs(
            cleaned,
            output_path,
            voice=voice_id,
            speed=speed,
            rate=rate,
            target_wpm=target_wpm,
            vieneu_mode=vieneu_mode,
            vieneu_precision=vieneu_precision,
            english_phonetics=english_phonetics,
        )

    edge_rate = "+0%" if target_wpm > 0 else speed_to_edge_rate(speed=speed, rate=rate)
    spoken_edge = normalize_vietnamese_datetime_for_tts(cleaned)
    out, cues = asyncio.run(
        synthesize_edge_with_subs(spoken_edge, output_path, voice=voice_id, rate=edge_rate)
    )
    if target_wpm > 0:
        from .video import audio_duration

        pre_dur = max(audio_duration(out), 0.05)
        _apply_target_wpm(out, cleaned, target_wpm)
        post_dur = audio_duration(out)
        if cues:
            cues = _scale_cues(cues, post_dur / pre_dur)
        else:
            cues = build_proportional_cues(cleaned, post_dur)
    elif not cues:
        from .video import audio_duration

        cues = build_proportional_cues(cleaned, audio_duration(out))
    return out, cues


async def list_voices(locale: str | None = None) -> list[str]:
    import edge_tts

    voices = await edge_tts.list_voices()
    names = [v["ShortName"] for v in voices]
    if locale:
        names = [n for n in names if locale.lower() in n.lower()]
    return sorted(names)
