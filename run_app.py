"""Entry point for PyInstaller Windows .exe build of PPT2Video Studio Pro."""

from __future__ import annotations

import multiprocessing
import os
import sys
from pathlib import Path


def _bootstrap_runtime() -> None:
    os.environ.setdefault("PYTHONUTF8", "1")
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
