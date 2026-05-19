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
    import win32com.client  # type: ignore[import-untyped]

    out_dir.mkdir(parents=True, exist_ok=True)
    app = win32com.client.Dispatch("PowerPoint.Application")
    app.Visible = 1
    paths: list[Path] = []
    try:
        pres = app.Presentations.Open(str(pptx_path.resolve()), WithWindow=False)
        try:
            for i in range(1, pres.Slides.Count + 1):
                png = out_dir / f"slide_{i:03d}.png"
                pres.Slides(i).Export(str(png.resolve()), "PNG")
                paths.append(png)
        finally:
            pres.Close()
    finally:
        app.Quit()
    return paths


def export_slides_libreoffice(pptx_path: Path, out_dir: Path) -> list[Path]:
    soffice = _find_soffice()
    if not soffice:
        raise RuntimeError(
            "未找到 LibreOffice (soffice)。请安装 LibreOffice 或在本机安装 Microsoft PowerPoint。"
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
            raise RuntimeError(f"LibreOffice 未生成 PDF: {work}")
        pdf_path = pdfs[0]

    try:
        from pdf2image import convert_from_path
    except ImportError as e:
        raise RuntimeError(
            "需要 pdf2image；Windows 上还需安装 Poppler 并加入 PATH。"
        ) from e

    images = convert_from_path(str(pdf_path), dpi=150)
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
    import win32com.client  # type: ignore[import-untyped]

    if slide_number < 1:
        raise ValueError("slide_number must be >= 1")

    out_mp4 = out_mp4.resolve()
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    scratch = work_dir or Path(tempfile.mkdtemp(prefix="ppt2video_anim_"))
    scratch.mkdir(parents=True, exist_ok=True)
    single_pptx = scratch / f"slide_{slide_number:03d}_only.pptx"
    shutil.copy2(pptx_path, single_pptx)

    app = win32com.client.Dispatch("PowerPoint.Application")
    app.Visible = 1
    pres = None
    try:
        pres = app.Presentations.Open(str(single_pptx.resolve()), WithWindow=False)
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
                raise RuntimeError(f"PowerPoint 导出第 {slide_number} 页视频失败")
            elapsed += poll_interval
            if elapsed >= timeout_sec:
                raise RuntimeError(
                    f"PowerPoint 导出第 {slide_number} 页视频超时 ({timeout_sec}s)"
                )
            time.sleep(poll_interval)
    finally:
        if pres is not None:
            pres.Close()
        app.Quit()

    if not out_mp4.is_file():
        raise RuntimeError(f"未生成动画视频: {out_mp4}")
    return out_mp4


def export_slides(pptx_path: str | Path, out_dir: str | Path) -> list[Path]:
    pptx = Path(pptx_path).resolve()
    out = Path(out_dir).resolve()
    if not pptx.is_file():
        raise FileNotFoundError(pptx)

    if sys.platform == "win32":
        try:
            return export_slides_win32com(pptx, out)
        except Exception:
            pass

    return export_slides_libreoffice(pptx, out)
