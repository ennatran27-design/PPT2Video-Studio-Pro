"""Export PPTX slides to PNG images or animated MP4 (embedded video / animations)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def _run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    if sys.platform == "win32":
        kwargs.setdefault("creationflags", 0x08000000)
    proc = subprocess.run(cmd, check=True, capture_output=True, **kwargs)
    return proc


def _find_soffice() -> str | None:
    for name in ("soffice", "soffice.exe"):
        path = shutil.which(name)
        if path:
            return path
    if sys.platform == "win32":
        for base in (
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")),
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")),
        ):
            for sub in (
                "LibreOffice/program/soffice.exe",
                "LibreOffice 24/program/soffice.exe",
                "LibreOffice 7/program/soffice.exe",
            ):
                candidate = base / sub
                if candidate.is_file():
                    return str(candidate)
    return None


def export_slides_win32com(pptx_path: Path, out_dir: Path) -> list[Path]:
    import pythoncom  # type: ignore[import-untyped]
    import win32com.client  # type: ignore[import-untyped]

    out_dir.mkdir(parents=True, exist_ok=True)
    pythoncom.CoInitialize()
    app = None
    pres = None
    had_open = False
    paths: list[Path] = []
    try:
        app = win32com.client.Dispatch("PowerPoint.Application")
        try:
            had_open = app.Presentations.Count > 0
        except Exception:
            had_open = False
        try:
            pres = app.Presentations.Open(
                str(pptx_path.resolve()),
                ReadOnly=True,
                Untitled=False,
                WithWindow=False,
            )
        except Exception:
            app.Visible = 1
            pres = app.Presentations.Open(
                str(pptx_path.resolve()),
                ReadOnly=True,
                Untitled=False,
                WithWindow=True,
            )
        sw = float(getattr(pres.PageSetup, "SlideWidth", 960) or 960)
        sh = float(getattr(pres.PageSetup, "SlideHeight", 540) or 540)
        export_w = 1920
        export_h = max(2, int(round(export_w * sh / sw)))
        for i in range(1, pres.Slides.Count + 1):
            png = out_dir / f"slide_{i:03d}.png"
            pres.Slides(i).Export(str(png.resolve()), "PNG", export_w, export_h)
            paths.append(png)
    finally:
        if pres is not None:
            try:
                pres.Close()
            except Exception:
                pass
        if app is not None and not had_open:
            try:
                if app.Presentations.Count == 0:
                    app.Quit()
            except Exception:
                pass
        pythoncom.CoUninitialize()
    return paths


def export_slides_libreoffice(pptx_path: Path, out_dir: Path) -> list[Path]:
    soffice = _find_soffice()
    if not soffice:
        raise RuntimeError(
            "Không tìm thấy Microsoft PowerPoint hoặc LibreOffice (soffice) để xuất hình slide."
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    work = out_dir / "_work"
    work.mkdir(parents=True, exist_ok=True)

    _run(
        [
            soffice,
            "--headless",
            "--nologo",
            "--nofirststartwizard",
            "--convert-to",
            "pdf",
            "--outdir",
            str(work),
            str(pptx_path.resolve()),
        ]
    )

    pdf_name = pptx_path.stem + ".pdf"
    pdf_path = work / pdf_name
    if not pdf_path.is_file():
        pdfs = sorted(work.glob("*.pdf"))
        if not pdfs:
            raise RuntimeError(f"LibreOffice không tạo được PDF: {work}")
        pdf_path = pdfs[0]

    try:
        from pdf2image import convert_from_path
    except ImportError as e:
        raise RuntimeError(
            "Cần cài pdf2image và Poppler nếu máy không có Microsoft PowerPoint."
        ) from e

    images = convert_from_path(str(pdf_path), dpi=200)
    paths: list[Path] = []
    for i, img in enumerate(images, start=1):
        png = out_dir / f"slide_{i:03d}.png"
        img.save(png, "PNG")
        paths.append(png)
    return paths


def export_slide_video_win32com(
    pptx_path: Path,
    slide_number: int,
    out_mp4: Path,
    *,
    work_dir: Path | None = None,
    fps: int = 30,
    resolution: int = 1080,
    poll_interval: float = 0.5,
    timeout_sec: float = 600,
) -> Path:
    """
    Export one slide with animations and embedded media via PowerPoint CreateVideo.

    slide_number: 1-based index.
    """
    import pythoncom  # type: ignore[import-untyped]
    import win32com.client  # type: ignore[import-untyped]

    if slide_number < 1:
        raise ValueError("slide_number must be >= 1")

    out_mp4 = out_mp4.resolve()
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    scratch = work_dir or Path(tempfile.mkdtemp(prefix="ppt2video_anim_"))
    scratch.mkdir(parents=True, exist_ok=True)
    single_pptx = scratch / f"slide_{slide_number:03d}_only.pptx"
    shutil.copy2(pptx_path, single_pptx)

    pythoncom.CoInitialize()
    app = None
    pres = None
    had_open = False
    try:
        app = win32com.client.Dispatch("PowerPoint.Application")
        try:
            had_open = app.Presentations.Count > 0
        except Exception:
            had_open = False
        try:
            pres = app.Presentations.Open(
                str(single_pptx.resolve()),
                ReadOnly=False,
                Untitled=False,
                WithWindow=False,
            )
        except Exception:
            app.Visible = 1
            pres = app.Presentations.Open(
                str(single_pptx.resolve()),
                ReadOnly=False,
                Untitled=False,
                WithWindow=True,
            )
        target = slide_number
        while pres.Slides.Count > target:
            pres.Slides(pres.Slides.Count).Delete()
        while pres.Slides.Count > 1:
            pres.Slides(1).Delete()

        pres.CreateVideo(str(out_mp4), True, 5, resolution, fps)
        elapsed = 0.0
        while True:
            status = pres.CreateVideoStatus
            # 3 = Done, 4 = Failed
            if status == 3:
                break
            if status == 4:
                raise RuntimeError(f"PowerPoint xuất video slide {slide_number} thất bại")
            elapsed += poll_interval
            if elapsed >= timeout_sec:
                raise RuntimeError(
                    f"PowerPoint xuất video slide {slide_number} quá thời gian ({timeout_sec}s)"
                )
            time.sleep(poll_interval)
    finally:
        if pres is not None:
            try:
                pres.Close()
            except Exception:
                pass
        if app is not None and not had_open:
            try:
                if app.Presentations.Count == 0:
                    app.Quit()
            except Exception:
                pass
        pythoncom.CoUninitialize()

    if not out_mp4.is_file():
        raise RuntimeError(f"Không tạo được video hiệu ứng: {out_mp4}")
    return out_mp4


LAST_RENDERER_USED: str = ""


def export_slides(pptx_path: str | Path, out_dir: str | Path) -> list[Path]:
    global LAST_RENDERER_USED
    pptx = Path(pptx_path).resolve()
    out = Path(out_dir).resolve()
    if not pptx.is_file():
        raise FileNotFoundError(pptx)

    win_err: Exception | None = None
    if sys.platform == "win32":
        try:
            res = export_slides_win32com(pptx, out)
            LAST_RENDERER_USED = "Microsoft PowerPoint (Full HD 1920×1080)"
            return res
        except Exception as exc:
            win_err = exc

    try:
        res = export_slides_libreoffice(pptx, out)
        LAST_RENDERER_USED = "LibreOffice (dự phòng)"
        return res
    except Exception as lo_exc:
        if win_err is not None:
            raise RuntimeError(
                f"Không xuất được slide qua PowerPoint ({win_err}) lẫn LibreOffice ({lo_exc})."
            ) from lo_exc
        raise
