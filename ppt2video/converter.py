"""End-to-end PPTX -> MP4 pipeline."""

from __future__ import annotations

import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from edge_tts.submaker import SubMaker

from .notes import extract_notes
from .renderer import export_slide_video_win32com, export_slides
from .slide_detect import slides_needing_animation
from .subtitles import merge_submakers, normalize_note_text, write_srt
from .tts import text_to_speech, text_to_speech_with_subs
from .video import (
    audio_duration,
    concat_clips,
    make_animated_slide_clip,
    make_slide_clip,
)


@dataclass
class ConvertOptions:
    voice: str = "zh-CN-XiaoxiaoNeural"
    rate: str = "+0%"
    default_slide_duration: float = 3.0
    fps: int = 30
    video_resolution: int = 1080
    keep_temp: bool = False
    write_srt: bool = False
    srt_path: Path | None = None
    export_animations: bool = True


@dataclass
class ConvertResult:
    video: Path
    srt: Path | None = None


def convert(
    pptx_path: str | Path,
    output_path: str | Path,
    *,
    work_dir: str | Path | None = None,
    options: ConvertOptions | None = None,
) -> ConvertResult:
    opts = options or ConvertOptions()
    pptx = Path(pptx_path).resolve()
    out = Path(output_path).resolve()

    if work_dir is None:
        work = out.parent / f".{pptx.stem}_ppt2video_work"
    else:
        work = Path(work_dir).resolve()

    slides_dir = work / "slides"
    audio_dir = work / "audio"
    clips_dir = work / "clips"
    anim_dir = work / "animated"
    for d in (slides_dir, audio_dir, clips_dir, anim_dir):
        d.mkdir(parents=True, exist_ok=True)

    notes_list = extract_notes(pptx)
    slide_images = export_slides(pptx, slides_dir)

    if len(slide_images) != len(notes_list):
        raise RuntimeError(
            f"幻灯片数量 ({len(slide_images)}) 与备注页数量 ({len(notes_list)}) 不一致"
        )

    animated_slides: set[int] = set()
    if opts.export_animations and sys.platform == "win32":
        animated_slides = slides_needing_animation(pptx)

    clips: list[Path] = []
    subtitle_segments: list[tuple[float, SubMaker]] = []
    timeline_sec = 0.0

    for i, (img, note) in enumerate(zip(slide_images, notes_list), start=1):
        audio: Path | None = None
        slide_text = normalize_note_text(note.notes) if note.notes else ""

        if slide_text:
            audio = audio_dir / f"slide_{i:03d}.mp3"
            if opts.write_srt:
                _, submaker = text_to_speech_with_subs(
                    slide_text,
                    audio,
                    voice=opts.voice,
                    rate=opts.rate,
                )
                subtitle_segments.append((timeline_sec, submaker))
            else:
                text_to_speech(
                    slide_text,
                    audio,
                    voice=opts.voice,
                    rate=opts.rate,
                )

        clip = clips_dir / f"slide_{i:03d}.mp4"
        slide_idx = i - 1

        if slide_idx in animated_slides and audio and audio.is_file():
            anim_mp4 = anim_dir / f"slide_{i:03d}.ppt.mp4"
            export_slide_video_win32com(
                pptx,
                i,
                anim_mp4,
                work_dir=anim_dir / f"slide_{i:03d}_ppt",
                fps=opts.fps,
                resolution=opts.video_resolution,
            )
            make_animated_slide_clip(
                anim_mp4,
                audio,
                clip,
                fps=opts.fps,
            )
        else:
            make_slide_clip(
                img,
                audio,
                clip,
                default_duration=opts.default_slide_duration,
                fps=opts.fps,
            )
        clips.append(clip)

        if audio and audio.is_file():
            timeline_sec += audio_duration(audio)
        else:
            timeline_sec += opts.default_slide_duration

    concat_clips(clips, out)

    srt_out: Path | None = None
    if opts.write_srt and subtitle_segments:
        srt_path = opts.srt_path or out.with_suffix(".srt")
        srt_body = merge_submakers(subtitle_segments)
        write_srt(srt_body, srt_path)
        srt_out = srt_path.resolve()

    if not opts.keep_temp:
        shutil.rmtree(work, ignore_errors=True)

    return ConvertResult(video=out, srt=srt_out)
