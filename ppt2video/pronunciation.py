"""Natural Vietnamese-presenter pronunciation adapter for English words, brands & acronyms.

Designed specifically for VieNeu-TTS so English brands, technical codes, and acronyms
sound exactly like a native Vietnamese corporate MC/presenter (e.g., HPT -> 'hát pê tê',
XPT -> 'ích pê tê', WBS -> 'vê kép bê ét', ISO -> 'i ét ô', COC -> 'xê ô xê',
container -> 'công ten nơ', Team Building -> 'tim biu đing').

Subtitles and translations ALWAYS keep the original clean spelling.
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# 1. Multi-word phrases & brand names (matched longest-first)
# ---------------------------------------------------------------------------
_PHRASE_MAP: list[tuple[str, str]] = [
    ("The Rawlplug Company Ltd", "dơ rô pờ lớt căm pơ ni li mít tịt"),
    ("The Rawlplug Company", "dơ rô pờ lớt căm pơ ni"),
    ("Rawlplug Group", "rô pờ lớt gờ rúp"),
    ("Rawlings Brothers", "rô linh bờ ra dơ"),
    ("Szymon Siniakiewicz", "si môn si ni a kê vích"),
    ("HR Asia Award", "hát rờ ây giơ ơ uốt"),
    ("Team Building", "tim biu đing"),
    ("Timber Uno", "tim bơ u nô"),
    ("SMETA 4P", "sờ mê ta 4 pê"),
    ("R-KEM II", "rờ kem hai"),
    ("R-KEM", "rờ kem"),
    ("R-TFIX", "rờ tê phích"),
    ("Full HD", "phun hát đê"),
    ("Supply Chain", "sấp lai chen"),
    ("Power Point", "pao ơ poi"),
    ("You Tube", "diu túp"),
    ("R&D", "rờ và đê"),
    ("Công ty CP", "Công ty cổ phần"),
    ("TP.HCM", "thành phố hồ chí minh"),
]

_PHRASE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(rf"(?<![A-Za-zÀ-ỹ0-9]){re.escape(src)}(?![A-Za-zÀ-ỹ0-9])", re.IGNORECASE),
        dst,
    )
    for src, dst in sorted(_PHRASE_MAP, key=lambda kv: len(kv[0]), reverse=True)
]

# ---------------------------------------------------------------------------
# 2. Natural Vietnamese-presenter dictionary (brands, acronyms & common words)
# ---------------------------------------------------------------------------
_WORD_MAP: dict[str, str] = {
    # Rawlplug presentation brands, names & technical acronyms (natural Vietnamese MC style)
    "rawlplug": "rô pờ lớt",
    "rawlings": "rô linh",
    "brothers": "bờ ra dơ",
    "glasgow": "gờ lát gâu",
    "rawlhammer": "rô ham mơ",
    "rawlbolt": "rô bôn",
    "rawlanchor": "rô en cơ",
    "rawlnut": "rô nắt",
    "koelner": "cơ nơ",
    "timber": "tim bơ",
    "uno": "u nô",
    "szymon": "si môn",
    "siniakiewicz": "si ni a kê vích",
    "schur": "sua",
    "smeta": "sờ mê ta",
    "container": "công ten nơ",
    "containers": "công ten nơ",
    "agenda": "a gien đa",
    "din": "đin",
    "iso": "i ét ô",
    "itb": "i tê bê",
    "eti": "e tê i",
    "sap": "ét a pê",
    "imm": "i em em",
    "wbs": "vê kép bê ét",
    "hpt": "hát pê tê",
    "xpt": "ích pê tê",
    "qa": "kiu ây",
    "qc": "kiu xi",
    "coc": "xê ô xê",
    "coa": "xê ô a",
    "hr": "hát rờ",
    # Vietnamese corporate & administrative abbreviations
    "tnhh": "trách nhiệm hữu hạn",
    "mtv": "một thành viên",
    "tphcm": "thành phố hồ chí minh",
    "hcm": "hồ chí minh",
    "kcn": "khu công nghiệp",
    "pccc": "phòng cháy chữa cháy",
    "vnd": "việt nam đồng",
    "ubnd": "ủy ban nhân dân",
    "cntt": "công nghệ thông tin",
    "bhxh": "bảo hiểm xã hội",
    "bhyt": "bảo hiểm y tế",
    "cskh": "chăm sóc khách hàng",
    "hcns": "hành chính nhân sự",
    # Common corporate, engineering, marketing & tech English (as spoken naturally in Vietnam)
    "company": "căm pơ ni",
    "limited": "li mít tịt",
    "ltd": "li mít tịt",
    "inc": "in cóp",
    "corp": "cóp",
    "group": "gờ rúp",
    "global": "gờ lô bồ",
    "international": "in tơ ne sần nồ",
    "asia": "ây giơ",
    "europe": "iu rốp",
    "poland": "ba lan",
    "vietnam": "việt nam",
    "award": "ơ uốt",
    "awards": "ơ uốt",
    "team": "tim",
    "building": "biu đing",
    "teamwork": "tim uốc",
    "leader": "lít đơ",
    "manager": "me nơ giơ",
    "director": "đai réc tơ",
    "ceo": "xê e ô",
    "cfo": "xê ép ô",
    "coo": "xê ô ô",
    "cto": "xê tê ô",
    "staff": "sờ táp",
    "vision": "vi giần",
    "mission": "mít sần",
    "brand": "bờ ren",
    "branding": "bờ ren đing",
    "marketing": "ma két ting",
    "sales": "sêu",
    "sale": "sêu",
    "service": "sơ vít",
    "services": "sơ vít",
    "solution": "sơ lu sần",
    "solutions": "sơ lu sần",
    "quality": "qua li ti",
    "standard": "sờ ten đớt",
    "system": "sít tầm",
    "factory": "phác tơ ri",
    "logistics": "lô gít tích",
    "supply": "sấp lai",
    "chain": "chen",
    "partner": "pát nơ",
    "partners": "pát nơ",
    "audit": "o đít",
    "safety": "sếp ti",
    "green": "gờ rin",
    "eco": "ê cô",
    "innovation": "in nô vây sần",
    "digital": "đi gi tồ",
    "smart": "sờ mát",
    "premium": "pờ ri mi ầm",
    "pro": "pờ rô",
    "studio": "sờ tu đi ô",
    "workshop": "uốc sóp",
    "training": "trây ning",
    "meeting": "mít ting",
    "event": "i ven",
    "project": "pờ rô giếch",
    "target": "ta ghét",
    "report": "ri pót",
    "review": "ri viu",
    "feedback": "phít bách",
    "update": "ắp đết",
    "upgrade": "ắp gờ rết",
    "roadmap": "rốt mép",
    "timeline": "tham lai",
    "design": "đi dai",
    "model": "mô đen",
    "version": "vơ giần",
    "support": "sấp pót",
    "shipping": "síp ping",
    "packing": "pác king",
    "automation": "ô tô mây sần",
    "hardware": "hát que",
    "software": "sóp que",
    "platform": "pờ lát phom",
    "cloud": "cờ lao",
    "server": "sơ vơ",
    "data": "đa ta",
    "dashboard": "đát bo",
    "online": "on lai",
    "offline": "óp lai",
    "live": "lai",
    "livestream": "lai sờ trim",
    "video": "vi đi ô",
    "audio": "ô đi ô",
    "voice": "voi",
    "slide": "sờ lai",
    "slides": "sờ lai",
    "powerpoint": "pao ơ poi",
    "excel": "ích seo",
    "word": "uốt",
    "office": "óp phít",
    "google": "gu gồ",
    "microsoft": "mai cờ rô sóp",
    "apple": "áp pồ",
    "youtube": "diu túp",
    "facebook": "phây búc",
    "tiktok": "tích tóc",
    "linkedin": "linh in",
    "instagram": "in sờ ta gờ ram",
    "website": "quép sai",
    "web": "quép",
    "app": "áp",
    "mobile": "mô bai",
    "email": "i meo",
    "mail": "meo",
    "link": "linh",
    "click": "cờ lích",
    "download": "đao lốt",
    "upload": "ắp lốt",
    "file": "phai",
    "folder": "phâu đơ",
    "logo": "lô gô",
    "banner": "ben nơ",
    "poster": "pốt tơ",
    "brochure": "bờ rô sua",
    "catalog": "ca ta lô",
    "catalogue": "ca ta lô",
    "profile": "pờ rô phai",
    "intro": "in trô",
    "outro": "ao trô",
    "welcome": "queo căm",
    "hello": "hê lô",
    "plus": "pờ lớt",
    "max": "mắc",
    "mini": "mi ni",
    "ultra": "un tra",
    "turbo": "tơ bô",
    "power": "pao ơ",
    "fastener": "phát tơ nơ",
    "fasteners": "phát tơ nơ",
    "zero": "dê rô",
    "carbon": "các bon",
    "solar": "sô la",
    "check": "chếch",
    "checklist": "chếch lít",
    "test": "tét",
    "testing": "tét ting",
    "wifi": "oai phai",
    "bluetooth": "bờ lu tút",
    "laptop": "láp tóp",
    "smartphone": "sờ mát phôn",
    "robot": "rô bốt",
    "camera": "ca mê ra",
    "sensor": "sen sơ",
    "laser": "la de",
    "motor": "mô tơ",
    "module": "mô đun",
    "panel": "pa neo",
    "driver": "đờ rai vơ",
    "code": "cốt",
    "demo": "đê mô",
    "showroom": "sâu rum",
    "show": "sâu",
    "cup": "cúp",
    "coffee": "cà phê",
    "cafe": "cà phê",
    "vip": "víp",
    # Common acronyms (natural Vietnamese style)
    "ai": "ây ai",
    "it": "ai ti",
    "kpi": "ca pê i",
    "okr": "ô ca rờ",
    "roi": "rờ ô i",
    "erp": "e rờ pê",
    "crm": "xê rờ mờ",
    "oem": "ô e mờ",
    "odm": "ô đê mờ",
    "fdi": "ép đê i",
    "gdp": "gờ đê pê",
    "vat": "vê a tê",
    "sop": "ét ô pê",
    "sla": "ét lờ a",
    "pdf": "pê đê ép",
    "ppt": "pê pê tê",
    "pptx": "pê pê tê ích",
    "mp4": "mờ pê bốn",
    "mp3": "mờ pê ba",
    "png": "pê nờ gờ",
    "jpg": "giây pếch",
    "hd": "hát đê",
    "usb": "u ét bê",
    "led": "lét",
    "cnc": "xê nờ xê",
    "cad": "két",
    "plc": "pê lờ xê",
    "iot": "i ô tê",
    "api": "a pê i",
    "sdk": "ét đê ca",
    "ui": "iu ai",
    "ux": "iu ích",
    "gps": "gờ pê ét",
    "qr": "kiu a",
    "rfid": "rờ ép i đê",
    "sku": "ét ca u",
    "bom": "bê ô mờ",
    "fob": "ép ô bê",
    "cif": "xê i ép",
    "ddp": "đê đê pê",
    "msds": "mờ ét đê ét",
    "rohs": "rô hát ét",
    "ce": "xê e",
    "ul": "u lờ",
    "astm": "a ét tê mờ",
    "uk": "iu cây",
    "us": "iu ét",
    "usa": "iu ét ây",
    "eu": "e u",
    "b2b": "bê hai bê",
    "b2c": "bê hai xê",
    "4k": "bốn ca",
    "3d": "ba đê",
    "2d": "hai đê",
}

# Vietnamese-style letter names for any unlisted ALL-CAPS technical acronyms (e.g. XYZ -> ích i dét)
_LETTER_NAMES_VI: dict[str, str] = {
    "A": "a",
    "B": "bê",
    "C": "xê",
    "D": "đê",
    "E": "e",
    "F": "ép",
    "G": "gờ",
    "H": "hát",
    "I": "i",
    "J": "gi",
    "K": "ca",
    "L": "lờ",
    "M": "mờ",
    "N": "nờ",
    "O": "ô",
    "P": "pê",
    "Q": "cu",
    "R": "rờ",
    "S": "ét",
    "T": "tê",
    "U": "u",
    "V": "vê",
    "W": "vê kép",
    "X": "ích",
    "Y": "i",
    "Z": "dét",
}

_PRONOUNCE_AS_WORD = {
    "SMETA", "DIN", "VIP", "LED", "CAD", "NASA", "ASEAN", "NATO", "UNESCO", "RAM", "ROM", "SIM",
}


def _convert_token(tok: str) -> str:
    """Convert known English words, acronyms, and technical units to natural Vietnamese speech."""
    m = re.match(r"^([^A-Za-zÀ-ỹ0-9]*)(.*?)([^A-Za-zÀ-ỹ0-9]*)$", tok)
    if not m:
        return tok
    lead, core, trail = m.groups()
    if not core or not core.isascii():
        return tok

    low = core.lower()
    if low in _WORD_MAP:
        return f"{lead}{_WORD_MAP[low]}{trail}"

    # Units attached to numbers: 18V -> 18 vôn, 4P -> 4 pê, 5G -> 5 gờ, 24W -> 24 oát
    m_unit = re.fullmatch(r"(\d+(?:[.,]\d+)?)(V|W|P|G|K|M|GB|MB|TB|Hz|kHz|MHz|mm|cm|km|kg|kW|mA)", core)
    if m_unit:
        num, unit = m_unit.groups()
        unit_map = {
            "V": "vôn",
            "W": "oát",
            "P": "pê",
            "G": "gờ",
            "K": "ca",
            "M": "mờ",
            "GB": "ghi",
            "MB": "mê",
            "TB": "tê ra bai",
            "Hz": "héc",
            "kHz": "ki lô héc",
            "MHz": "mê ga héc",
            "mm": "mi li mét",
            "cm": "xen ti mét",
            "km": "ki lô mét",
            "kg": "ki lô gam",
            "kW": "ki lô oát",
            "mA": "mi li am pe",
        }
        return f"{lead}{num} {unit_map[unit]}{trail}"

    # Factory/building codes like A18-4 -> a 18 4
    m_code = re.fullmatch(r"([A-Za-z])(\d+)-(\d+)", core)
    if m_code:
        ltr, n1, n2 = m_code.groups()
        return f"{lead}{ltr.lower()} {n1} {n2}{trail}"

    # Hyphenated ASCII compound (e.g. R-KEM, Hi-Tech)
    if "-" in core and all(p.isascii() for p in core.split("-") if p):
        parts = core.split("-")
        converted = [_convert_token(p) for p in parts]
        if converted != parts:
            return f"{lead}{' '.join(converted)}{trail}"

    # Pure ALL-CAPS technical acronym (2–5 letters) -> natural Vietnamese letter spelling
    if core.isupper() and core.isalpha() and 2 <= len(core) <= 5 and core not in _PRONOUNCE_AS_WORD:
        spelled = " ".join(_LETTER_NAMES_VI.get(ch, ch.lower()) for ch in core)
        return f"{lead}{spelled}{trail}"

    # Possessive ('s) e.g. Rawlplug's
    if low.endswith("'s") and len(core) > 2:
        base = core[:-2]
        conv_base = _convert_token(base)
        if conv_base != base:
            return f"{lead}{conv_base}{trail}"

    return tok


def _format_vi_clock(match: re.Match[str]) -> str:
    h = int(match.group(1))
    m = int(match.group(2))
    if m == 0:
        return f"{h} giờ"
    if m < 10:
        return f"{h} giờ {m} phút"
    return f"{h} giờ {m}"


def _format_vi_dmy(match: re.Match[str]) -> str:
    d = int(match.group(1))
    mo = int(match.group(2))
    y = match.group(3)
    return f"ngày {d} tháng {mo} năm {y}"


def _format_vi_my(match: re.Match[str]) -> str:
    mo = int(match.group(1))
    y = match.group(2)
    return f"tháng {mo} năm {y}"


def normalize_vietnamese_datetime_for_tts(text: str) -> str:
    """
    Normalize Vietnamese clock times, months, and dates for natural TTS speech
    (without altering subtitle display text):
    - '18 giờ 00', '16:00', '14:00', '08:00', '16h00' -> '18 giờ', '16 giờ', '14 giờ', '8 giờ' (drops 'không không')
    - '18 giờ 30', '16:30', '08:05' -> '18 giờ 30', '16 giờ 30', '8 giờ 5 phút'
    - 'tháng 06', 'ngày 09', 'mùng 05' -> 'tháng 6', 'ngày 9', 'mùng 5'
    - '09/06/2026' -> 'ngày 9 tháng 6 năm 2026'
    - Remaining numeric colons (e.g. 'ISO 9001:2015') -> 'ISO 9001 2015'
    """
    if not text or not text.strip():
        return text

    s = text
    # 1a. Spoken Vietnamese clock times: '18 giờ 00', '16 giờ 00 phút', '08 giờ 30', '18 giờ 05'
    s = re.sub(
        r"(?<!\d)([01]?\d|2[0-3])\s*giờ\s*([0-5]\d)(?:\s*phút)?(?!\d)",
        _format_vi_clock,
        s,
        flags=re.IGNORECASE,
    )
    # 1b. Leading zero before 'giờ': '08 giờ' -> '8 giờ'
    s = re.sub(
        r"(?<!\d)0([0-9])\s*giờ\b",
        r"\1 giờ",
        s,
        flags=re.IGNORECASE,
    )
    # 1c. Clock times with ':' / 'h' / 'g': 16:00, 14:00, 08:00, 16h00, 18g00, 16:30, 08h15
    s = re.sub(
        r"(?<!\d)([01]?\d|2[0-3])\s*(?::|[hHgG])\s*([0-5]\d)(?:\s*giờ)?(?!\d)",
        _format_vi_clock,
        s,
        flags=re.IGNORECASE,
    )
    # 2. Full dates DD/MM/YYYY or DD-MM-YYYY (e.g. 'ngày 09/06/2026' or '09/06/2026')
    s = re.sub(
        r"(?:ngày\s+)?(?<!\d)(0?[1-9]|[12]\d|3[01])\s*[/\-]\s*(0?[1-9]|1[0-2])\s*[/\-]\s*(\d{4})(?!\d)",
        _format_vi_dmy,
        s,
        flags=re.IGNORECASE,
    )
    # 3. Month/Year MM/YYYY (e.g. 'tháng 06/2026' or '06/2026')
    s = re.sub(
        r"(?:tháng\s+)?(?<!\d)(0?[1-9]|1[0-2])\s*/\s*(\d{4})(?!\d)",
        _format_vi_my,
        s,
        flags=re.IGNORECASE,
    )
    # 4. Leading zeros after Vietnamese time/date/ordinal nouns: 'tháng 06' -> 'tháng 6', 'ngày 09' -> 'ngày 9'
    s = re.sub(
        r"\b(tháng|ngày|mùng|mồng|lúc|quý|khu|số|slide|trang|chương|phần|bước|tầng)\s+0([1-9])\b",
        r"\1 \2",
        s,
        flags=re.IGNORECASE,
    )
    # 5. Any remaining numeric colons (e.g. ISO 9001:2015) -> space so TTS never reads 'hai chấm'
    s = re.sub(r"(?<=\d):(?=\d)", " ", s)
    return s


def phoneticize_english_for_vieneu(text: str) -> str:
    """
    Convert English brands, acronyms, and loanwords inside Vietnamese narration into
    natural Vietnamese-presenter pronunciation for VieNeu-TTS.

    Preserves all Vietnamese words, numbers, punctuation pauses, and line breaks.
    """
    if not text or not text.strip():
        return text

    out_lines: list[str] = []
    for line in text.split("\n"):
        s = line
        for pat, repl in _PHRASE_PATTERNS:
            s = pat.sub(repl, s)
        tokens = s.split(" ")
        conv_tokens = [_convert_token(tok) if tok else "" for tok in tokens]
        out_lines.append(" ".join(conv_tokens))
    return "\n".join(out_lines)
