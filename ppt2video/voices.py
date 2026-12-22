"""Curated Vietnamese TTS voice catalog (VieNeu-TTS v3 Turbo + Edge-TTS)."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Literal

EngineType = Literal["vieneu", "edge"]


@dataclass(frozen=True)
class VoicePreset:
    index: int
    voice_id: str
    name: str
    gender: Literal["Nam", "Nữ"]
    region: str
    style: str
    engine: EngineType
    featured: bool = False
    aliases: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        star = "⭐ " if self.featured else ""
        tag = "VieNeu" if self.engine == "vieneu" else "Edge Online"
        return f"{self.index:02d}. {star}{self.name} ({self.gender} · {self.region} · {self.style}) [{tag}]"


DEFAULT_VOICE = "Hải Đăng"

# 25 giọng VieNeu-TTS v3 Turbo (48 kHz, chạy offline CPU/GPU) + 2 giọng Edge-TTS tiếng Việt
VIETNAMESE_VOICES: tuple[VoicePreset, ...] = (
    # --- 10 giọng tuyển chọn VieNeu-TTS ---
    VoicePreset(1, "Hải Đăng", "Hải Đăng", "Nam", "Bắc", "Tự nhiên (Mặc định)", "vieneu", True, ("Minh Quân Pro", "Minh Quân")),
    VoicePreset(2, "Thùy Dung", "Thùy Dung", "Nữ", "Nam", "Tin tức", "vieneu", True),
    VoicePreset(3, "Thiện Minh", "Thiện Minh", "Nam", "Bắc", "Kể chuyện", "vieneu", True, ("Anh Khôi",)),
    VoicePreset(4, "Mai Anh", "Mai Anh", "Nữ", "Bắc", "Tin tức", "vieneu", True),
    VoicePreset(5, "Trúc Ly", "Trúc Ly", "Nữ", "Bắc", "Tự nhiên", "vieneu", True),
    VoicePreset(6, "Thiền Tâm Đức", "Thiền Tâm Đức", "Nam", "Bắc", "Kể chuyện", "vieneu", True),
    VoicePreset(7, "Ngọc Huyền", "Ngọc Huyền", "Nữ", "Bắc", "Tự nhiên", "vieneu", True),
    VoicePreset(8, "Quang Sơn", "Quang Sơn", "Nam", "Trung", "Tự nhiên", "vieneu", True),
    VoicePreset(9, "Ngọc Trân", "Ngọc Trân", "Nữ", "Trung", "Tự nhiên", "vieneu", True),
    VoicePreset(10, "Adam bựa", "Adam bựa", "Nam", "Bắc", "Tự nhiên", "vieneu", True),
    # --- Miền Bắc (VieNeu-TTS) ---
    VoicePreset(11, "Minh Đức", "Minh Đức", "Nam", "Bắc", "Tin tức", "vieneu"),
    VoicePreset(12, "Phạm Tuyên", "Phạm Tuyên", "Nam", "Bắc", "Tự nhiên", "vieneu"),
    VoicePreset(13, "Xuân Vĩnh", "Xuân Vĩnh", "Nam", "Bắc", "Tự nhiên", "vieneu"),
    VoicePreset(14, "Thanh Bình", "Thanh Bình", "Nam", "Bắc", "Kể chuyện", "vieneu"),
    VoicePreset(15, "Quốc Tuấn", "Quốc Tuấn", "Nam", "Bắc", "Tự nhiên", "vieneu", False, ("Mạnh Dũng",)),
    VoicePreset(16, "Ngọc Linh", "Ngọc Linh", "Nữ", "Bắc", "Kể chuyện", "vieneu"),
    VoicePreset(17, "Đoan Trang", "Đoan Trang", "Nữ", "Bắc", "Tự nhiên", "vieneu"),
    VoicePreset(18, "Quỳnh Anh", "Quỳnh Anh", "Nữ", "Bắc", "Đọc truyện", "vieneu"),
    # --- Miền Nam (VieNeu-TTS) ---
    VoicePreset(19, "Thái Sơn", "Thái Sơn", "Nam", "Nam", "Kể chuyện", "vieneu"),
    VoicePreset(20, "Minh Triết", "Minh Triết", "Nam", "Nam", "Tin tức", "vieneu"),
    VoicePreset(21, "Đức Trí", "Đức Trí", "Nam", "Nam", "Đọc truyện", "vieneu"),
    VoicePreset(22, "Adam", "Adam", "Nam", "Nam", "Tự nhiên", "vieneu"),
    VoicePreset(23, "Thục Đoan", "Thục Đoan", "Nữ", "Nam", "Kể chuyện", "vieneu"),
    VoicePreset(24, "Mỹ Duyên", "Mỹ Duyên", "Nữ", "Nam", "Đọc truyện", "vieneu"),
    VoicePreset(25, "Kim Thanh", "Kim Thanh", "Nữ", "Nam", "Đọc truyện", "vieneu"),
    # --- 2 giọng Edge-TTS tiếng Việt (online siêu nhẹ) ---
    VoicePreset(26, "vi-VN-NamMinhNeural", "Nam Minh", "Nam", "Bắc", "Edge Online", "edge", False, ("NamMinh",)),
    VoicePreset(27, "vi-VN-HoaiMyNeural", "Hoài My", "Nữ", "Bắc", "Edge Online", "edge", False, ("HoaiMy",)),
)


def _normalize(text: str) -> str:
    s = unicodedata.normalize("NFD", text.strip().lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.replace("đ", "d")
    return " ".join(s.split())


def filter_voices(
    *,
    gender: str | None = None,
    engine: str | None = None,
) -> list[VoicePreset]:
    """Filter curated Vietnamese voices by gender ('nam'/'nu') and/or engine ('vieneu'/'edge')."""
    result = list(VIETNAMESE_VOICES)
    if gender:
        g = _normalize(gender)
        if g in ("nam", "male", "m"):
            result = [v for v in result if v.gender == "Nam"]
        elif g in ("nu", "female", "f"):
            result = [v for v in result if v.gender == "Nữ"]
    if engine and engine != "auto":
        e = engine.strip().lower()
        result = [v for v in result if v.engine == e]
    return result


def resolve_voice(
    voice: str | int | None,
    engine: str = "auto",
) -> tuple[str, EngineType]:
    """
    Resolve a voice name, number (1..27), alias, or Edge-TTS ShortName
    into (canonical_voice_id, engine).
    """
    if voice is None or str(voice).strip() == "":
        raw = DEFAULT_VOICE
    else:
        raw = str(voice).strip()

    # 1. Numeric lookup (e.g. "1" -> Hải Đăng)
    if raw.isdigit():
        idx = int(raw)
        for preset in VIETNAMESE_VOICES:
            if preset.index == idx:
                return preset.voice_id, preset.engine
        raise ValueError(
            f"Số thứ tự giọng không hợp lệ: {idx}. Chọn từ 1 đến {len(VIETNAMESE_VOICES)}."
        )

    # 2. Match against curated presets (exact, case-insensitive, accent-insensitive, aliases)
    norm = _normalize(raw)
    for preset in VIETNAMESE_VOICES:
        candidates = (preset.voice_id, preset.name, *preset.aliases)
        if any(_normalize(c) == norm for c in candidates):
            chosen_engine: EngineType = preset.engine
            if engine in ("vieneu", "edge"):
                chosen_engine = engine  # type: ignore[assignment]
            return preset.voice_id, chosen_engine

    # 3. Direct Edge-TTS ShortName (e.g. en-US-AriaNeural, vi-VN-HoaiMyNeural)
    if engine == "edge" or raw.endswith("Neural") or ("-" in raw and len(raw.split("-")) >= 3):
        return raw, "edge"

    # 4. Otherwise treat as custom VieNeu voice name (e.g. cloned voice)
    return raw, "vieneu"


def format_voice_table(
    *,
    gender: str | None = None,
    engine: str | None = None,
) -> str:
    voices = filter_voices(gender=gender, engine=engine)
    lines = [
        f"Danh sách {len(voices)} giọng đọc tiếng Việt (dùng tên hoặc số thứ tự với --voice):",
        "-" * 74,
    ]
    for v in voices:
        lines.append(v.label)
    lines.append("-" * 74)
    lines.append('Ví dụ: ppt2video slide.pptx --voice "Hải Đăng"   hoặc   ppt2video slide.pptx --voice 1')
    return "\n".join(lines)
