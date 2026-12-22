"""Assemble slide images + audio + optional burned-in ASS captions into 16:9 MP4 with ffmpeg."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path


def _find_binary(name: str) -> str | None:
    exe_name = f"{name}.exe" if sys.platform == "win32" else name
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        for candidate in (exe_dir / exe_name, exe_dir / "ffmpeg" / exe_name):
            if candidate.is_file():
                return str(candidate)
    return shutil.which(name)


def _ffmpeg() -> str:
    path = _find_binary("ffmpeg")
    if not path:
        raise RuntimeError("Không tìm thấy ffmpeg. Hãy cài ffmpeg hoặc đặt ffmpeg.exe cùng thư mục app.")
    return path


def _ffprobe() -> str:
    path = _find_binary("ffprobe")
    if not path:
        raise RuntimeError("Không tìm thấy ffprobe. Hãy cài ffmpeg hoặc đặt ffprobe.exe cùng thư mục app.")
    return path


def _even(n: int) -> int:
    return n if n % 2 == 0 else n - 1


def target_dimensions(aspect: str = "16:9", resolution: int = 1080) -> tuple[int, int]:
    h = max(360, _even(int(resolution)))
    w = _even(int(round(h * 16 / 9)))
    return w, h


def build_video_scale_filter(aspect: str = "16:9", resolution: int = 1080) -> str:
    """
    Build ffmpeg video filter for target aspect ratio.

    - '16:9': scales slide cleanly into 1920x1080 (or 1280x720) without cropping
      or stretching, padding with black bars only if the slide is not already 16:9.
    - 'original': keeps original slide aspect ratio with even pixel dimensions.
    """
    if aspect == "16:9":
        w, h = target_dimensions(aspect, resolution)
        return (
            f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1"
        )
    return "scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1"


_NO_WINDOW: dict[str, int] = {"creationflags": 0x08000000} if sys.platform == "win32" else {}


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
    proc = subprocess.run(cmd, check=True, capture_output=True, **_NO_WINDOW)
    data = json.loads(proc.stdout.decode("utf-8", errors="replace"))
    return float(data["format"]["duration"])


def _build_ass_filter(subtitle_ass: Path) -> tuple[str, str]:
    """Stage bundled fonts next to ASS file and return (cwd, ffmpeg_ass_filter)."""
    cwd_path = subtitle_ass.parent.resolve()
    from .subtitles import find_bundled_fonts_dir

    fonts_dir = find_bundled_fonts_dir()
    has_font = False
    if fonts_dir:
        for font_file in fonts_dir.glob("*.ttf"):
            dst = cwd_path / font_file.name
            if not dst.is_file():
                shutil.copy2(font_file, dst)
            has_font = True
    ass_expr = f"ass={subtitle_ass.name}:fontsdir=." if has_font else f"ass={subtitle_ass.name}"
    return str(cwd_path), ass_expr


def make_slide_clip(
    image: Path,
    audio: Path | None,
    output: Path,
    *,
    default_duration: float = 3.0,
    fps: int = 30,
    aspect: str = "16:9",
    resolution: int = 1080,
    slide_gap: float = 0.3,
    subtitle_ass: Path | None = None,
) -> Path:
    ffmpeg = _ffmpeg()
    output.parent.mkdir(parents=True, exist_ok=True)
    vf = build_video_scale_filter(aspect=aspect, resolution=resolution)
    cwd: str | None = None
    if subtitle_ass and subtitle_ass.is_file():
        # Run ffmpeg in subtitle_ass.parent and pass bare filename + fontsdir=. to avoid Windows 'C:\' escaping issues
        cwd, ass_expr = _build_ass_filter(subtitle_ass)
        vf = f"{vf},{ass_expr}"

    gap = max(0.0, float(slide_gap))

    if audio and audio.is_file():
        duration = audio_duration(audio) + gap
        af = f"apad=pad_dur={gap:.3f},aresample=48000" if gap > 0.001 else "aresample=48000"
        cmd = [
            ffmpeg,
            "-y",
            "-loop",
            "1",
            "-i",
            str(image.resolve()),
            "-i",
            str(audio.resolve()),
            "-vf",
            vf,
            "-af",
            af,
            "-c:v",
            "libx264",
            "-tune",
            "stillimage",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-b:a",
            "192k",
            "-r",
            str(fps),
            "-t",
            f"{duration:.3f}",
            str(output.resolve()),
        ]
    else:
        cmd = [
            ffmpeg,
            "-y",
            "-loop",
            "1",
            "-i",
            str(image.resolve()),
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-tune",
            "stillimage",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-t",
            f"{max(default_duration, 0.5):.3f}",
            "-r",
            str(fps),
            str(output.resolve()),
        ]

    _run_ffmpeg(cmd, cwd=cwd)
    return output


def make_animated_slide_clip(
    video: Path,
    audio: Path,
    output: Path,
    *,
    fps: int = 30,
    aspect: str = "16:9",
    resolution: int = 1080,
    slide_gap: float = 0.3,
    subtitle_ass: Path | None = None,
) -> Path:
    """
    Mux TTS audio over PowerPoint-exported slide video in target aspect ratio,
    with optional burned-in ASS captions.
    """
    ffmpeg = _ffmpeg()
    output.parent.mkdir(parents=True, exist_ok=True)
    gap = max(0.0, float(slide_gap))
    audio_len = audio_duration(audio) + gap
    video_len = audio_duration(video)

    scale_f = build_video_scale_filter(aspect=aspect, resolution=resolution)
    cwd: str | None = None
    ass_part = ""
    if subtitle_ass and subtitle_ass.is_file():
        cwd, ass_expr = _build_ass_filter(subtitle_ass)
        ass_part = f",{ass_expr}"

    pad = max(0.0, audio_len - video_len)
    if pad > 0.01:
        filter_v = (
            f"[0:v]fps={fps},{scale_f},setpts=PTS-STARTPTS,"
            f"tpad=stop_mode=clone:stop_duration={pad:.3f}{ass_part}[v]"
        )
    else:
        filter_v = f"[0:v]fps={fps},{scale_f},setpts=PTS-STARTPTS{ass_part}[v]"

    af = f"[1:a:0]apad=pad_dur={gap:.3f},aresample=48000[a]" if gap > 0.001 else "[1:a:0]aresample=48000[a]"
    filter_complex = f"{filter_v};{af}"

    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(video.resolve()),
        "-i",
        str(audio.resolve()),
        "-filter_complex",
        filter_complex,
        "-map",
        "[v]",
        "-map",
        "[a]",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-b:a",
        "192k",
        "-t",
        f"{audio_len:.3f}",
        str(output.resolve()),
    ]
    _run_ffmpeg(cmd, cwd=cwd)
    return output


def _run_ffmpeg(cmd: list[str], *, cwd: str | None = None) -> None:
    proc = subprocess.run(cmd, capture_output=True, cwd=cwd, **_NO_WINDOW)
    if proc.returncode != 0:
        raw = proc.stderr or proc.stdout or b""
        err = raw.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"ffmpeg lỗi: {err}")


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
        "-ar",
        "48000",
        "-ac",
        "2",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(output),
    ]
    _run_ffmpeg(cmd)
    list_file.unlink(missing_ok=True)
    return output


LOGO_POSITIONS: dict[str, str] = {
    "tr": "W-w-28:24",
    "tl": "28:24",
    "br": "W-w-28:H-h-24",
    "bl": "28:H-h-24",
}


def apply_post_processing(
    video_in: Path,
    video_out: Path,
    *,
    bgm_path: Path | None = None,
    bgm_volume: float = 0.16,
    auto_ducking: bool = True,
    loudnorm: bool = True,
    logo_path: Path | None = None,
    logo_pos: str = "tr",
    logo_opacity: float = 0.88,
    width: int = 1920,
) -> Path:
    """Apply ToonCraft-style post-processing: Logo watermark, BGM + Auto-Ducking, Loudnorm -14 LUFS."""
    has_bgm = bool(bgm_path and Path(bgm_path).is_file())
    has_logo = bool(logo_path and Path(logo_path).is_file())
    if not (has_bgm or has_logo or loudnorm):
        if video_in.resolve() != video_out.resolve():
            shutil.copy2(video_in, video_out)
        return video_out

    ffmpeg = _ffmpeg()
    video_out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg, "-y", "-i", str(video_in.resolve())]
    in_idx = 1
    bgm_idx = logo_idx = None
    if has_bgm:
        cmd += ["-stream_loop", "-1", "-i", str(Path(bgm_path).resolve())]  # type: ignore[arg-type]
        bgm_idx = in_idx
        in_idx += 1
    if has_logo:
        cmd += ["-i", str(Path(logo_path).resolve())]  # type: ignore[arg-type]
        logo_idx = in_idx
        in_idx += 1

    fc: list[str] = []
    v_lbl = "0:v:0"
    if has_logo and logo_idx is not None:
        lw = max(64, int(width * 0.11))
        op = max(0.15, min(1.0, float(logo_opacity)))
        xy = LOGO_POSITIONS.get(logo_pos, LOGO_POSITIONS["tr"])
        fc.append(f"[{logo_idx}:v]scale={lw}:-1,format=rgba,colorchannelmixer=aa={op:.2f}[lg]")
        fc.append(f"[0:v][lg]overlay={xy}[vlg]")
        v_lbl = "[vlg]"

    ln = ",loudnorm=I=-14:TP=-1.5:LRA=11" if loudnorm else ""
    a_lbl = "0:a:0"
    if has_bgm and bgm_idx is not None:
        bv = max(0.02, min(0.8, float(bgm_volume)))
        if auto_ducking:
            fc.append(
                f"[0:a]asplit=2[sc][vox];"
                f"[{bgm_idx}:a]volume={bv:.2f}[bg];"
                f"[bg][sc]sidechaincompress=threshold=0.02:ratio=6:attack=30:release=400[bgd];"
                f"[vox][bgd]amix=inputs=2:duration=first:dropout_transition=2{ln}[aout]"
            )
        else:
            fc.append(
                f"[{bgm_idx}:a]volume={bv:.2f}[bg];"
                f"[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2{ln}[aout]"
            )
        a_lbl = "[aout]"
    elif loudnorm:
        fc.append("[0:a]loudnorm=I=-14:TP=-1.5:LRA=11[aout]")
        a_lbl = "[aout]"

    cmd += ["-filter_complex", ";".join(fc), "-map", v_lbl, "-map", a_lbl]
    if v_lbl == "0:v:0":
        cmd += ["-c:v", "copy"]
    else:
        cmd += ["-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p"]
    cmd += ["-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k", "-movflags", "+faststart", str(video_out.resolve())]
    _run_ffmpeg(cmd)
    return video_out


def concat_with_intro_outro(
    main_video: Path,
    output: Path,
    *,
    intro_path: Path | None = None,
    outro_path: Path | None = None,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
) -> Path:
    """Concatenate optional Intro and Outro MP4 clips cleanly onto the 16:9 main video."""
    clips: list[Path] = []
    if intro_path and Path(intro_path).is_file():
        clips.append(Path(intro_path).resolve())
    clips.append(main_video.resolve())
    if outro_path and Path(outro_path).is_file():
        clips.append(Path(outro_path).resolve())

    if len(clips) == 1:
        if main_video.resolve() != output.resolve():
            shutil.copy2(main_video, output)
        return output

    ffmpeg = _ffmpeg()
    output.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg, "-y"]
    for c in clips:
        cmd += ["-i", str(c)]

    fc_parts: list[str] = []
    cin = ""
    for i in range(len(clips)):
        fc_parts.append(
            f"[{i}:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,fps={fps},format=yuv420p,setsar=1[v{i}]"
        )
        fc_parts.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo[a{i}]")
        cin += f"[v{i}][a{i}]"
    fc = ";".join(fc_parts) + f";{cin}concat=n={len(clips)}:v=1:a=1[vout][aout]"

    cmd += [
        "-filter_complex",
        fc,
        "-map",
        "[vout]",
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "19",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(output.resolve()),
    ]
    _run_ffmpeg(cmd)
    return output
