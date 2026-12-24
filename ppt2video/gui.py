"""PPT2Video Studio Pro — Luxury Black & Gold Desktop App (16:9 · 27 Vietnamese Voices · ToonCraft Captions & Post-Processing)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from PIL import Image

from .converter import ConvertOptions, convert
from .notes import extract_notes
from .player import AudioPlayer, EmbeddedVideoDecoder
from .renderer import export_slides
from .script_io import (
    format_script_text,
    load_script_file,
    parse_script_text,
    save_notes_to_pptx,
)
from .tts import audio_extension_for, text_to_speech
from .voices import VIETNAMESE_VOICES, VoicePreset, filter_voices

try:
    import customtkinter as ctk
except ImportError as exc:  # pragma: no cover
    raise RuntimeError(
        "Chưa cài CustomTkinter cho giao diện Pro. Hãy chạy:\n  pip install customtkinter"
    ) from exc


ASPECT_PRESETS: dict[str, tuple[str, int]] = {
    "16:9 Full HD (1920×1080)": ("16:9", 1080),
    "16:9 HD (1280×720)": ("16:9", 720),
    "Giữ nguyên tỷ lệ slide": ("original", 1080),
}

CAPTION_PRESETS: dict[str, str] = {
    "ToonCraft Pop-Highlight (phóng từng chữ)": "tooncraft_pop",
    "Karaoke đổi màu mượt": "karaoke",
    "Phụ đề hộp nền doanh nghiệp": "box",
    "Dòng chữ chạy ngang (Ticker)": "ticker",
    "Tắt chữ chạy trên video": "none",
}

CAPTION_LANG_PRESETS: dict[str, str] = {
    "Song ngữ: Tiếng Anh (trên) + Ba Lan (dưới)": "en_pl",
    "Tiếng Việt (theo kịch bản gốc)": "vi",
    "Chỉ Tiếng Anh (dịch từ tiếng Việt)": "en",
    "Chỉ Tiếng Ba Lan (dịch từ tiếng Việt)": "pl",
    "Song ngữ: Tiếng Việt (trên) + Tiếng Anh (dưới)": "vi_en",
    "Song ngữ: Tiếng Việt (trên) + Ba Lan (dưới)": "vi_pl",
}

CAPTION_COLORS: dict[str, str] = {
    "Vàng Gold (#FACC15)": "#FACC15",
    "Xanh Neon ToonCraft (#39FF14)": "#39FF14",
    "Xanh Cyan (#38BDF8)": "#38BDF8",
    "Cam Nổi (#FB923C)": "#FB923C",
}

LOGO_POS_PRESETS: dict[str, str] = {
    "Góc trên phải": "tr",
    "Góc trên trái": "tl",
    "Góc dưới phải": "br",
    "Góc dưới trái": "bl",
}

TRANSITION_PRESETS: dict[str, str] = {
    "Mờ dần mượt (Fade — Chuẩn PowerPoint)": "fade",
    "✨ Tự động Doanh nghiệp (Auto Pro — 6 kiểu)": "auto_pro",
    "🎬 Tự động Điện ảnh (Auto Cinema — 8 kiểu)": "auto_cinema",
    "🎲 Tự động Đa dạng (Auto All — 20 kiểu)": "auto_all",
    "Trượt mượt sang trái (Smooth Left)": "smoothleft",
    "Trượt mượt sang phải (Smooth Right)": "smoothright",
    "Trượt mượt lên trên (Smooth Up)": "smoothup",
    "Đẩy ngang PowerPoint (Slide Left)": "slideleft",
    "Phủ đè sang trái (Cover Left)": "coverleft",
    "Vén mở sang phải (Reveal Right)": "revealright",
    "Quét màn sang trái (Wipe Left)": "wipeleft",
    "Quét màn chéo góc (Wipe TL)": "wipetl",
    "Gạt chéo mượt (Diag TL)": "diagtl",
    "Mở rèm ngang giữa (Horz Open)": "horzopen",
    "Mở rèm dọc giữa (Vert Open)": "vertopen",
    "Phóng to mượt (Zoom In)": "zoomin",
    "Mở vòng tròn (Circle Open)": "circleopen",
    "Cắt vòng tròn (Circle Crop)": "circlecrop",
    "Quét kim đồng hồ (Radial)": "radial",
    "Tan rã tinh tế (Dissolve)": "dissolve",
    "Chuyển qua nền đen (Fade Black)": "fadeblack",
    "Chuyển qua nền trắng (Fade White)": "fadewhite",
    "Cắt lát ngang (Slice Left)": "hlslice",
    "Sóng gió ngang (Wind Left)": "hlwind",
    "Ép khung co giãn (Squeeze H)": "squeezeh",
    "Không hiệu ứng (Cắt thẳng)": "none",
}

# Exact ToonCraft-Studio restrained dark obsidian palette + readable high-contrast gold accents
C_BG = ("#F8FAFC", "#0A0C10")
C_SURFACE = ("#FFFFFF", "#12161F")
C_CARD = ("#F1F5F9", "#171C26")
C_CARD_HOVER = ("#E2E8F0", "#222938")
C_CTRL = ("#E2E8F0", "#232A36")
C_CTRL_HOVER = ("#CBD5E1", "#2F3848")
C_BORDER = ("#CBD5E1", "#232A36")
C_GOLD = ("#D97706", "#F59E0B")
C_GOLD_DEEP = ("#B45309", "#B45309")
C_GOLD_DEEP_HOVER = ("#92400E", "#92400E")
C_GOLD_BRIGHT = ("#D97706", "#FBBF24")
C_GOLD_HOVER = ("#B45309", "#D97706")
C_GOLD_PILL = ("#FEF3C7", "#261E11")
C_GOLD_TEXT = "#111317"
C_GOLD_DISABLED_TEXT = "#3F2A08"
C_SUCCESS = ("#059669", "#34D399")
C_DANGER = ("#DC2626", "#EF4444")
C_TEXT = ("#1E293B", "#B8C1CE")
C_MUTED = ("#64748B", "#7B8596")


def _asset_path(name: str) -> Path | None:
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "ppt2video" / "assets" / name)
        candidates.append(Path(sys.executable).resolve().parent / "assets" / name)
    candidates.append(Path(__file__).resolve().parent / "assets" / name)
    for p in candidates:
        if p.is_file():
            return p
    return None


def _open_path(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def _make_letterboxed_image(img_path: Path, width: int, height: int) -> Image.Image:
    with Image.open(img_path) as im:
        rgb = im.convert("RGB")
        rgb.thumbnail((width, height), Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (width, height), (9, 13, 22))
        x = (width - rgb.width) // 2
        y = (height - rgb.height) // 2
        canvas.paste(rgb, (x, y))
        return canvas


def _estimate_seconds(text: str, speed: float = 1.0) -> float:
    words = len(text.split())
    if words == 0:
        return 0.0
    return max(1.0, words / (2.6 * max(0.5, speed)))


def _fmt_mmss(ms: int) -> str:
    sec = max(0, int(ms // 1000))
    m, s = divmod(sec, 60)
    return f"{m:02d}:{s:02d}"


_MULTI_BRACKET_RE = re.compile(
    r"\[\s*(?:slide|trang)\s*\d+(?:\s*[-–—~]\s*\d+)?[^\]]*\]",
    re.IGNORECASE,
)
_MULTI_LINE_RE = re.compile(
    r"^\s*(?:[=#*\-]+\s*)?(?:slide|trang)\s*\d+(?:\s*[-–—~]\s*\d+)?(?:\s*[:\-–—.|]\s*|\s*[=#*\-]*\s*$)",
    re.IGNORECASE,
)


def _is_multi_slide_script(text: str) -> bool:
    """Detect when a user pastes a full multi-slide script directly into the single-slide editor."""
    if len(_MULTI_BRACKET_RE.findall(text)) >= 2:
        return True
    return sum(1 for ln in text.splitlines() if _MULTI_LINE_RE.match(ln)) >= 2


class PPT2VideoStudioApp(ctk.CTk):
    def __init__(self) -> None:
        if sys.platform == "win32":
            try:
                import ctypes

                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                    "Rawlplug.PPT2Video.Studio.Pro"
                )
            except Exception:
                pass

        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("PPT2Video Studio Pro — Gold Edition · 16:9 · 27 Giọng Việt")
        self.geometry("1280x780")
        self.minsize(1060, 660)
        self.configure(fg_color=C_BG)

        self._window_icon_photo: tk.PhotoImage | None = None
        self._apply_hd_window_icon()
        # Re-apply after CustomTkinter's internal 200ms iconbitmap timer so taskbar stays razor-sharp HD
        self.after(260, self._apply_hd_window_icon)
        self.after(700, self._apply_hd_window_icon)

        self._voices: list[VoicePreset] = list(VIETNAMESE_VOICES)
        self._busy = False
        self._slide_images: list[Path] = []
        self._scripts: list[str] = []
        self._current_slide_idx: int = -1
        self._slide_cards: list[tuple[ctk.CTkFrame, ctk.CTkLabel]] = []
        self._thumb_refs: list[ctk.CTkImage] = []
        self._main_preview_img: ctk.CTkImage | None = None
        self._brand_icon_img: ctk.CTkImage | None = None
        self._last_output_video: Path | None = None
        self._preview_cache_dir = Path(tempfile.mkdtemp(prefix="ppt2video_studio_"))
        self._player = AudioPlayer()
        self._video_decoder = EmbeddedVideoDecoder(width=480, height=270, fps=20)
        self._preview_mode: str = "slide"  # "slide" | "video"
        self._video_frame_img: ctk.CTkImage | None = None
        self._last_scrub_ts: float = 0.0
        self._seeking_drag = False
        self._closing = False

        # Core state vars
        self.pptx_var = tk.StringVar(value="")
        self.output_var = tk.StringVar(value="")
        self.gender_var = tk.StringVar(value="Tất cả")
        self.voice_var = tk.StringVar(value="")
        self.aspect_var = tk.StringVar(value="16:9 Full HD (1920×1080)")
        self.caption_var = tk.StringVar(value="ToonCraft Pop-Highlight (phóng từng chữ)")
        self.caption_lang_var = tk.StringVar(value="Song ngữ: Tiếng Anh (trên) + Ba Lan (dưới)")
        self.caption_color_var = tk.StringVar(value="Vàng Gold (#FACC15)")
        self.caption_bg_var = tk.BooleanVar(value=False)
        self.transition_var = tk.StringVar(value="Mờ dần mượt (Fade — Chuẩn PowerPoint)")
        self.transition_dur_var = tk.StringVar(value="1.2")
        self.speed_val: float = 0.95
        self.target_wpm_var = tk.StringVar(value="0")
        self.auto_clean_var = tk.BooleanVar(value=True)
        self.gap_var = tk.StringVar(value="1.2")
        self.duration_var = tk.StringVar(value="3")
        self.srt_var = tk.BooleanVar(value=True)
        self.anim_var = tk.BooleanVar(value=True)
        self.english_phonetics_var = tk.BooleanVar(value=True)
        self.fast_cpu_var = tk.BooleanVar(value=False)

        # ToonCraft Pro post-processing vars
        self.bgm_var = tk.StringVar(value="")
        self.bgm_vol_val: float = 0.16
        self.ducking_var = tk.BooleanVar(value=True)
        self.loudnorm_var = tk.BooleanVar(value=True)
        self.logo_var = tk.StringVar(value="")
        self.logo_pos_var = tk.StringVar(value="Góc trên phải")
        self.intro_var = tk.StringVar(value="")
        self.outro_var = tk.StringVar(value="")

        self._build_layout()
        self._refresh_voice_list()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_player()

    def _apply_hd_window_icon(self) -> None:
        """Apply crisp HiDPI icon to titlebar & Windows 11 taskbar (avoids 16px stretch blur)."""
        png_ico = _asset_path("app_icon.png")
        ico = _asset_path("app_icon.ico")
        if png_ico:
            try:
                from PIL import ImageTk

                if self._window_icon_photo is None:
                    with Image.open(png_ico) as im:
                        im_256 = im.convert("RGBA").resize((256, 256), Image.Resampling.LANCZOS)
                        self._window_icon_photo = ImageTk.PhotoImage(im_256)
                self.iconphoto(True, self._window_icon_photo)
            except Exception:
                pass
        if ico and sys.platform == "win32":
            try:
                import ctypes

                user32 = ctypes.windll.user32
                hwnd = user32.GetParent(self.winfo_id()) or self.winfo_id()
                IMAGE_ICON = 1
                LR_LOADFROMFILE = 0x0010
                WM_SETICON = 0x0080
                ICON_SMALL = 0
                ICON_BIG = 1
                hicon_big = user32.LoadImageW(0, str(ico), IMAGE_ICON, 64, 64, LR_LOADFROMFILE)
                hicon_small = user32.LoadImageW(0, str(ico), IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
                if hicon_big:
                    user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon_big)
                if hicon_small:
                    user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon_small)
            except Exception:
                try:
                    self.iconbitmap(str(ico))
                except Exception:
                    pass

    def _on_close(self) -> None:
        self._closing = True
        self._video_decoder.close()
        self._player.close()
        shutil.rmtree(self._preview_cache_dir, ignore_errors=True)
        self.destroy()

    def _gold_switch(self, parent: tk.Misc, text: str, variable: tk.BooleanVar) -> ctk.CTkSwitch:
        return ctk.CTkSwitch(
            parent,
            text=text,
            variable=variable,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=C_TEXT,
            progress_color=C_GOLD,
            button_color=("#FFFFFF", "#94A3B8"),
            button_hover_color=("#F1F5F9", "#B0BAC9"),
            fg_color=C_CTRL,
        )

    def _fix_scrollable_repaint(self, sf: ctk.CTkScrollableFrame) -> None:
        """Eliminate Windows Tk Canvas horizontal striping ('sọc sọc') when dragging scrollbar."""
        try:
            canvas = getattr(sf, "_parent_canvas", None)
            scrollbar = getattr(sf, "_scrollbar", None)
            if canvas is None:
                return
            canvas.configure(bd=0, highlightthickness=0)
            repaint_job: list[str | None] = [None]

            def _do_repaint() -> None:
                repaint_job[0] = None
                if self._closing:
                    return
                try:
                    canvas.update_idletasks()
                    if sys.platform == "win32":
                        import ctypes

                        hwnd = canvas.winfo_id()
                        if hwnd:
                            # RDW_INVALIDATE | RDW_ERASE | RDW_ALLCHILDREN | RDW_UPDATENOW
                            ctypes.windll.user32.RedrawWindow(hwnd, None, None, 0x0185)
                except Exception:
                    pass

            def _schedule_repaint() -> None:
                if repaint_job[0] is not None:
                    try:
                        self.after_cancel(repaint_job[0])
                    except Exception:
                        pass
                repaint_job[0] = self.after(30, _do_repaint)

            if scrollbar is not None:
                def _clean_yview(*args: object) -> None:
                    canvas.yview(*args)
                    canvas.update_idletasks()
                    _schedule_repaint()

                scrollbar.configure(command=_clean_yview)
                scrollbar.bind("<ButtonRelease-1>", lambda _e: _do_repaint(), add="+")

            canvas.bind("<Configure>", lambda _e: _schedule_repaint(), add="+")
            sf.bind("<MouseWheel>", lambda _e: _schedule_repaint(), add="+")
        except Exception:
            pass

    def _make_drag_only_slider(self, slider: ctk.CTkSlider) -> None:
        """Require grabbing and dragging the round knob with the mouse (ignores stray clicks on the bar)."""
        try:
            canvas = getattr(slider, "_canvas", None)
            orig_clicked = getattr(slider, "_clicked", None)
            if canvas is None or orig_clicked is None:
                return
            armed = [False]
            moved = [False]
            start_x = [0]

            def _on_press(event: tk.Event) -> str:
                w = max(1, canvas.winfo_width())
                lo = float(slider.cget("from_"))
                hi = float(slider.cget("to"))
                cur = float(slider.get())
                frac = (cur - lo) / max(1e-9, hi - lo)
                knob_x = frac * w
                if abs(event.x - knob_x) <= 24:
                    armed[0] = True
                    moved[0] = False
                    start_x[0] = event.x
                else:
                    armed[0] = False
                    moved[0] = False
                return "break"

            def _on_drag(event: tk.Event) -> str:
                if not armed[0]:
                    return "break"
                if not moved[0] and abs(event.x - start_x[0]) >= 2:
                    moved[0] = True
                if moved[0]:
                    orig_clicked(event)
                return "break"

            def _on_release(_event: tk.Event) -> str:
                armed[0] = False
                moved[0] = False
                return "break"

            canvas.bind("<Button-1>", _on_press)
            canvas.bind("<B1-Motion>", _on_drag)
            canvas.bind("<ButtonRelease-1>", _on_release)
        except Exception:
            pass

    # ------------------------------------------------------------------ UI Build

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # ===== TOP STUDIO HEADER (BLACK + GOLD) =====
        header = ctk.CTkFrame(
            self, height=60, corner_radius=0, fg_color=C_SURFACE, border_width=1, border_color=C_BORDER
        )
        header.grid(row=0, column=0, sticky="ew")
        header.grid_propagate(False)

        brand_wrap = ctk.CTkFrame(header, fg_color="transparent")
        brand_wrap.pack(side=tk.LEFT, padx=14, pady=10)

        png_ico = _asset_path("app_icon.png")
        if png_ico:
            try:
                pil_b = Image.open(png_ico).convert("RGBA")
                self._brand_icon_img = ctk.CTkImage(light_image=pil_b, dark_image=pil_b, size=(30, 30))
                ctk.CTkLabel(brand_wrap, image=self._brand_icon_img, text="").pack(side=tk.LEFT, padx=(0, 8))
            except Exception:
                pass

        ctk.CTkLabel(
            brand_wrap,
            text="PPT2Video Studio",
            font=ctk.CTkFont(family="Segoe UI", size=18, weight="bold"),
            text_color=C_TEXT,
        ).pack(side=tk.LEFT)
        ctk.CTkLabel(
            brand_wrap,
            text=" PRO · 16:9 ",
            font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
            fg_color=C_GOLD_PILL,
            text_color=C_GOLD,
            corner_radius=99,
            padx=8,
            pady=2,
        ).pack(side=tk.LEFT, padx=(8, 0))

        tools = ctk.CTkFrame(header, fg_color="transparent")
        tools.pack(side=tk.RIGHT, padx=14, pady=10)

        self.btn_open_pptx = ctk.CTkButton(
            tools,
            text="📂 Chọn file PPTX",
            width=134,
            height=34,
            fg_color=C_GOLD,
            hover_color=C_GOLD_HOVER,
            text_color=C_GOLD_TEXT,
            text_color_disabled=C_GOLD_DISABLED_TEXT,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._browse_pptx,
        )
        self.btn_open_pptx.pack(side=tk.LEFT, padx=(0, 6))

        ctk.CTkButton(
            tools,
            text="📋 Dán kịch bản",
            width=120,
            height=34,
            fg_color=C_CARD,
            hover_color=C_CARD_HOVER,
            border_width=1,
            border_color=C_BORDER,
            text_color=C_TEXT,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._open_bulk_script_dialog,
        ).pack(side=tk.LEFT, padx=(0, 6))

        for txt, w, cmd in (
            ("📄 Nhập .txt", 88, self._import_script_file),
            ("💾 Xuất .txt", 88, self._export_script_file),
            ("📥 Lưu vào PPTX", 112, self._save_scripts_to_pptx),
        ):
            ctk.CTkButton(
                tools,
                text=txt,
                width=w,
                height=34,
                fg_color=C_CARD,
                hover_color=C_CARD_HOVER,
                border_width=1,
                border_color=C_BORDER,
                text_color=C_TEXT,
                command=cmd,
            ).pack(side=tk.LEFT, padx=(0, 6))

        self.theme_btn = ctk.CTkButton(
            tools,
            text="☀ Sáng",
            width=68,
            height=34,
            fg_color="transparent",
            hover_color=C_CARD_HOVER,
            border_width=1,
            border_color=C_BORDER,
            text_color=C_MUTED,
            command=self._toggle_theme,
        )
        self.theme_btn.pack(side=tk.LEFT, padx=(2, 0))

        # ===== MAIN 3-COLUMN WORKSPACE =====
        workspace = ctk.CTkFrame(self, fg_color="transparent")
        workspace.grid(row=1, column=0, sticky="nsew", padx=10, pady=(10, 6))
        workspace.grid_columnconfigure(0, weight=0, minsize=220)
        workspace.grid_columnconfigure(1, weight=1)
        workspace.grid_columnconfigure(2, weight=0, minsize=388)
        workspace.grid_rowconfigure(0, weight=1)

        # --- LEFT: Slide Filmstrip ---
        left_panel = ctk.CTkFrame(
            workspace, corner_radius=12, fg_color=C_SURFACE, border_width=1, border_color=C_BORDER
        )
        left_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left_panel.grid_rowconfigure(2, weight=1)
        left_panel.grid_columnconfigure(0, weight=1)

        lhdr = ctk.CTkFrame(left_panel, fg_color="transparent")
        lhdr.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 4))
        ctk.CTkLabel(
            lhdr,
            text="DANH SÁCH SLIDE",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=C_MUTED,
        ).pack(side=tk.LEFT)
        self.slide_count_badge = ctk.CTkLabel(
            lhdr,
            text="0/0",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=C_GOLD_PILL,
            text_color=C_GOLD,
            corner_radius=99,
            padx=8,
            pady=2,
        )
        self.slide_count_badge.pack(side=tk.RIGHT)

        lbar = ctk.CTkFrame(left_panel, fg_color="transparent")
        lbar.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 6))
        ctk.CTkButton(
            lbar,
            text="+ Thêm ảnh",
            height=26,
            fg_color=C_GOLD_PILL,
            hover_color=C_CARD_HOVER,
            border_width=1,
            border_color=C_GOLD,
            text_color=C_GOLD_BRIGHT,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._open_add_image_dialog,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        ctk.CTkButton(
            lbar, text="↑", width=26, height=26,
            fg_color=C_CARD, hover_color=C_CARD_HOVER, border_width=1, border_color=C_BORDER, text_color=C_TEXT,
            command=lambda: self._move_current_slide(-1),
        ).pack(side=tk.LEFT, padx=(0, 3))
        ctk.CTkButton(
            lbar, text="↓", width=26, height=26,
            fg_color=C_CARD, hover_color=C_CARD_HOVER, border_width=1, border_color=C_BORDER, text_color=C_TEXT,
            command=lambda: self._move_current_slide(1),
        ).pack(side=tk.LEFT, padx=(0, 3))
        ctk.CTkButton(
            lbar, text="✕", width=26, height=26,
            fg_color=C_CARD, hover_color=C_DANGER, border_width=1, border_color=C_BORDER, text_color=C_MUTED,
            command=self._delete_current_slide,
        ).pack(side=tk.LEFT)

        self.filmstrip = ctk.CTkScrollableFrame(
            left_panel,
            fg_color=C_SURFACE,
            corner_radius=0,
            scrollbar_fg_color=C_SURFACE,
            scrollbar_button_color=C_CTRL,
            scrollbar_button_hover_color=C_CTRL_HOVER,
        )
        self.filmstrip.grid(row=2, column=0, sticky="nsew", padx=4, pady=(0, 6))
        self.filmstrip.grid_columnconfigure(0, weight=1)
        self._fix_scrollable_repaint(self.filmstrip)

        ctk.CTkLabel(
            self.filmstrip,
            text="Chưa có slide.\n\n1. Bấm 'Mở PowerPoint'\nhoặc '+ Thêm ảnh' (PNG/JPG)\n2. Bấm 'Dán kịch bản'\nđể tự khớp từng hình!",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=C_MUTED,
            justify="center",
        ).grid(row=0, column=0, pady=36, padx=8)

        # --- CENTER: 16:9 Preview + Audio/Video Player Bar + Slide Script Editor ---
        center_panel = ctk.CTkFrame(workspace, fg_color="transparent")
        center_panel.grid(row=0, column=1, sticky="nsew", padx=(0, 8))
        center_panel.grid_columnconfigure(0, weight=1)
        center_panel.grid_rowconfigure(0, weight=0)
        center_panel.grid_rowconfigure(1, weight=0)
        center_panel.grid_rowconfigure(2, weight=1)

        # Preview Card (supports both Slide Preview and In-App MP4 Video Player)
        preview_card = ctk.CTkFrame(
            center_panel, corner_radius=12, fg_color=C_SURFACE, border_width=1, border_color=C_BORDER
        )
        preview_card.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        phdr = ctk.CTkFrame(preview_card, fg_color="transparent")
        phdr.pack(fill=tk.X, padx=12, pady=(8, 4))
        self.preview_mode_var = tk.StringVar(value="🖼 Slide")
        self.preview_mode_seg = ctk.CTkSegmentedButton(
            phdr,
            values=["🖼 Slide", "🎬 Xem Video"],
            variable=self.preview_mode_var,
            height=26,
            fg_color=C_CARD,
            selected_color=C_GOLD_DEEP,
            selected_hover_color=C_GOLD_DEEP_HOVER,
            unselected_color=C_CARD,
            unselected_hover_color=C_CARD_HOVER,
            text_color=C_TEXT,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._on_preview_mode_change,
        )
        self.preview_mode_seg.pack(side=tk.LEFT)

        nav_wrap = ctk.CTkFrame(phdr, fg_color="transparent")
        nav_wrap.pack(side=tk.RIGHT)
        ctk.CTkButton(
            nav_wrap, text="◀ Trước", width=68, height=26,
            fg_color=C_CARD, hover_color=C_CARD_HOVER, border_width=1, border_color=C_BORDER, text_color=C_TEXT,
            command=lambda: self._step_slide(-1),
        ).pack(side=tk.LEFT, padx=(0, 4))
        self.slide_index_lbl = ctk.CTkLabel(
            nav_wrap, text="— / —", width=50,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=C_TEXT,
        )
        self.slide_index_lbl.pack(side=tk.LEFT)
        ctk.CTkButton(
            nav_wrap, text="Sau ▶", width=68, height=26,
            fg_color=C_CARD, hover_color=C_CARD_HOVER, border_width=1, border_color=C_BORDER, text_color=C_TEXT,
            command=lambda: self._step_slide(1),
        ).pack(side=tk.LEFT, padx=(4, 0))

        stage_wrap = ctk.CTkFrame(
            preview_card, corner_radius=10, fg_color="#060911", border_width=1, border_color=C_BORDER
        )
        stage_wrap.pack(padx=12, pady=(0, 10))
        self.preview_img_lbl = ctk.CTkLabel(
            stage_wrap,
            text="Chọn file PowerPoint (.pptx) hoặc bấm '+ Thêm ảnh'\nđể xem trước từng slide và xem video ngay trên tool",
            width=480,
            height=270,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color="#94A3B8",
            fg_color="#060911",
            corner_radius=8,
        )
        self.preview_img_lbl.pack(padx=3, pady=3)

        # Embedded Audio Player Card (Play / Pause / Stop / Rewind / Seek)
        player_card = ctk.CTkFrame(
            center_panel, corner_radius=12, fg_color=C_SURFACE, border_width=1, border_color=C_BORDER
        )
        player_card.grid(row=1, column=0, sticky="ew", pady=(0, 8))

        p_top = ctk.CTkFrame(player_card, fg_color="transparent")
        p_top.pack(fill=tk.X, padx=12, pady=(8, 4))
        self.player_title_lbl = ctk.CTkLabel(
            p_top,
            text="🎧 Trình nghe thử (Phát / Dừng / Tua lại)",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=C_MUTED,
        )
        self.player_title_lbl.pack(side=tk.LEFT)
        self.player_time_lbl = ctk.CTkLabel(
            p_top,
            text="00:00 / 00:00",
            font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
            text_color=C_MUTED,
        )
        self.player_time_lbl.pack(side=tk.RIGHT)

        self.seek_slider = ctk.CTkSlider(
            player_card,
            from_=0,
            to=1000,
            height=16,
            progress_color=C_GOLD,
            button_color=C_GOLD,
            button_hover_color=C_GOLD_HOVER,
            command=self._on_seek_slider,
        )
        self.seek_slider.set(0)
        self.seek_slider.pack(fill=tk.X, padx=12, pady=(0, 6))

        p_ctrl = ctk.CTkFrame(player_card, fg_color="transparent")
        p_ctrl.pack(fill=tk.X, padx=12, pady=(0, 8))

        ctk.CTkButton(
            p_ctrl, text="⏮ Từ đầu", width=78, height=28,
            fg_color=C_CARD, hover_color=C_CARD_HOVER, border_width=1, border_color=C_BORDER, text_color=C_TEXT,
            command=self._player_restart,
        ).pack(side=tk.LEFT, padx=(0, 5))
        ctk.CTkButton(
            p_ctrl, text="↺ -5s", width=62, height=28,
            fg_color=C_CARD, hover_color=C_CARD_HOVER, border_width=1, border_color=C_BORDER, text_color=C_TEXT,
            command=lambda: self._player_skip(-5),
        ).pack(side=tk.LEFT, padx=(0, 5))
        self.btn_play_pause = ctk.CTkButton(
            p_ctrl, text="▶ Phát", width=92, height=28,
            fg_color=C_GOLD, hover_color=C_GOLD_HOVER, text_color=C_GOLD_TEXT,
            text_color_disabled=C_GOLD_DISABLED_TEXT,
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._player_toggle,
        )
        self.btn_play_pause.pack(side=tk.LEFT, padx=(0, 5))
        ctk.CTkButton(
            p_ctrl, text="⏹ Dừng", width=74, height=28,
            fg_color=C_CARD, hover_color=C_DANGER, border_width=1, border_color=C_BORDER, text_color=C_TEXT,
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._player_stop,
        ).pack(side=tk.LEFT, padx=(0, 5))
        ctk.CTkButton(
            p_ctrl, text="+5s ↻", width=62, height=28,
            fg_color=C_CARD, hover_color=C_CARD_HOVER, border_width=1, border_color=C_BORDER, text_color=C_TEXT,
            command=lambda: self._player_skip(5),
        ).pack(side=tk.LEFT)

        # Script Editor Card
        script_card = ctk.CTkFrame(
            center_panel, corner_radius=12, fg_color=C_SURFACE, border_width=1, border_color=C_BORDER
        )
        script_card.grid(row=2, column=0, sticky="nsew")
        script_card.grid_columnconfigure(0, weight=1)
        script_card.grid_rowconfigure(1, weight=1)

        shdr = ctk.CTkFrame(script_card, fg_color="transparent")
        shdr.grid(row=0, column=0, sticky="ew", padx=12, pady=(8, 4))
        self.script_header_lbl = ctk.CTkLabel(
            shdr,
            text="KỊCH BẢN LỜI ĐỌC CHO SLIDE",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=C_TEXT,
        )
        self.script_header_lbl.pack(side=tk.LEFT)

        self.script_stats_lbl = ctk.CTkLabel(
            shdr,
            text="0 từ · ~0s",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=C_MUTED,
        )
        self.script_stats_lbl.pack(side=tk.LEFT, padx=(10, 0))

        self.btn_preview_slide = ctk.CTkButton(
            shdr,
            text="🔊 Nghe thử slide này",
            width=152,
            height=28,
            fg_color=C_CARD,
            hover_color=C_CARD_HOVER,
            border_width=1,
            border_color=C_BORDER,
            text_color=C_TEXT,
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._on_preview_current_slide,
        )
        self.btn_preview_slide.pack(side=tk.RIGHT)

        self.script_box = ctk.CTkTextbox(
            script_card,
            corner_radius=8,
            fg_color=C_CARD,
            border_width=1,
            border_color=C_BORDER,
            text_color=C_TEXT,
            font=ctk.CTkFont(family="Segoe UI", size=13),
            wrap="word",
        )
        self.script_box.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 10))
        self.script_box.bind("<KeyRelease>", self._on_script_edited)
        self.script_box._textbox.bind(
            "<<Paste>>", lambda _e: self.after(30, lambda: self._on_script_edited(None))
        )

        # --- RIGHT: Scrollable Pro Control Panel ---
        right_panel = ctk.CTkScrollableFrame(
            workspace,
            fg_color=C_BG,
            corner_radius=0,
            width=372,
            scrollbar_fg_color=C_BG,
            scrollbar_button_color=C_CTRL,
            scrollbar_button_hover_color=C_CTRL_HOVER,
        )
        right_panel.grid(row=0, column=2, sticky="nsew")
        right_panel.grid_columnconfigure(0, weight=1)
        self._fix_scrollable_repaint(right_panel)

        # Card 1: 27 Vietnamese Voices + Audition Button
        voice_card = ctk.CTkFrame(
            right_panel, corner_radius=12, fg_color=C_SURFACE, border_width=1, border_color=C_BORDER
        )
        voice_card.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        ctk.CTkLabel(
            voice_card,
            text="1. GIỌNG ĐỌC TIẾNG VIỆT (27 GIỌNG)",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=C_MUTED,
        ).pack(anchor="w", padx=12, pady=(10, 6))

        self.gender_seg = ctk.CTkSegmentedButton(
            voice_card,
            values=["Tất cả", "Nam", "Nữ"],
            variable=self.gender_var,
            fg_color=C_CARD,
            selected_color=C_GOLD_DEEP,
            selected_hover_color=C_GOLD_DEEP_HOVER,
            unselected_color=C_CARD,
            unselected_hover_color=C_CARD_HOVER,
            text_color=C_TEXT,
            font=ctk.CTkFont(size=12, weight="bold"),
            command=lambda _: self._refresh_voice_list(),
        )
        self.gender_seg.pack(fill=tk.X, padx=12, pady=(0, 6))

        self.voice_menu = ctk.CTkOptionMenu(
            voice_card,
            variable=self.voice_var,
            values=["01. ⭐ Hải Đăng (Nam · Bắc · Tự nhiên (Mặc định)) [VieNeu]"],
            height=32,
            fg_color=C_CARD,
            button_color=C_CTRL,
            button_hover_color=C_CTRL_HOVER,
            text_color=C_TEXT,
            dropdown_fg_color=C_SURFACE,
            dropdown_text_color=C_TEXT,
            dynamic_resizing=False,
        )
        self.voice_menu.pack(fill=tk.X, padx=12, pady=(0, 8))

        self.btn_audition_voice = ctk.CTkButton(
            voice_card,
            text="🔊 Nghe thử giọng người này",
            height=32,
            fg_color=C_CARD,
            hover_color=C_CARD_HOVER,
            border_width=1,
            border_color=C_BORDER,
            text_color=C_TEXT,
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._on_audition_selected_voice,
        )
        self.btn_audition_voice.pack(fill=tk.X, padx=12, pady=(0, 10))

        # Card 2: Speed Slider (exact Image 2 design!) + Target WPM + Auto-clean temp
        speed_card = ctk.CTkFrame(
            right_panel, corner_radius=12, fg_color=C_SURFACE, border_width=1, border_color=C_BORDER
        )
        speed_card.grid(row=1, column=0, sticky="ew", pady=(0, 8))

        s_top = ctk.CTkFrame(speed_card, fg_color="transparent")
        s_top.pack(fill=tk.X, padx=12, pady=(10, 4))
        ctk.CTkLabel(
            s_top,
            text="Tốc độ đọc",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=C_TEXT,
        ).pack(side=tk.LEFT)
        self.speed_badge = ctk.CTkLabel(
            s_top,
            text="0.95x",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            fg_color=C_GOLD_PILL,
            text_color=C_GOLD,
            corner_radius=10,
            padx=10,
            pady=2,
        )
        self.speed_badge.pack(side=tk.RIGHT)

        self.speed_slider = ctk.CTkSlider(
            speed_card,
            from_=0.50,
            to=2.00,
            number_of_steps=30,
            height=18,
            progress_color=C_GOLD,
            button_color=C_GOLD,
            button_hover_color=C_GOLD_HOVER,
            command=self._on_speed_change,
        )
        self.speed_slider.set(0.95)
        self.speed_slider.pack(fill=tk.X, padx=12, pady=(2, 8))
        self._make_drag_only_slider(self.speed_slider)

        ctk.CTkLabel(
            speed_card,
            text="Tốc độ mục tiêu (từ/phút · 0=tắt)",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=C_MUTED,
        ).pack(anchor="w", padx=12, pady=(0, 4))

        wpm_row = ctk.CTkFrame(speed_card, fg_color="transparent")
        wpm_row.pack(fill=tk.X, padx=12, pady=(0, 10))
        ctk.CTkEntry(
            wpm_row,
            textvariable=self.target_wpm_var,
            width=120,
            height=32,
            fg_color=C_CARD,
            border_color=C_BORDER,
            text_color=C_TEXT,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))

        clean_box = ctk.CTkFrame(
            wpm_row, corner_radius=8, fg_color=C_CARD, border_width=1, border_color=C_BORDER, height=32
        )
        clean_box.pack(side=tk.RIGHT)
        ctk.CTkCheckBox(
            clean_box,
            text="Tự dọn file tạm",
            variable=self.auto_clean_var,
            fg_color=C_GOLD,
            hover_color=C_GOLD_HOVER,
            checkmark_color=C_GOLD_TEXT,
            text_color=C_TEXT,
            font=ctk.CTkFont(size=11, weight="bold"),
        ).pack(padx=10, pady=4)

        # Card 3: Video 16:9 & ToonCraft Running Captions
        opt_card = ctk.CTkFrame(
            right_panel, corner_radius=12, fg_color=C_SURFACE, border_width=1, border_color=C_BORDER
        )
        opt_card.grid(row=2, column=0, sticky="ew", pady=(0, 8))

        ctk.CTkLabel(
            opt_card,
            text="2. KHUNG HÌNH 16:9 & CHỮ CHẠY TOONCRAFT",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=C_MUTED,
        ).pack(anchor="w", padx=12, pady=(10, 6))

        ctk.CTkOptionMenu(
            opt_card,
            variable=self.aspect_var,
            values=list(ASPECT_PRESETS.keys()),
            height=30,
            fg_color=C_CARD,
            button_color=C_CTRL,
            button_hover_color=C_CTRL_HOVER,
            text_color=C_TEXT,
            dropdown_fg_color=C_SURFACE,
            dropdown_text_color=C_TEXT,
        ).pack(fill=tk.X, padx=12, pady=(0, 6))

        ctk.CTkLabel(opt_card, text="Kiểu dòng chữ chạy in lên video:", font=ctk.CTkFont(size=11), text_color=C_MUTED).pack(
            anchor="w", padx=12, pady=(2, 2)
        )
        ctk.CTkOptionMenu(
            opt_card,
            variable=self.caption_var,
            values=list(CAPTION_PRESETS.keys()),
            height=30,
            fg_color=C_CARD,
            button_color=C_CTRL,
            button_hover_color=C_CTRL_HOVER,
            text_color=C_TEXT,
            dropdown_fg_color=C_SURFACE,
            dropdown_text_color=C_TEXT,
        ).pack(fill=tk.X, padx=12, pady=(0, 6))

        ctk.CTkLabel(
            opt_card,
            text="Ngôn ngữ chữ chạy (giọng đọc vẫn tiếng Việt):",
            font=ctk.CTkFont(size=11),
            text_color=C_MUTED,
        ).pack(anchor="w", padx=12, pady=(2, 2))
        ctk.CTkOptionMenu(
            opt_card,
            variable=self.caption_lang_var,
            values=list(CAPTION_LANG_PRESETS.keys()),
            height=30,
            fg_color=C_CARD,
            button_color=C_CTRL,
            button_hover_color=C_CTRL_HOVER,
            text_color=C_TEXT,
            dropdown_fg_color=C_SURFACE,
            dropdown_text_color=C_TEXT,
        ).pack(fill=tk.X, padx=12, pady=(0, 6))

        cc_row = ctk.CTkFrame(opt_card, fg_color="transparent")
        cc_row.pack(fill=tk.X, padx=12, pady=(0, 8))
        ctk.CTkLabel(cc_row, text="Màu nhấn:", font=ctk.CTkFont(size=11), text_color=C_MUTED).pack(side=tk.LEFT, padx=(0, 6))
        ctk.CTkOptionMenu(
            cc_row,
            variable=self.caption_color_var,
            values=list(CAPTION_COLORS.keys()),
            height=28,
            fg_color=C_CARD,
            button_color=C_CTRL,
            button_hover_color=C_CTRL_HOVER,
            text_color=C_TEXT,
            dropdown_fg_color=C_SURFACE,
            dropdown_text_color=C_TEXT,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        ctk.CTkLabel(opt_card, text="Hiệu ứng chuyển cảnh mượt (kiểu PowerPoint):", font=ctk.CTkFont(size=11), text_color=C_MUTED).pack(
            anchor="w", padx=12, pady=(2, 2)
        )
        tr_row = ctk.CTkFrame(opt_card, fg_color="transparent")
        tr_row.pack(fill=tk.X, padx=12, pady=(0, 8))
        ctk.CTkOptionMenu(
            tr_row,
            variable=self.transition_var,
            values=list(TRANSITION_PRESETS.keys()),
            height=28,
            fg_color=C_CARD,
            button_color=C_CTRL,
            button_hover_color=C_CTRL_HOVER,
            text_color=C_TEXT,
            dropdown_fg_color=C_SURFACE,
            dropdown_text_color=C_TEXT,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        ctk.CTkEntry(
            tr_row,
            textvariable=self.transition_dur_var,
            width=42,
            height=28,
            fg_color=C_CARD,
            border_color=C_BORDER,
            text_color=C_TEXT,
        ).pack(side=tk.LEFT)
        ctk.CTkLabel(tr_row, text="s", font=ctk.CTkFont(size=11), text_color=C_MUTED).pack(side=tk.LEFT, padx=(3, 0))

        grow = ctk.CTkFrame(opt_card, fg_color="transparent")
        grow.pack(fill=tk.X, padx=12, pady=(0, 8))
        ctk.CTkLabel(grow, text="Nghỉ sau slide (s):", font=ctk.CTkFont(size=11), text_color=C_TEXT).pack(side=tk.LEFT)
        ctk.CTkEntry(grow, textvariable=self.gap_var, width=48, height=26, fg_color=C_CARD, border_color=C_BORDER, text_color=C_TEXT).pack(side=tk.LEFT, padx=(4, 12))
        ctk.CTkLabel(grow, text="Slide trống (s):", font=ctk.CTkFont(size=11), text_color=C_TEXT).pack(side=tk.LEFT)
        ctk.CTkEntry(grow, textvariable=self.duration_var, width=46, height=26, fg_color=C_CARD, border_color=C_BORDER, text_color=C_TEXT).pack(side=tk.LEFT, padx=(4, 0))

        self._gold_switch(opt_card, "Đọc từ tiếng Anh tự nhiên kiểu người Việt", self.english_phonetics_var).pack(anchor="w", padx=12, pady=(0, 4))
        self._gold_switch(opt_card, "Hộp nền tối dưới chữ chạy", self.caption_bg_var).pack(anchor="w", padx=12, pady=(0, 4))
        self._gold_switch(opt_card, "Xuất thêm file phụ đề rời (.srt)", self.srt_var).pack(anchor="w", padx=12, pady=(0, 4))
        self._gold_switch(opt_card, "Giữ hiệu ứng / video nhúng PPT", self.anim_var).pack(anchor="w", padx=12, pady=(0, 4))
        self._gold_switch(opt_card, "Tăng tốc CPU VieNeu (int8)", self.fast_cpu_var).pack(anchor="w", padx=12, pady=(0, 10))

        # Card 4: ToonCraft Pro Post-Processing (BGM Auto-Ducking, Loudnorm, Logo, Intro/Outro)
        post_card = ctk.CTkFrame(
            right_panel, corner_radius=12, fg_color=C_SURFACE, border_width=1, border_color=C_BORDER
        )
        post_card.grid(row=3, column=0, sticky="ew", pady=(0, 8))

        ctk.CTkLabel(
            post_card,
            text="3. HẬU KỲ PRO (NHẠC NỀN · LOGO · INTRO/OUTRO)",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=C_MUTED,
        ).pack(anchor="w", padx=12, pady=(10, 6))

        # BGM picker + volume slider
        self._add_file_row(post_card, "Nhạc nền:", self.bgm_var, self._browse_bgm)
        bv_row = ctk.CTkFrame(post_card, fg_color="transparent")
        bv_row.pack(fill=tk.X, padx=12, pady=(2, 4))
        ctk.CTkLabel(bv_row, text="Âm lượng nhạc nền:", font=ctk.CTkFont(size=11), text_color=C_MUTED).pack(side=tk.LEFT)
        self.bgm_vol_lbl = ctk.CTkLabel(bv_row, text="16%", font=ctk.CTkFont(size=11, weight="bold"), text_color=C_GOLD)
        self.bgm_vol_lbl.pack(side=tk.RIGHT)
        self.bgm_slider = ctk.CTkSlider(
            post_card, from_=0.04, to=0.45, number_of_steps=41, height=14,
            progress_color=C_GOLD, button_color=C_GOLD, button_hover_color=C_GOLD_HOVER,
            command=self._on_bgm_vol_change,
        )
        self.bgm_slider.set(0.16)
        self.bgm_slider.pack(fill=tk.X, padx=12, pady=(0, 6))
        self._make_drag_only_slider(self.bgm_slider)

        self._gold_switch(post_card, "Auto-Ducking (tự hạ nhạc khi thuyết trình)", self.ducking_var).pack(anchor="w", padx=12, pady=(0, 4))
        self._gold_switch(post_card, "Chuẩn hóa âm lượng Loudnorm (-14 LUFS)", self.loudnorm_var).pack(anchor="w", padx=12, pady=(0, 8))

        # Logo watermark
        self._add_file_row(post_card, "Logo PNG:", self.logo_var, self._browse_logo)
        lpos = ctk.CTkFrame(post_card, fg_color="transparent")
        lpos.pack(fill=tk.X, padx=12, pady=(0, 6))
        ctk.CTkLabel(lpos, text="Vị trí logo:", font=ctk.CTkFont(size=11), text_color=C_MUTED).pack(side=tk.LEFT, padx=(0, 6))
        ctk.CTkOptionMenu(
            lpos,
            variable=self.logo_pos_var,
            values=list(LOGO_POS_PRESETS.keys()),
            height=26,
            fg_color=C_CARD,
            button_color=C_CTRL,
            button_hover_color=C_CTRL_HOVER,
            text_color=C_TEXT,
            dropdown_fg_color=C_SURFACE,
            dropdown_text_color=C_TEXT,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Intro & Outro
        self._add_file_row(post_card, "Intro MP4:", self.intro_var, lambda: self._browse_video_clip(self.intro_var, "Chọn video Intro"))
        self._add_file_row(post_card, "Outro MP4:", self.outro_var, lambda: self._browse_video_clip(self.outro_var, "Chọn video Outro"))
        ctk.CTkFrame(post_card, height=4, fg_color="transparent").pack()

        # Card 5: Export Video MP4
        export_card = ctk.CTkFrame(
            right_panel, corner_radius=12, fg_color=C_SURFACE, border_width=1, border_color=C_BORDER
        )
        export_card.grid(row=4, column=0, sticky="ew", pady=(0, 10))

        ctk.CTkLabel(
            export_card,
            text="4. XUẤT VIDEO MP4",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=C_MUTED,
        ).pack(anchor="w", padx=12, pady=(10, 6))

        out_row = ctk.CTkFrame(export_card, fg_color="transparent")
        out_row.pack(fill=tk.X, padx=12, pady=(0, 8))
        ctk.CTkEntry(
            out_row, textvariable=self.output_var, placeholder_text="Đường dẫn lưu file .mp4...",
            height=30, fg_color=C_CARD, border_color=C_BORDER, text_color=C_TEXT,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        ctk.CTkButton(
            out_row, text="...", width=34, height=30, fg_color=C_CARD, hover_color=C_CARD_HOVER,
            border_width=1, border_color=C_BORDER, text_color=C_TEXT, command=self._browse_output
        ).pack(side=tk.LEFT)

        self.btn_export = ctk.CTkButton(
            export_card,
            text="▶   XUẤT VIDEO MP4 (16:9)",
            height=46,
            corner_radius=10,
            fg_color=C_GOLD,
            hover_color=C_GOLD_HOVER,
            text_color=C_GOLD_TEXT,
            text_color_disabled=C_GOLD_DISABLED_TEXT,
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            command=self._on_convert,
        )
        self.btn_export.pack(fill=tk.X, padx=12, pady=(0, 8))

        self.progress_bar = ctk.CTkProgressBar(export_card, height=10, corner_radius=5, progress_color=C_GOLD)
        self.progress_bar.set(0)
        self.progress_bar.pack(fill=tk.X, padx=12, pady=(0, 4))

        self.progress_lbl = ctk.CTkLabel(
            export_card, text="Sẵn sàng", font=ctk.CTkFont(size=11), text_color=C_MUTED
        )
        self.progress_lbl.pack(anchor="w", padx=12, pady=(0, 8))

        done_row = ctk.CTkFrame(export_card, fg_color="transparent")
        done_row.pack(fill=tk.X, padx=12, pady=(0, 12))
        self.btn_play_video = ctk.CTkButton(
            done_row, text="🎬 Xem trên tool", height=32, state="disabled",
            fg_color=C_GOLD_PILL, hover_color=C_CARD_HOVER, border_width=1, border_color=C_GOLD,
            text_color=C_GOLD_BRIGHT,
            font=ctk.CTkFont(weight="bold"),
            command=self._preview_output_video_in_tool,
        )
        self.btn_play_video.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        self.btn_open_external = ctk.CTkButton(
            done_row, text="↗ Ngoài", width=68, height=32, state="disabled",
            fg_color=C_CARD, hover_color=C_CARD_HOVER, border_width=1, border_color=C_BORDER, text_color=C_TEXT,
            command=self._open_output_video,
        )
        self.btn_open_external.pack(side=tk.LEFT, padx=(0, 5))
        self.btn_open_folder = ctk.CTkButton(
            done_row, text="📂 Thư mục", width=86, height=32, state="disabled",
            fg_color=C_CARD, hover_color=C_CARD_HOVER, border_width=1, border_color=C_BORDER, text_color=C_TEXT,
            command=self._open_output_folder,
        )
        self.btn_open_folder.pack(side=tk.LEFT)

        # ===== BOTTOM COMPACT LOG BAR =====
        log_wrap = ctk.CTkFrame(
            self, corner_radius=10, fg_color=C_SURFACE, border_width=1, border_color=C_BORDER
        )
        log_wrap.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 8))
        self.log_box = ctk.CTkTextbox(
            log_wrap, height=60, fg_color="transparent", text_color=C_MUTED,
            font=ctk.CTkFont(family="Consolas", size=11), state="disabled"
        )
        self.log_box.pack(fill=tk.X, padx=8, pady=4)
        self._log('Sẵn sàng! PPT2Video Studio Pro · 16:9 · Chữ chạy ToonCraft · Loudnorm -14 LUFS · Giọng "Hải Đăng".')

    def _add_file_row(self, parent: tk.Misc, label: str, var: tk.StringVar, cmd: object) -> None:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill=tk.X, padx=12, pady=(0, 5))
        ctk.CTkLabel(row, text=label, width=68, anchor="w", font=ctk.CTkFont(size=11), text_color=C_MUTED).pack(side=tk.LEFT)
        ctk.CTkEntry(
            row, textvariable=var, placeholder_text="Tùy chọn...", height=26,
            fg_color=C_CARD, border_color=C_BORDER, text_color=C_TEXT,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        ctk.CTkButton(
            row, text="...", width=28, height=26, fg_color=C_CARD, hover_color=C_CARD_HOVER,
            border_width=1, border_color=C_BORDER, text_color=C_TEXT, command=cmd,  # type: ignore[arg-type]
        ).pack(side=tk.LEFT, padx=(0, 3))
        ctk.CTkButton(
            row, text="✕", width=26, height=26, fg_color="transparent", hover_color=C_CARD_HOVER,
            text_color=C_MUTED, command=lambda v=var: v.set(""),
        ).pack(side=tk.LEFT)

    # ------------------------------------------------------------------ Player controls (Audio + Embedded Video)

    def _display_rgb_frame(self, rgb_bytes: bytes | None) -> None:
        if not rgb_bytes or self._preview_mode != "video":
            return
        try:
            pil_img = Image.frombytes(
                "RGB", (self._video_decoder.width, self._video_decoder.height), rgb_bytes
            )
            self._video_frame_img = ctk.CTkImage(
                light_image=pil_img, dark_image=pil_img, size=(480, 270)
            )
            self.preview_img_lbl.configure(image=self._video_frame_img, text="")
        except Exception:
            pass

    def _poll_player(self) -> None:
        if self._closing:
            return
        dur = self._player.duration_ms
        playing = False
        if dur > 0:
            pos = self._player.position_ms()
            playing = self._player.is_playing()
            if not self._seeking_drag:
                self.seek_slider.set(min(1000, int(pos * 1000 / max(1, dur))))
            self.player_time_lbl.configure(text=f"{_fmt_mmss(pos)} / {_fmt_mmss(dur)}")
            self.btn_play_pause.configure(text="⏸ Tạm dừng" if playing else "▶ Phát")

            if self._preview_mode == "video":
                if playing:
                    if not self._video_decoder.is_stream_active() and pos < max(0, dur - 150):
                        self._video_decoder.start_stream(pos)
                    frame = self._video_decoder.pop_frame_for_ms(pos)
                    if frame is not None:
                        self._display_rgb_frame(frame)
                elif self._video_decoder.is_stream_active():
                    self._video_decoder.stop_stream()

        interval = 40 if (self._preview_mode == "video" and playing) else 150
        self.after(interval, self._poll_player)

    def _on_preview_mode_change(self, val: str) -> None:
        if "Video" in val:
            target = self._last_output_video
            if not target or not target.is_file():
                out_txt = self.output_var.get().strip()
                if out_txt and Path(out_txt).is_file():
                    target = Path(out_txt)
            if not target or not target.is_file():
                picked = filedialog.askopenfilename(
                    title="Chọn file video MP4 để xem trực tiếp trên tool",
                    filetypes=[("Video MP4", "*.mp4;*.mov;*.mkv"), ("All files", "*.*")],
                )
                if not picked:
                    self.preview_mode_var.set("🖼 Slide")
                    self._preview_mode = "slide"
                    return
                target = Path(picked)
                self._last_output_video = target
            self._load_video_in_tool(target, autoplay=True)
        else:
            self._switch_to_slide_preview()

    def _switch_to_slide_preview(self) -> None:
        if self._preview_mode == "video":
            self._video_decoder.stop_stream()
            self._player.stop()
        self._preview_mode = "slide"
        if self.preview_mode_var.get() != "🖼 Slide":
            self.preview_mode_var.set("🖼 Slide")
        if 0 <= self._current_slide_idx < len(self._slide_images):
            self._render_current_slide_image()
        else:
            self.preview_img_lbl.configure(
                image=None,
                text="Chọn file PowerPoint (.pptx) hoặc bấm '+ Thêm ảnh'\nđể xem trước từng slide và xem video ngay trên tool",
            )

    def _load_video_in_tool(self, video_path: Path, autoplay: bool = True) -> None:
        self._video_decoder.stop_stream()
        self._player.stop()
        self._preview_mode = "video"
        self.preview_mode_var.set("🎬 Xem Video")
        self.player_title_lbl.configure(text=f"🎬 Đang chuẩn bị phát video: {video_path.name}...")
        self.preview_img_lbl.configure(image=None, text=f"Đang tải video xem trước...\n{video_path.name}")

        def _worker() -> None:
            try:
                wav_path, dur_ms, poster = self._video_decoder.load(video_path, self._preview_cache_dir)

                def _ready() -> None:
                    if self._closing or self._preview_mode != "video":
                        return
                    try:
                        # IMPORTANT: Windows MCI is thread-affine — always load() on main UI thread!
                        mci_dur = self._player.load(wav_path)
                        final_dur = mci_dur if mci_dur > 0 else dur_ms
                    except Exception as mci_exc:
                        err_txt = str(mci_exc)
                        self._log(f"Lỗi phát âm thanh video trên tool: {err_txt}")
                        self.preview_img_lbl.configure(
                            image=None, text=f"Không mở được âm thanh video:\n{err_txt}"
                        )
                        return

                    if poster is not None:
                        self._display_rgb_frame(poster)
                    else:
                        self.preview_img_lbl.configure(
                            image=None, text=f"🎬 {video_path.name}\nBấm '▶ Phát' để xem video"
                        )
                    self.seek_slider.set(0)
                    self.player_title_lbl.configure(text=f"🎬 Video trên tool: {video_path.name}")
                    self.player_time_lbl.configure(text=f"00:00 / {_fmt_mmss(final_dur)}")
                    self.btn_play_video.configure(state="normal")
                    self.btn_open_external.configure(state="normal")
                    self.btn_open_folder.configure(state="normal")
                    if autoplay:
                        self._video_decoder.start_stream(0)
                        self._player.play()
                        self.btn_play_pause.configure(text="⏸ Tạm dừng")
                    else:
                        self.btn_play_pause.configure(text="▶ Phát")

                self.after(0, _ready)
            except Exception as exc:
                err_msg = str(exc)
                self._log(f"Không phát được video trên tool: {err_msg}")
                self.after(
                    0,
                    lambda m=err_msg: self.preview_img_lbl.configure(
                        image=None, text=f"Lỗi tải video:\n{m}"
                    ),
                )

        threading.Thread(target=_worker, daemon=True).start()

    def _preview_output_video_in_tool(self) -> None:
        target = self._last_output_video or (
            Path(self.output_var.get().strip()) if self.output_var.get().strip() else None
        )
        if target and target.is_file():
            self._load_video_in_tool(target, autoplay=True)

    def _load_and_play_preview(self, path: Path, title: str) -> None:
        def _start_on_main() -> None:
            if self._closing:
                return
            try:
                self._video_decoder.stop_stream()
                if self._preview_mode == "video":
                    self._switch_to_slide_preview()
                # IMPORTANT: Windows MCI is thread-affine — load & play on main UI thread!
                dur = self._player.load(path)
                self._player.play()
                self.player_title_lbl.configure(text=f"🎧 Đang phát: {title}")
                self.player_time_lbl.configure(text=f"00:00 / {_fmt_mmss(dur)}")
                self.btn_play_pause.configure(text="⏸ Tạm dừng")
            except Exception as exc:
                self._log(f"Không phát được trong app, đang mở trình phát mặc định: {exc}")
                _open_path(path)

        self.after(0, _start_on_main)

    def _player_toggle(self) -> None:
        if not self._player.loaded_path:
            if self._preview_mode == "video" and self._last_output_video and self._last_output_video.is_file():
                self._load_video_in_tool(self._last_output_video, autoplay=True)
                return
            self._on_audition_selected_voice()
            return
        if self._player.is_playing():
            self._player.pause()
            if self._preview_mode == "video":
                self._video_decoder.stop_stream()
            self.btn_play_pause.configure(text="▶ Phát")
        else:
            pos = self._player.position_ms()
            if self._player.duration_ms > 0 and pos >= self._player.duration_ms - 150:
                pos = 0
                self._player.seek_ms(0)
            if self._preview_mode == "video":
                self._video_decoder.start_stream(pos)
            self._player.play()
            self.btn_play_pause.configure(text="⏸ Tạm dừng")

    def _player_stop(self) -> None:
        self._video_decoder.stop_stream()
        self._player.stop()
        self.seek_slider.set(0)
        self.btn_play_pause.configure(text="▶ Phát")
        self.player_time_lbl.configure(text=f"00:00 / {_fmt_mmss(self._player.duration_ms)}")
        if self._preview_mode == "video" and self._video_decoder.video_path:
            poster = self._video_decoder.grab_frame_rgb(0.0)
            self._display_rgb_frame(poster)

    def _player_restart(self) -> None:
        if not self._player.loaded_path:
            return
        self._player.seek_ms(0)
        if self._preview_mode == "video":
            self._video_decoder.start_stream(0)
        self._player.play()
        self.btn_play_pause.configure(text="⏸ Tạm dừng")

    def _player_skip(self, delta_sec: float) -> None:
        if not self._player.loaded_path:
            return
        was_playing = self._player.is_playing()
        pos = self._player.skip_seconds(delta_sec)
        dur = max(1, self._player.duration_ms)
        self.seek_slider.set(min(1000, int(pos * 1000 / dur)))
        self.player_time_lbl.configure(text=f"{_fmt_mmss(pos)} / {_fmt_mmss(dur)}")
        if self._preview_mode == "video":
            if was_playing:
                self._video_decoder.start_stream(pos)
            else:
                frame = self._video_decoder.grab_frame_rgb(pos / 1000.0)
                self._display_rgb_frame(frame)

    def _on_seek_slider(self, value: float) -> None:
        dur = self._player.duration_ms
        if dur <= 0:
            return
        self._seeking_drag = True
        was_playing = self._player.is_playing()
        target_ms = int(round((value / 1000.0) * dur))
        self._player.seek_ms(target_ms)
        self.player_time_lbl.configure(text=f"{_fmt_mmss(target_ms)} / {_fmt_mmss(dur)}")
        if self._preview_mode == "video":
            now = time.monotonic()
            if was_playing:
                if now - self._last_scrub_ts > 0.14:
                    self._last_scrub_ts = now
                    self._video_decoder.start_stream(target_ms)
            elif now - self._last_scrub_ts > 0.12:
                self._last_scrub_ts = now
                frame = self._video_decoder.grab_frame_rgb(target_ms / 1000.0)
                self._display_rgb_frame(frame)
        self._seeking_drag = False

    # ------------------------------------------------------------------ Helpers

    def _toggle_theme(self) -> None:
        if ctk.get_appearance_mode().lower() == "dark":
            ctk.set_appearance_mode("light")
            self.theme_btn.configure(text="🌙 Tối")
        else:
            ctk.set_appearance_mode("dark")
            self.theme_btn.configure(text="☀ Sáng")

    def _on_speed_change(self, val: float) -> None:
        self.speed_val = round(float(val) * 20) / 20.0
        self.speed_badge.configure(text=f"{self.speed_val:.2f}x")
        if 0 <= self._current_slide_idx < len(self._scripts):
            self._update_script_stats(self._scripts[self._current_slide_idx])
            self._refresh_all_slide_badges()

    def _on_bgm_vol_change(self, val: float) -> None:
        self.bgm_vol_val = round(float(val), 2)
        self.bgm_vol_lbl.configure(text=f"{int(round(self.bgm_vol_val * 100))}%")

    def _get_target_wpm(self) -> int:
        try:
            return max(0, int(self.target_wpm_var.get().strip() or "0"))
        except ValueError:
            return 0

    def _refresh_voice_list(self) -> None:
        g = self.gender_var.get()
        gender_arg = None if g == "Tất cả" else g
        self._voices = filter_voices(gender=gender_arg)
        labels = [v.label for v in self._voices]
        self.voice_menu.configure(values=labels)
        if labels:
            self.voice_var.set(labels[0])

    def _selected_voice(self) -> VoicePreset:
        current = self.voice_var.get()
        for v in self._voices:
            if v.label == current:
                return v
        return self._voices[0] if self._voices else VIETNAMESE_VOICES[0]

    def _log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] {msg}\n"

        def _append() -> None:
            self.log_box.configure(state="normal")
            self.log_box.insert("end", line)
            self.log_box.see("end")
            self.log_box.configure(state="disabled")

        self.after(0, _append)

    def _set_progress(self, cur: int, tot: int, msg: str) -> None:
        ratio = max(0.0, min(1.0, cur / max(tot, 1)))
        pct = int(round(ratio * 100))

        def _upd() -> None:
            self.progress_bar.set(ratio)
            self.progress_lbl.configure(text=f"{pct}% · {msg}")

        self.after(0, _upd)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"

        def _upd() -> None:
            self.btn_export.configure(state=state)
            self.btn_open_pptx.configure(state=state)
            self.btn_preview_slide.configure(state=state)
            self.btn_audition_voice.configure(state=state)

        self.after(0, _upd)

    # ------------------------------------------------------------------ File Pickers

    def _browse_pptx(self) -> None:
        if self._busy:
            return
        path = filedialog.askopenfilename(
            title="Chọn file PowerPoint (.pptx)",
            filetypes=[("PowerPoint", "*.pptx"), ("All files", "*.*")],
        )
        if not path:
            return
        self.pptx_var.set(path)
        self.output_var.set(str(Path(path).with_suffix(".mp4")))
        self._load_slides(path)

    def _browse_output(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Lưu video MP4",
            defaultextension=".mp4",
            filetypes=[("MP4 Video", "*.mp4")],
        )
        if path:
            self.output_var.set(path)

    def _browse_bgm(self) -> None:
        path = filedialog.askopenfilename(
            title="Chọn nhạc nền (MP3 / WAV)",
            filetypes=[("Audio", "*.mp3;*.wav;*.m4a;*.aac"), ("All files", "*.*")],
        )
        if path:
            self.bgm_var.set(path)

    def _browse_logo(self) -> None:
        path = filedialog.askopenfilename(
            title="Chọn Logo thương hiệu (PNG / JPG)",
            filetypes=[("Image", "*.png;*.jpg;*.jpeg;*.webp"), ("All files", "*.*")],
        )
        if path:
            self.logo_var.set(path)

    def _browse_video_clip(self, var: tk.StringVar, title: str) -> None:
        path = filedialog.askopenfilename(
            title=title,
            filetypes=[("MP4 Video", "*.mp4;*.mov;*.mkv"), ("All files", "*.*")],
        )
        if path:
            var.set(path)

    # ------------------------------------------------------------------ Slides

    def _load_slides(self, pptx_str: str) -> None:
        self._set_busy(True)
        self._set_progress(1, 3, "Đang xuất hình ảnh từng slide từ PowerPoint...")
        self._log(f"Đang tải slide & ghi chú từ: {pptx_str}")

        def _worker() -> None:
            try:
                notes = extract_notes(pptx_str)
                sub_dir = self._preview_cache_dir / f"deck_{abs(hash(pptx_str)) % 100000}"
                if sub_dir.exists():
                    shutil.rmtree(sub_dir, ignore_errors=True)
                sub_dir.mkdir(parents=True, exist_ok=True)
                images = export_slides(pptx_str, sub_dir)
                scripts = [n.notes for n in notes]
                self.after(0, lambda: self._populate_filmstrip(images, scripts))
                self._set_progress(3, 3, f"Đã tải xong {len(images)} slide!")
                self._log(f"Đã tải {len(images)} slide. Bấm 'Dán kịch bản' để khớp lời đọc 1-1 với từng ảnh.")
            except Exception as exc:
                err_msg = str(exc)
                self._log(f"LỖI tải slide: {err_msg}")
                self._set_progress(0, 1, "Lỗi tải slide")
                self.after(0, lambda m=err_msg: messagebox.showerror("Lỗi tải slide", m))
            finally:
                self._set_busy(False)

        threading.Thread(target=_worker, daemon=True).start()

    def _populate_filmstrip(self, images: list[Path], scripts: list[str], select_idx: int = 0) -> None:
        self._slide_images = list(images)
        self._scripts = list(scripts)
        self._current_slide_idx = -1
        self._slide_cards.clear()
        self._thumb_refs.clear()

        for child in self.filmstrip.winfo_children():
            child.destroy()

        if not self._slide_images:
            ctk.CTkLabel(
                self.filmstrip,
                text="Chưa có slide.\n\n1. Bấm 'Mở PowerPoint'\nhoặc '+ Thêm ảnh' (PNG/JPG)\n2. Bấm 'Dán kịch bản'\nđể tự khớp từng hình!",
                font=ctk.CTkFont(family="Segoe UI", size=12),
                text_color=C_MUTED,
                justify="center",
            ).grid(row=0, column=0, pady=36, padx=8)
            self.slide_index_lbl.configure(text="— / —")
            self.slide_count_badge.configure(text="0/0")
            self.script_header_lbl.configure(text="KỊCH BẢN LỜI ĐỌC CHO SLIDE")
            self.script_box.delete("1.0", "end")
            self._update_script_stats("")
            self._switch_to_slide_preview()
            return

        for i, img_path in enumerate(self._slide_images):
            card = ctk.CTkFrame(
                self.filmstrip,
                corner_radius=8,
                fg_color=C_CARD,
                border_width=2,
                border_color=C_BORDER,
                cursor="hand2",
            )
            card.grid(row=i, column=0, sticky="ew", pady=(0, 6), padx=2)
            card.grid_columnconfigure(1, weight=1)

            try:
                pil_thumb = _make_letterboxed_image(img_path, 72, 40)
                ctk_thumb = ctk.CTkImage(light_image=pil_thumb, dark_image=pil_thumb, size=(72, 40))
                self._thumb_refs.append(ctk_thumb)
                thumb_lbl = ctk.CTkLabel(card, image=ctk_thumb, text="")
            except Exception:
                thumb_lbl = ctk.CTkLabel(card, text=f"#{i + 1}", width=72, height=40, text_color=C_TEXT)
            thumb_lbl.grid(row=0, column=0, rowspan=2, padx=(6, 8), pady=6)

            title_lbl = ctk.CTkLabel(
                card,
                text=f"Slide {i + 1:02d}",
                font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
                text_color=C_TEXT,
                anchor="w",
            )
            title_lbl.grid(row=0, column=1, sticky="ew", padx=(0, 6), pady=(6, 0))

            status_lbl = ctk.CTkLabel(
                card,
                text="",
                font=ctk.CTkFont(family="Segoe UI", size=10),
                anchor="w",
            )
            status_lbl.grid(row=1, column=1, sticky="ew", padx=(0, 6), pady=(0, 6))

            for widget in (card, thumb_lbl, title_lbl, status_lbl):
                widget.bind("<Button-1>", lambda _e, idx=i: self._select_slide(idx))

            self._slide_cards.append((card, status_lbl))

        self._refresh_all_slide_badges()
        target_idx = max(0, min(len(self._slide_images) - 1, select_idx))
        self._select_slide(target_idx)

    def _open_add_image_dialog(self) -> None:
        if self._busy:
            return
        self._save_current_script_from_box()

        total = len(self._slide_images)
        default_pos = (self._current_slide_idx + 2) if self._current_slide_idx >= 0 else 1

        win = ctk.CTkToplevel(self)
        win.title("Thêm ảnh vào Slide & Kịch bản")
        win.geometry("620x520")
        win.configure(fg_color=C_BG)
        win.transient(self)
        win.grab_set()

        selected_files: list[Path] = []
        mode_var = tk.StringVar(value="Chèn thêm slide mới")
        pos_var = tk.StringVar(value=str(default_pos))
        files_lbl_var = tk.StringVar(value="Chưa chọn ảnh nào (hỗ trợ PNG, JPG, JPEG, WEBP, BMP...)")

        ctk.CTkLabel(
            win,
            text="1. Chọn 1 hoặc nhiều file ảnh để đưa vào video:",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=C_TEXT,
        ).pack(anchor="w", padx=16, pady=(14, 6))

        pick_row = ctk.CTkFrame(win, fg_color="transparent")
        pick_row.pack(fill=tk.X, padx=16, pady=(0, 8))

        def _pick_images() -> None:
            paths = filedialog.askopenfilenames(
                parent=win,
                title="Chọn file ảnh (PNG, JPG, WEBP...)",
                filetypes=[
                    ("Tất cả file ảnh", "*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.tif;*.tiff"),
                    ("PNG", "*.png"),
                    ("JPG / JPEG", "*.jpg;*.jpeg"),
                    ("All files", "*.*"),
                ],
            )
            if not paths:
                return
            selected_files.clear()
            selected_files.extend(Path(p) for p in paths)
            if len(selected_files) == 1:
                files_lbl_var.set(f"✓ Đã chọn 1 ảnh: {selected_files[0].name}")
            else:
                names = ", ".join(p.name for p in selected_files[:3])
                extra = f" (+{len(selected_files) - 3} ảnh nữa)" if len(selected_files) > 3 else ""
                files_lbl_var.set(f"✓ Đã chọn {len(selected_files)} ảnh: {names}{extra}")

        ctk.CTkButton(
            pick_row,
            text="📁 Chọn file ảnh...",
            width=150,
            height=32,
            fg_color=C_GOLD,
            hover_color=C_GOLD_HOVER,
            text_color=C_GOLD_TEXT,
            font=ctk.CTkFont(weight="bold"),
            command=_pick_images,
        ).pack(side=tk.LEFT, padx=(0, 10))
        ctk.CTkLabel(
            pick_row,
            textvariable=files_lbl_var,
            font=ctk.CTkFont(size=11),
            text_color=C_MUTED,
            anchor="w",
            wraplength=410,
            justify="left",
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        ctk.CTkLabel(
            win,
            text="2. Vị trí Slide muốn thêm / thay thế:",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=C_TEXT,
        ).pack(anchor="w", padx=16, pady=(6, 6))

        mode_row = ctk.CTkFrame(win, fg_color="transparent")
        mode_row.pack(fill=tk.X, padx=16, pady=(0, 8))
        mode_opts = ["Chèn thêm slide mới", "Thay ảnh slide hiện tại"] if total > 0 else ["Chèn thêm slide mới"]
        ctk.CTkSegmentedButton(
            mode_row,
            values=mode_opts,
            variable=mode_var,
            height=28,
            fg_color=C_CARD,
            selected_color=C_GOLD_DEEP,
            selected_hover_color=C_GOLD_DEEP_HOVER,
            unselected_color=C_CARD,
            unselected_hover_color=C_CARD_HOVER,
            text_color=C_TEXT,
        ).pack(side=tk.LEFT, padx=(0, 12))

        ctk.CTkLabel(
            mode_row, text="Vào Slide số:", font=ctk.CTkFont(size=12), text_color=C_TEXT
        ).pack(side=tk.LEFT, padx=(0, 6))
        ctk.CTkEntry(
            mode_row,
            textvariable=pos_var,
            width=58,
            height=28,
            fg_color=C_CARD,
            border_color=C_BORDER,
            text_color=C_TEXT,
        ).pack(side=tk.LEFT)
        ctk.CTkLabel(
            mode_row,
            text=f"(1 – {total + 1})",
            font=ctk.CTkFont(size=11),
            text_color=C_MUTED,
        ).pack(side=tk.LEFT, padx=(6, 0))

        ctk.CTkLabel(
            win,
            text=(
                "3. Kịch bản lời đọc cho ảnh này (tùy chọn — có thể sửa lại sau; "
                "nếu up nhiều ảnh cùng lúc, ngăn cách bằng dòng trống để tự khớp từng ảnh):"
            ),
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=C_TEXT,
            wraplength=580,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(6, 6))

        script_input = ctk.CTkTextbox(
            win,
            fg_color=C_CARD,
            border_width=1,
            border_color=C_BORDER,
            text_color=C_TEXT,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            wrap="word",
        )
        script_input.pack(fill=tk.BOTH, expand=True, padx=16, pady=(0, 10))

        btn_row = ctk.CTkFrame(win, fg_color="transparent")
        btn_row.pack(fill=tk.X, padx=16, pady=(0, 14))

        def _confirm() -> None:
            if not selected_files:
                messagebox.showwarning("Chưa chọn ảnh", "Hãy bấm 'Chọn file ảnh...' trước.", parent=win)
                return
            try:
                pos = int(pos_var.get().strip() or "1")
            except ValueError:
                pos = total + 1

            is_replace = "Thay" in mode_var.get() and total > 0
            raw_script = script_input.get("1.0", "end").strip()
            if len(selected_files) == 1:
                per_img_scripts = [raw_script]
            else:
                per_img_scripts = parse_script_text(raw_script, len(selected_files), clean_slashes=True) if raw_script else [""] * len(selected_files)

            # Normalize uploaded images into local PNGs inside cache so ffmpeg handles WEBP/RGBA/CMYK cleanly
            img_store = self._preview_cache_dir / "custom_imgs"
            img_store.mkdir(parents=True, exist_ok=True)
            saved_paths: list[Path] = []
            ts_tag = int(time.time() * 1000)
            for idx_f, src_p in enumerate(selected_files):
                dst_p = img_store / f"img_{ts_tag}_{idx_f:02d}.png"
                try:
                    with Image.open(src_p) as im:
                        im.convert("RGB").save(dst_p, format="PNG")
                    saved_paths.append(dst_p)
                except Exception as exc:
                    messagebox.showerror("Lỗi đọc ảnh", f"Không đọc được ảnh {src_p.name}:\n{exc}", parent=win)
                    return

            new_images = list(self._slide_images)
            new_scripts = list(self._scripts)

            if is_replace:
                idx_rep = max(0, min(len(new_images) - 1, pos - 1))
                new_images[idx_rep] = saved_paths[0]
                if per_img_scripts[0]:
                    new_scripts[idx_rep] = per_img_scripts[0]
                # If multiple selected in replace mode, insert extras right after
                for extra_i in range(1, len(saved_paths)):
                    new_images.insert(idx_rep + extra_i, saved_paths[extra_i])
                    new_scripts.insert(idx_rep + extra_i, per_img_scripts[extra_i])
                focus_idx = idx_rep
                self._log(f"🖼 Đã thay ảnh Slide {idx_rep + 1} bằng '{selected_files[0].name}'.")
            else:
                idx_ins = max(0, min(len(new_images), pos - 1))
                for offset, (p_img, s_txt) in enumerate(zip(saved_paths, per_img_scripts)):
                    new_images.insert(idx_ins + offset, p_img)
                    new_scripts.insert(idx_ins + offset, s_txt)
                focus_idx = idx_ins
                self._log(
                    f"🖼 Đã chèn {len(saved_paths)} ảnh vào vị trí Slide {idx_ins + 1} (tổng {len(new_images)} slide)."
                )

            if not self.output_var.get().strip():
                self.output_var.set(str(selected_files[0].parent / "video_trinh_chieu.mp4"))

            win.destroy()
            self._populate_filmstrip(new_images, new_scripts, select_idx=focus_idx)

        ctk.CTkButton(
            btn_row,
            text="Hủy",
            width=90,
            fg_color=C_CARD,
            hover_color=C_CARD_HOVER,
            border_width=1,
            border_color=C_BORDER,
            text_color=C_TEXT,
            command=win.destroy,
        ).pack(side=tk.RIGHT)
        ctk.CTkButton(
            btn_row,
            text="✓ Thêm vào Slide & Kịch bản",
            width=210,
            fg_color=C_GOLD,
            hover_color=C_GOLD_HOVER,
            text_color=C_GOLD_TEXT,
            font=ctk.CTkFont(weight="bold"),
            command=_confirm,
        ).pack(side=tk.RIGHT, padx=(0, 8))

    def _move_current_slide(self, delta: int) -> None:
        if self._busy or not self._slide_images or self._current_slide_idx < 0:
            return
        self._save_current_script_from_box()
        idx = self._current_slide_idx
        nxt = idx + delta
        if not (0 <= nxt < len(self._slide_images)):
            return
        imgs = list(self._slide_images)
        scrs = list(self._scripts)
        imgs[idx], imgs[nxt] = imgs[nxt], imgs[idx]
        scrs[idx], scrs[nxt] = scrs[nxt], scrs[idx]
        self._log(f"Đã đổi vị trí Slide {idx + 1} ↔ Slide {nxt + 1}.")
        self._populate_filmstrip(imgs, scrs, select_idx=nxt)

    def _delete_current_slide(self) -> None:
        if self._busy or not self._slide_images or self._current_slide_idx < 0:
            return
        self._save_current_script_from_box()
        idx = self._current_slide_idx
        if not messagebox.askyesno(
            "Xóa slide", f"Xóa Slide {idx + 1:02d} cùng lời đọc của slide này khỏi danh sách?"
        ):
            return
        imgs = list(self._slide_images)
        scrs = list(self._scripts)
        imgs.pop(idx)
        scrs.pop(idx)
        self._log(f"Đã xóa Slide {idx + 1:02d} (còn {len(imgs)} slide).")
        self._populate_filmstrip(imgs, scrs, select_idx=min(idx, max(0, len(imgs) - 1)))

    def _refresh_all_slide_badges(self) -> None:
        filled = 0
        for i, (_, status_lbl) in enumerate(self._slide_cards):
            text = (self._scripts[i] if i < len(self._scripts) else "").strip()
            if text:
                filled += 1
                est = _estimate_seconds(text, self.speed_val)
                status_lbl.configure(text=f"✓ Có lời · ~{est:.0f}s", text_color=C_SUCCESS)
            else:
                status_lbl.configure(text="○ Chưa có lời", text_color=C_MUTED)
        self.slide_count_badge.configure(text=f"{filled}/{len(self._scripts)}")

    def _save_current_script_from_box(self) -> None:
        if 0 <= self._current_slide_idx < len(self._scripts):
            self._scripts[self._current_slide_idx] = self.script_box.get("1.0", "end").strip()

    def _render_current_slide_image(self) -> None:
        idx = self._current_slide_idx
        if not (0 <= idx < len(self._slide_images)):
            return
        try:
            pil_preview = _make_letterboxed_image(self._slide_images[idx], 480, 270)
            self._main_preview_img = ctk.CTkImage(
                light_image=pil_preview, dark_image=pil_preview, size=(480, 270)
            )
            self.preview_img_lbl.configure(image=self._main_preview_img, text="")
        except Exception as exc:
            self.preview_img_lbl.configure(image=None, text=f"Không hiển thị được ảnh:\n{exc}")

    def _select_slide(self, idx: int) -> None:
        if not (0 <= idx < len(self._slide_images)):
            return
        self._save_current_script_from_box()
        self._current_slide_idx = idx

        for i, (card, _) in enumerate(self._slide_cards):
            card.configure(border_color=C_GOLD if i == idx else C_BORDER)

        self.slide_index_lbl.configure(text=f"{idx + 1} / {len(self._slide_images)}")
        self.script_header_lbl.configure(
            text=f"KỊCH BẢN LỜI ĐỌC — SLIDE {idx + 1:02d}"
        )

        self.script_box.delete("1.0", "end")
        self.script_box.insert("1.0", self._scripts[idx])
        self._update_script_stats(self._scripts[idx])

        if self._preview_mode == "video":
            self._video_decoder.stop_stream()
            self._player.stop()
            self._preview_mode = "slide"
            self.preview_mode_var.set("🖼 Slide")
        self._render_current_slide_image()

    def _step_slide(self, delta: int) -> None:
        if not self._slide_images:
            return
        nxt = max(0, min(len(self._slide_images) - 1, self._current_slide_idx + delta))
        self._select_slide(nxt)

    def _update_script_stats(self, text: str) -> None:
        words = len(text.split())
        est = _estimate_seconds(text, self.speed_val)
        self.script_stats_lbl.configure(text=f"{words} từ · ~{est:.1f}s ({self.speed_val:.2f}x)")

    def _on_script_edited(self, _event: object) -> None:
        if not (0 <= self._current_slide_idx < len(self._scripts)):
            return
        val = self.script_box.get("1.0", "end").strip()
        if len(self._scripts) > 1 and _is_multi_slide_script(val):
            parsed = parse_script_text(val, len(self._scripts), clean_slashes=True)
            self._scripts = parsed
            self._refresh_all_slide_badges()
            cur_text = self._scripts[self._current_slide_idx]
            self.script_box.delete("1.0", "end")
            self.script_box.insert("1.0", cur_text)
            self._update_script_stats(cur_text)
            filled = sum(1 for s in parsed if s.strip())
            self._log(
                f"✨ Tự nhận diện kịch bản nhiều slide! Đã tự khớp {filled}/{len(parsed)} slide với hình ảnh PowerPoint (có thể sửa từng slide bình thường)."
            )
            return
        self._scripts[self._current_slide_idx] = val
        self._update_script_stats(val)
        self._refresh_all_slide_badges()

    # ------------------------------------------------------------------ Script IO

    def _open_bulk_script_dialog(self) -> None:
        if not self._scripts:
            messagebox.showinfo("Chưa tải PPTX", "Hãy bấm 'Chọn file PPTX' trước khi dán kịch bản.")
            return
        self._save_current_script_from_box()

        win = ctk.CTkToplevel(self)
        win.title("Dán kịch bản hàng loạt — Tự động khớp từng hình ảnh Slide")
        win.geometry("780x580")
        win.transient(self)
        win.grab_set()

        ctk.CTkLabel(
            win,
            text=(
                f"Dán kịch bản cho {len(self._scripts)} slide. Hỗ trợ cả [Slide 1], [Slide 1 – 2 | 0:00 – 0:12 ...], "
                "Slide 1:, Trang 1: — tự động tách khớp từng trang ảnh PowerPoint và lọc sạch dấu / và //:"
            ),
            wraplength=740,
            justify="left",
            text_color=C_TEXT,
            font=ctk.CTkFont(size=12),
        ).pack(anchor="w", padx=16, pady=(14, 8))

        box = ctk.CTkTextbox(
            win,
            fg_color=C_CARD,
            border_width=1,
            border_color=C_BORDER,
            text_color=C_TEXT,
            font=ctk.CTkFont(family="Segoe UI", size=13),
            wrap="word",
        )
        box.pack(fill=tk.BOTH, expand=True, padx=16, pady=(0, 8))
        box.insert("1.0", format_script_text(self._scripts))

        clean_var = tk.BooleanVar(value=True)
        btns = ctk.CTkFrame(win, fg_color="transparent")
        btns.pack(fill=tk.X, padx=16, pady=(0, 14))

        ctk.CTkCheckBox(
            btns,
            text="Tự lọc dấu ngắt nhịp '/' và '//' cho giọng đọc tự nhiên",
            variable=clean_var,
            fg_color=C_GOLD,
            hover_color=C_GOLD_HOVER,
            checkmark_color=C_GOLD_TEXT,
            text_color=C_TEXT,
        ).pack(side=tk.LEFT)

        def _apply() -> None:
            parsed = parse_script_text(
                box.get("1.0", "end"),
                len(self._scripts),
                clean_slashes=clean_var.get(),
            )
            self._scripts = parsed
            self._refresh_all_slide_badges()
            if 0 <= self._current_slide_idx < len(self._scripts):
                self._select_slide(self._current_slide_idx)
            filled = sum(1 for s in parsed if s.strip())
            self._log(f"Đã khớp kịch bản tự động vào {filled}/{len(parsed)} hình ảnh Slide!")
            win.destroy()

        ctk.CTkButton(
            btns, text="✓ Khớp kịch bản vào các Slide", fg_color=C_GOLD, hover_color=C_GOLD_HOVER,
            text_color=C_GOLD_TEXT, font=ctk.CTkFont(weight="bold"), command=_apply,
        ).pack(side=tk.RIGHT, padx=(8, 0))
        ctk.CTkButton(
            btns, text="Hủy", fg_color=C_CARD, hover_color=C_CARD_HOVER, text_color=C_TEXT,
            command=win.destroy,
        ).pack(side=tk.RIGHT)

    def _import_script_file(self) -> None:
        if not self._scripts:
            messagebox.showinfo("Chưa tải PPTX", "Hãy chọn file .pptx trước.")
            return
        path = filedialog.askopenfilename(
            title="Chọn file kịch bản (.txt)",
            filetypes=[("Text files", "*.txt;*.md"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            self._scripts = load_script_file(path, len(self._scripts))
            self._refresh_all_slide_badges()
            if 0 <= self._current_slide_idx < len(self._scripts):
                self._select_slide(self._current_slide_idx)
            self._log(f"Đã nhập và khớp kịch bản từ: {path}")
        except Exception as exc:
            messagebox.showerror("Lỗi đọc kịch bản", str(exc))

    def _export_script_file(self) -> None:
        if not self._scripts:
            messagebox.showinfo("Chưa tải PPTX", "Hãy chọn file .pptx trước.")
            return
        self._save_current_script_from_box()
        path = filedialog.asksaveasfilename(
            title="Lưu file kịch bản (.txt)",
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt")],
        )
        if not path:
            return
        Path(path).write_text(format_script_text(self._scripts), encoding="utf-8")
        self._log(f"Đã xuất kịch bản ra: {path}")

    def _save_scripts_to_pptx(self) -> None:
        pptx_str = self.pptx_var.get().strip()
        if not pptx_str or not self._scripts:
            messagebox.showinfo("Chưa tải PPTX", "Hãy chọn file .pptx trước.")
            return
        self._save_current_script_from_box()
        try:
            saved = save_notes_to_pptx(pptx_str, self._scripts)
            self._log(f"Đã lưu kịch bản vào Speaker Notes của: {saved}")
            messagebox.showinfo("Đã lưu", f"Đã ghi kịch bản vào Speaker Notes của:\n{saved}")
        except Exception as exc:
            messagebox.showerror("Lỗi lưu PPTX", f"Hãy đóng PowerPoint nếu file đang mở.\n\nChi tiết: {exc}")

    # ------------------------------------------------------------------ Audio Preview & Export

    def _run_audio_preview(self, text: str, label: str) -> None:
        if self._busy:
            return
        self._player.stop()
        preset = self._selected_voice()
        speed = self.speed_val
        target_wpm = self._get_target_wpm()
        precision = "int8" if self.fast_cpu_var.get() else "fp32"
        en_phon = self.english_phonetics_var.get()

        self._set_busy(True)
        self._set_progress(1, 2, f"Đang tạo giọng thử ({preset.name} · {speed:.2f}x)...")
        self._log(f"Đang tạo giọng thử [{preset.name} · {speed:.2f}x]: {text[:65]}...")

        def _worker() -> None:
            try:
                ext = audio_extension_for(preset.voice_id, engine=preset.engine)
                tmp = self._preview_cache_dir / f"preview_{preset.index}_{int(time.time() * 1000)}{ext}"
                text_to_speech(
                    text,
                    tmp,
                    voice=preset.voice_id,
                    speed=speed,
                    target_wpm=target_wpm,
                    engine=preset.engine,
                    vieneu_precision=precision,
                    english_phonetics=en_phon,
                )
                self._set_progress(2, 2, f"Đang phát: {label}")
                self._log(f"Phát nghe thử: {label} (bấm Dừng hoặc kéo thanh tua ở giữa màn hình).")
                self._load_and_play_preview(tmp, label)
            except Exception as exc:
                err_msg = str(exc)
                self._log(f"Lỗi nghe thử: {err_msg}")
                self._set_progress(0, 1, "Lỗi nghe thử")
                self.after(0, lambda m=err_msg: messagebox.showerror("Lỗi nghe thử", m))
            finally:
                self._set_busy(False)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_audition_selected_voice(self) -> None:
        preset = self._selected_voice()
        sample = (
            f"Kính chào quý vị, tôi là giọng đọc {preset.name}. "
            "Hôm nay tôi rất hân hạnh được đồng hành thuyết trình bài giới thiệu Nhà máy Rawlplug Việt Nam."
        )
        self._run_audio_preview(sample, f"Giọng {preset.name} ({preset.gender} · {preset.region})")

    def _on_preview_current_slide(self) -> None:
        self._save_current_script_from_box()
        text = ""
        if 0 <= self._current_slide_idx < len(self._scripts):
            text = self._scripts[self._current_slide_idx].strip()
        if not text:
            self._on_audition_selected_voice()
            return
        preset = self._selected_voice()
        self._run_audio_preview(text, f"Slide {self._current_slide_idx + 1:02d} · {preset.name}")

    def _opt_path(self, var: tk.StringVar) -> Path | None:
        val = var.get().strip()
        return Path(val) if val else None

    def _on_convert(self) -> None:
        if self._busy:
            return
        pptx_str = self.pptx_var.get().strip()
        has_pptx = bool(pptx_str and Path(pptx_str).is_file())
        if not has_pptx and not self._slide_images:
            messagebox.showwarning(
                "Chưa có slide",
                "Hãy bấm 'Mở PowerPoint' hoặc '+ Thêm ảnh' (PNG/JPG) trước khi xuất video.",
            )
            return
        self._video_decoder.stop_stream()
        self._player.stop()
        self._save_current_script_from_box()
        if self.output_var.get().strip():
            out_str = self.output_var.get().strip()
        elif has_pptx:
            out_str = str(Path(pptx_str).with_suffix(".mp4"))
        else:
            out_str = str(Path.cwd() / "video_trinh_chieu.mp4")
        self.output_var.set(out_str)

        try:
            default_dur = float(self.duration_var.get().strip() or "3")
        except ValueError:
            default_dur = 3.0
        try:
            slide_gap = float(self.gap_var.get().strip() or "1.2")
        except ValueError:
            slide_gap = 1.2

        aspect, resolution = ASPECT_PRESETS.get(self.aspect_var.get(), ("16:9", 1080))
        caption_style = CAPTION_PRESETS.get(self.caption_var.get(), "tooncraft_pop")
        caption_lang = CAPTION_LANG_PRESETS.get(self.caption_lang_var.get(), "en_pl")
        caption_hi = CAPTION_COLORS.get(self.caption_color_var.get(), "#FACC15")
        transition_key = TRANSITION_PRESETS.get(self.transition_var.get(), "fade")
        try:
            transition_dur = max(0.0, min(3.0, float(self.transition_dur_var.get().strip() or "1.2")))
        except ValueError:
            transition_dur = 1.2
        logo_pos = LOGO_POS_PRESETS.get(self.logo_pos_var.get(), "tr")
        preset = self._selected_voice()

        opts = ConvertOptions(
            voice=preset.voice_id,
            speed=self.speed_val,
            target_wpm=self._get_target_wpm(),
            engine=preset.engine,
            vieneu_precision="int8" if self.fast_cpu_var.get() else "fp32",
            english_phonetics=self.english_phonetics_var.get(),
            aspect=aspect,
            video_resolution=resolution,
            slide_gap=slide_gap,
            default_slide_duration=default_dur,
            keep_temp=not self.auto_clean_var.get(),
            write_srt=self.srt_var.get(),
            caption_style=caption_style,
            caption_lang=caption_lang,
            caption_hi_color=caption_hi,
            caption_bg=self.caption_bg_var.get(),
            transition=transition_key,
            transition_duration=transition_dur,
            bgm_path=self._opt_path(self.bgm_var),
            bgm_volume=self.bgm_vol_val,
            auto_ducking=self.ducking_var.get(),
            loudnorm=self.loudnorm_var.get(),
            logo_path=self._opt_path(self.logo_var),
            logo_pos=logo_pos,
            intro_path=self._opt_path(self.intro_var),
            outro_path=self._opt_path(self.outro_var),
            export_animations=self.anim_var.get(),
        )
        scripts_snapshot = list(self._scripts) if self._scripts else None
        preexported = list(self._slide_images) if self._slide_images else None

        self._set_busy(True)
        self._set_progress(0, 100, "Bắt đầu xuất video...")
        self._log(
            f"Xuất video {self.aspect_var.get()} · Giọng Việt: {preset.name} · {self.speed_val:.2f}x · Chữ chạy: {caption_style} ({caption_lang.upper()})..."
        )

        def _worker() -> None:
            try:
                res = convert(
                    pptx_str if has_pptx else None,
                    out_str,
                    options=opts,
                    scripts=scripts_snapshot,
                    preexported_slides=preexported,
                    on_progress=self._log,
                    on_step_progress=self._set_progress,
                )
                self._last_output_video = res.video

                def _on_done() -> None:
                    self.btn_open_folder.configure(state="normal")
                    self.btn_play_video.configure(state="normal")
                    self.btn_open_external.configure(state="normal")
                    self._load_video_in_tool(res.video, autoplay=False)
                    self._log(
                        f"🎬 Hoàn tất! Đã nạp '{res.video.name}' vào màn hình xem trước — bấm '▶ Phát' để xem ngay trên tool."
                    )

                self.after(0, _on_done)
            except Exception as exc:
                err_msg = str(exc)
                self._log(f"LỖI: {err_msg}")
                self._set_progress(0, 1, "Xuất video thất bại")
                self.after(0, lambda m=err_msg: messagebox.showerror("Lỗi xuất video", m))
            finally:
                self._set_busy(False)

        threading.Thread(target=_worker, daemon=True).start()

    def _open_output_folder(self) -> None:
        target = self._last_output_video or Path(self.output_var.get().strip())
        folder = target.parent if target.parent.exists() else Path.cwd()
        _open_path(folder)

    def _open_output_video(self) -> None:
        target = self._last_output_video or Path(self.output_var.get().strip())
        if target.is_file():
            _open_path(target)


def launch_gui() -> None:
    app = PPT2VideoStudioApp()
    app.mainloop()


if __name__ == "__main__":
    launch_gui()
