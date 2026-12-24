"""Zero-dependency Vietnamese -> English / Polish clause translator with disk cache for synchronized subtitles."""

from __future__ import annotations

import json
import re
import ssl
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Sequence

_CACHE_LOCK = threading.Lock()
_MEM_CACHE: dict[str, str] = {}
_CACHE_LOADED = False
_CACHE_PATH = Path(tempfile.gettempdir()) / "ppt2video_translate_cache_v3.json"

# Canonical brand / technical terms preserved with exact casing after translation
_CANONICAL_TERMS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\brawlplug\b", re.IGNORECASE), "Rawlplug"),
    (re.compile(r"\bkoelner\b", re.IGNORECASE), "Koelner"),
    (re.compile(r"\brawlhammer\b", re.IGNORECASE), "Rawlhammer"),
    (re.compile(r"\brawlbolt\b", re.IGNORECASE), "Rawlbolt"),
    (re.compile(r"\brawlanchor\b", re.IGNORECASE), "Rawlanchor"),
    (re.compile(r"\brawlnut\b", re.IGNORECASE), "Rawlnut"),
    (re.compile(r"\btimber\s+uno\b", re.IGNORECASE), "Timber Uno"),
    (re.compile(r"\bszymon\s+siniakiewicz\b", re.IGNORECASE), "Szymon Siniakiewicz"),
    (re.compile(r"\bhr\s+asia\s+award\b", re.IGNORECASE), "HR Asia Award"),
    (re.compile(r"\bsmeta\s*4p\b", re.IGNORECASE), "SMETA 4P"),
    (re.compile(r"\bsmeta\b", re.IGNORECASE), "SMETA"),
    (re.compile(r"\biso\s*9001\s*:\s*2015\b", re.IGNORECASE), "ISO 9001:2015"),
    (re.compile(r"\br-kem\s*ii\b", re.IGNORECASE), "R-KEM II"),
    (re.compile(r"\br-tfix\b", re.IGNORECASE), "R-TFIX"),
    (re.compile(r"\bdin\s*7984\b", re.IGNORECASE), "DIN 7984"),
    (re.compile(r"\bsap\b", re.IGNORECASE), "SAP"),
    (re.compile(r"\bimm\b", re.IGNORECASE), "IMM"),
    (re.compile(r"\bwbs\b", re.IGNORECASE), "WBS"),
    (re.compile(r"\bschur\b", re.IGNORECASE), "Schur"),
    (re.compile(r"\bcoc\b", re.IGNORECASE), "COC"),
    (re.compile(r"\bcoa\b", re.IGNORECASE), "COA"),
]

# Pre-translation fixes for proper nouns / technical phrases that machine translators sometimes distort
_VI_PRE_FIXES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\btắc\s+kê\b", re.IGNORECASE), "tắc kê neo"),
]

CAPTION_LANG_MAP: dict[str, tuple[str, str | None]] = {
    "en_pl": ("en", "pl"),
    "vi": ("vi", None),
    "en": ("en", None),
    "pl": ("pl", None),
    "vi_en": ("vi", "en"),
    "vi_pl": ("vi", "pl"),
}


def resolve_caption_langs(mode: str) -> tuple[str, str | None]:
    """Return (top_lang, bottom_lang) for a caption language mode."""
    return CAPTION_LANG_MAP.get((mode or "en_pl").strip().lower(), ("en", "pl"))


