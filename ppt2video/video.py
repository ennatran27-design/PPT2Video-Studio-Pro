"""Assemble slide images + audio into MP4 with ffmpeg."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path


def _ffmpeg() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise RuntimeError("未找到 ffmpeg，请安装并加入 PATH。")
    return path


def _ffprobe() -> str:
    path = shutil.which("ffprobe")
    if not path:
        raise RuntimeError("未找到 ffprobe，请安装并加入 PATH。")
    return path


def audio_duration(path: Path) -> float:
    cmd = [
        _ffprobe(),
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(path),
    ]
    proc = subprocess.run(cmd, check=True, capture_output=True)
    data = json.loads(proc.stdout.decode("utf-8", errors="replace"))
    return float(data["format"]["duration"])


def make_slide_clip(
    image: Path,
    audio: Path | None,
    output: Path,
    *,
    default_duration: float = 3.0,
    fps: int = 30,
) -> Path:
    ffmpeg = _ffmpeg()
    output.parent.mkdir(parents=True, exist_ok=True)

    if audio and audio.is_file():
        duration = audio_duration(audio)
        cmd = [
            ffmpeg,
            "-y",
            "-loop",
            "1",
            "-i",
            str(image),
            "-i",
            str(audio),
            "-c:v",
            "libx264",
            "-tune",
            "stillimage",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-r",
            str(fps),
            "-t",
            f"{duration:.3f}",
            str(output),
        ]
    else:
        cmd = [
            ffmpeg,
            "-y",
            "-loop",
            "1",
            "-i",
            str(image),
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-c:v",
            "libx264",
            "-tune",
            "stillimage",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-t",
            str(max(default_duration, 0.5)),
            "-r",
            str(fps),
            str(output),
        ]

    _run_ffmpeg(cmd)
    return output


def make_animated_slide_clip(
    video: Path,
    audio: Path,
    output: Path,
    *,
    fps: int = 30,
) -> Path:
    """
    Mux TTS audio over PowerPoint-exported slide video.
    Pads with last frame when narration is longer than the animation.
    """
    ffmpeg = _ffmpeg()
    output.parent.mkdir(parents=True, exist_ok=True)
    audio_len = audio_duration(audio)
    video_len = audio_duration(video)  # ffprobe works on video too

    pad = max(0.0, audio_len - video_len)
    if pad > 0.01:
        filter_v = (
            f"[0:v]fps={fps},setpts=PTS-STARTPTS,"
            f"tpad=stop_mode=clone:stop_duration={pad:.3f}[v]"
        )
    else:
        filter_v = f"[0:v]fps={fps},setpts=PTS-STARTPTS[v]"

    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(video),
        "-i",
        str(audio),
        "-filter_complex",
        filter_v,
        "-map",
        "[v]",
        "-map",
        "1:a:0",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-t",
        f"{audio_len:.3f}",
        str(output),
    ]
    _run_ffmpeg(cmd)
    return output


def _run_ffmpeg(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        raw = proc.stderr or proc.stdout or b""
        err = raw.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"ffmpeg 失败: {err}")


def concat_clips(clips: list[Path], output: Path) -> Path:
    ffmpeg = _ffmpeg()
    output.parent.mkdir(parents=True, exist_ok=True)
    list_file = output.parent / "_concat_list.txt"
    lines = [f"file '{c.resolve().as_posix()}'" for c in clips]
    list_file.write_text("\n".join(lines), encoding="utf-8")

    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(list_file),
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(output),
    ]
    _run_ffmpeg(cmd)
    list_file.unlink(missing_ok=True)
    return output
