"""Entry point for PyInstaller Windows .exe build of PPT2Video Studio Pro."""

from __future__ import annotations

import io
import multiprocessing
import os
import sys
from pathlib import Path


class _NullWriter(io.TextIOBase):
    """Safe no-op stream for PyInstaller --windowed apps where sys.stdout/stderr is None."""

    encoding = "utf-8"

    def write(self, s: str) -> int:
        return len(s) if s else 0

    def writelines(self, lines) -> None:  # type: ignore[override]
        pass

    def flush(self) -> None:
        pass

    def isatty(self) -> bool:
        return False


def _bootstrap_runtime() -> None:
    if sys.stdout is None:
        sys.stdout = _NullWriter()
    if sys.stderr is None:
        sys.stderr = _NullWriter()
    if getattr(sys, "__stdout__", None) is None:
        sys.__stdout__ = sys.stdout
    if getattr(sys, "__stderr__", None) is None:
        sys.__stderr__ = sys.stderr

    os.environ.setdefault("PYTHONUTF8", "1")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("TQDM_DISABLE", "1")

    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        # Ensure bundled ffmpeg.exe / ffprobe.exe are discovered by all subprocesses
        current_path = os.environ.get("PATH", "")
        if str(exe_dir) not in current_path:
            os.environ["PATH"] = f"{exe_dir}{os.pathsep}{current_path}"


def main() -> None:
    multiprocessing.freeze_support()
    _bootstrap_runtime()
    from ppt2video.gui import launch_gui

    launch_gui()


if __name__ == "__main__":
    main()