def _make_ssl_context() -> ssl.SSLContext:
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _ensure_cache_loaded() -> None:
    global _CACHE_LOADED
    with _CACHE_LOCK:
        if _CACHE_LOADED:
            return
        _CACHE_LOADED = True
        try:
            if _CACHE_PATH.is_file():
                data = json.loads(_CACHE_PATH.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    _MEM_CACHE.update({str(k): str(v) for k, v in data.items()})
        except Exception:
            pass


def _save_cache() -> None:
    with _CACHE_LOCK:
        try:
            # Keep cache file bounded
            if len(_MEM_CACHE) > 5000:
                keys = list(_MEM_CACHE.keys())[-3500:]
                trimmed = {k: _MEM_CACHE[k] for k in keys}
            else:
                trimmed = dict(_MEM_CACHE)
            _CACHE_PATH.write_text(
                json.dumps(trimmed, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass


def _match_case(src: str, repl: str) -> str:
    if src.isupper():
        return repl.upper()
    if src[:1].isupper():
        return repl[:1].upper() + repl[1:]
    return repl


def _ampm_to_24h(match: re.Match[str]) -> str:
    hour = int(match.group(1))
    minute = int(match.group(2)) if match.group(2) is not None else 0
    meridiem = match.group(3).replace(".", "").replace(" ", "").lower()
    if meridiem == "pm":
        if hour < 12:
            hour += 12
    else:  # am
        if hour == 12:
            hour = 0
    return f"{hour:02d}:{minute:02d}"


def _post_clean_translation(text: str, target_lang: str = "") -> str:
    s = " ".join((text or "").replace("\r", " ").replace("\n", " ").split())
    for pat, repl in _CANONICAL_TERMS:
        s = pat.sub(repl, s)
    # Convert 12-hour AM/PM outputs (e.g. '6:00 p.m. to 6:30 p.m.') to clean 24-hour '18:00 to 18:30'
    s = re.sub(
        r"(?<!\d)(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*(a\.?\s*m\.?|p\.?\s*m\.?)(?![A-Za-z0-9])",
        _ampm_to_24h,
        s,
        flags=re.IGNORECASE,
    )
    tl = (target_lang or "").strip().lower()
    if tl == "en":
        # Corporate slogan & business context: "niềm tin" -> "Trust" (never religious "Faith")
        s = re.sub(r"\bfaith\b", lambda m: _match_case(m.group(0), "trust"), s, flags=re.IGNORECASE)
    elif tl == "pl":
        # Corporate Polish: "niềm tin" -> "Zaufanie" (never religious "Wiara")
        for pl_pat, pl_repl in (
            (r"\bwiara\b", "zaufanie"),
            (r"\bwiary\b", "zaufania"),
            (r"\bwiarę\b", "zaufanie"),
            (r"\bwierze\b", "zaufaniu"),
        ):
            s = re.sub(pl_pat, lambda m, r=pl_repl: _match_case(m.group(0), r), s, flags=re.IGNORECASE)
    # Remove stray spaces before punctuation
    s = re.sub(r"\s+([.,;:!?])", r"\1", s)
    return s.strip()


def translate_text(
    text: str,
    target_lang: str,
    *,
    source_lang: str = "vi",
    timeout: float = 12.0,
    retries: int = 3,
) -> str:
    """Translate a single clause cleanly using Google Translate public HTTPS endpoint (stdlib only)."""
    clean = " ".join((text or "").split()).strip()
    if not clean:
        return ""
    tl = (target_lang or "en").strip().lower()
    sl = (source_lang or "vi").strip().lower()
    if tl == sl:
        return clean

    _ensure_cache_loaded()
    cache_key = f"{sl}>{tl}|{clean}"
    with _CACHE_LOCK:
        cached = _MEM_CACHE.get(cache_key)
    if cached:
        return _post_clean_translation(cached, target_lang=tl)

    query_text = clean
    if sl == "vi":
        for pat, repl in _VI_PRE_FIXES:
            query_text = pat.sub(repl, query_text)

    url = (
        "https://translate.googleapis.com/translate_a/single"
        f"?client=gtx&sl={urllib.parse.quote(sl)}&tl={urllib.parse.quote(tl)}"
        f"&dt=t&q={urllib.parse.quote(query_text)}"
    )
    ctx = _make_ssl_context()
    last_err: Exception | None = None

    for attempt in range(max(1, retries)):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
                    )
                },
            )
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            payload = json.loads(raw)
            if isinstance(payload, list) and payload and isinstance(payload[0], list):
                pieces = [
                    str(seg[0])
                    for seg in payload[0]
                    if isinstance(seg, list) and seg and seg[0] is not None
                ]
                translated = _post_clean_translation("".join(pieces), target_lang=tl)
                if translated:
                    with _CACHE_LOCK:
                        _MEM_CACHE[cache_key] = translated
                    return translated
        except Exception as exc:
            last_err = exc
            if attempt + 1 < retries:
                time.sleep(0.45 * (attempt + 1))

    # Graceful offline fallback: keep source clause so video export never crashes
    _ = last_err
    return clean


def translate_clauses(
    clauses: Sequence[str],
    target_lang: str,
    *,
    source_lang: str = "vi",
    max_workers: int = 4,
) -> list[str]:
    """Translate a list of timed clauses 1-to-1 while preserving exact index correspondence."""
    items = [str(c or "") for c in clauses]
    if not items:
        return []
    tl = (target_lang or "en").strip().lower()
    sl = (source_lang or "vi").strip().lower()
    if tl == sl:
        return items

    _ensure_cache_loaded()

    def _one(txt: str) -> str:
        return translate_text(txt, tl, source_lang=sl)

    if len(items) <= 2 or max_workers <= 1:
        results = [_one(t) for t in items]
    else:
        with ThreadPoolExecutor(max_workers=min(max_workers, len(items))) as pool:
            results = list(pool.map(_one, items))

    _save_cache()
    return results
