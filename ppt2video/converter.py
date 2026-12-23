"""End-to-end PPTX -> 16:9 MP4 pipeline with per-slide script sync, ToonCraft captions & post-processing."""

from __future__ import annotations

import shutil
import sys
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Callable

from .notes import extract_notes
from .renderer import export_slide_video_win32com, export_slides
from .script_io import load_script_file
from .slide_detect import slides_needing_animation
from .subtitles import merge_cues, normalize_note_text, write_ass_subtitles, write_srt
from .translator import resolve_caption_langs, translate_clauses
from .tts import (
    TimedCue,
    audio_extension_for,
    text_to_speech,
    text_to_speech_with_subs,
)
from .video import (
    apply_post_processing,
    audio_duration,
    concat_clips,
    concat_with_intro_outro,
    make_animated_slide_clip,
    make_slide_clip,
    target_dimensions,
)
from .voices import DEFAULT_VOICE, resolve_voice


def _shift_cues(cues: list[TimedCue], offset_sec: float) -> list[TimedCue]:
    """Shift cue and per-word timestamps by +offset_sec to match slide lead-in silence."""
    if offset_sec <= 0.001 or not cues:
        return cues
    delta = timedelta(seconds=offset_sec)
    shifted: list[TimedCue] = []
    for c in cues:
        new_words = (
            [(w, ws + offset_sec, we + offset_sec) for (w, ws, we) in c.words]
            if c.words
            else None
        )
        shifted.append(
            TimedCue(
                start=c.start + delta,
                end=c.end + delta,
                content=c.content,
                words=new_words,
            )
        )
    return shifted


@dataclass
class ConvertOptions:
    voice: str = DEFAULT_VOICE
    speed: float = 0.95
    rate: str = "+0%"
    target_wpm: int = 0
    engine: str = "auto"
    vieneu_mode: str = "v3turbo"
    vieneu_precision: str = "fp32"
    english_phonetics: bool = True
    aspect: str = "16:9"
    video_resolution: int = 1080
    slide_gap: float = 1.2
    default_slide_duration: float = 3.0
    fps: int = 30
    keep_temp: bool = False
    write_srt: bool = False
    srt_path: Path | None = None
    caption_style: str = "tooncraft_pop"  # "tooncraft_pop" | "karaoke" | "box" | "ticker" | "none"
    caption_lang: str = "en_pl"  # "en_pl" | "vi" | "en" | "pl" | "vi_en" | "vi_pl"
    caption_hi_color: str = "#FACC15"
    caption_bg: bool = False
    transition: str = "fade"  # "fade" | "smoothleft" | "slideleft" | "wipeleft" | "dissolve" | "auto_pro" | "none" ...
    transition_duration: float = 1.2
    # ToonCraft Pro post-processing
    bgm_path: Path | None = None
    bgm_volume: float = 0.16
    auto_ducking: bool = True
    loudnorm: bool = True
    logo_path: Path | None = None
    logo_pos: str = "tr"
    logo_opacity: float = 0.88
    intro_path: Path | None = None
    outro_path: Path | None = None
    script_path: Path | None = None
    export_animations: bool = True


@dataclass
class ConvertResult:
    video: Path
    srt: Path | None = None


def convert(
    pptx_path: str | Path | None,
    output_path: str | Path,
    *,
    work_dir: str | Path | None = None,
    options: ConvertOptions | None = None,
    scripts: list[str] | None = None,
    preexported_slides: list[Path] | None = None,
    on_progress: Callable[[str], None] | None = None,
    on_step_progress: Callable[[int, int, str], None] | None = None,
) -> ConvertResult:
    def _log(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    def _step(cur: int, tot: int, msg: str) -> None:
        if on_step_progress:
            on_step_progress(cur, tot, msg)

    opts = options or ConvertOptions()
    pptx = Path(pptx_path).resolve() if (pptx_path and str(pptx_path).strip()) else None
    has_pptx = bool(pptx and pptx.is_file())
    out = Path(output_path).resolve()

    voice_id, resolved_engine = resolve_voice(opts.voice, engine=opts.engine)
    audio_ext = audio_extension_for(voice_id, engine=resolved_engine)
    vid_w, vid_h = target_dimensions(opts.aspect, opts.video_resolution)
    aspect_label = f"16:9 ({vid_w}x{vid_h})" if opts.aspect == "16:9" else "Giữ nguyên slide"
    cap_label = opts.caption_style if opts.caption_style != "none" else "Tắt"
    top_lang, bot_lang = resolve_caption_langs(opts.caption_lang)
    lang_tag = f"{top_lang.upper()}+{bot_lang.upper()}" if bot_lang else top_lang.upper()
    _log(
        f"Giọng Việt: {voice_id} ({resolved_engine}) · Tốc độ: {opts.speed:.2f}x · "
        f"Nghỉ sau slide: {opts.slide_gap:g}s · Chuyển cảnh: {opts.transition} ({opts.transition_duration:g}s) · "
        f"Khung: {aspect_label} · Chữ chạy: {cap_label} ({lang_tag})"
    )
    _step(0, 100, "Đang khởi tạo...")

    if work_dir is None:
        stem = pptx.stem if has_pptx and pptx else out.stem
        work = out.parent / f".{stem}_ppt2video_work"
    else:
        work = Path(work_dir).resolve()

    slides_dir = work / "slides"
    audio_dir = work / "audio"
    clips_dir = work / "clips"
    subs_dir = work / "subs"
    anim_dir = work / "animated"
    for d in (slides_dir, audio_dir, clips_dir, subs_dir, anim_dir):
        d.mkdir(parents=True, exist_ok=True)

    notes_list = extract_notes(pptx) if has_pptx and pptx else []
    valid_preexported = (
        [Path(p) for p in preexported_slides if Path(p).is_file()]
        if preexported_slides
        else []
    )

    if valid_preexported:
        slide_images = valid_preexported
        total_expected = len(slide_images)
        _log(f"Sử dụng {total_expected} hình slide (bao gồm ảnh chèn thêm nếu có).")
    elif has_pptx and pptx:
        _log("Đang đọc cấu trúc PowerPoint...")
        total_expected = len(notes_list)
        _log(f"Đang xuất hình ảnh {total_expected} slide từ PowerPoint...")
        slide_images = export_slides(pptx, slides_dir)
        if len(slide_images) != total_expected:
            raise RuntimeError(
                f"Số lượng slide ảnh ({len(slide_images)}) không khớp số slide trong PowerPoint ({total_expected})"
            )
    else:
        raise RuntimeError("Chưa có slide nào để xuất video. Hãy mở file PPTX hoặc thêm ảnh PNG/JPG.")

    if scripts is not None:
        slide_texts = [
            scripts[i] if i < len(scripts) else ""
            for i in range(total_expected)
        ]
        _log("Đang khớp kịch bản từ trình soạn thảo với từng hình slide...")
    elif opts.script_path is not None:
        slide_texts = load_script_file(opts.script_path, total_expected)
        _log(f"Đã tải và khớp kịch bản từ file: {opts.script_path}")
    else:
        slide_texts = [
            notes_list[i].notes if i < len(notes_list) else ""
            for i in range(total_expected)
        ]

    animated_slides: set[int] = set()
    # Only export PowerPoint animations when slide list still matches unmodified PPTX count
    if (
        opts.export_animations
        and sys.platform == "win32"
        and has_pptx
        and pptx
        and len(notes_list) == total_expected
    ):
        animated_slides = slides_needing_animation(pptx)

    clips: list[Path] = []
    subtitle_segments: list[tuple[float, list[TimedCue]]] = []
    timeline_sec = 0.0
    total_slides = len(slide_images)
    total_units = max(1, total_slides + 3)
    gap = max(0.0, float(opts.slide_gap))
    tr_key = (opts.transition or "none").strip().lower()
    tr_dur = max(0.0, min(3.0, float(opts.transition_duration)))
    use_trans = tr_key != "none" and tr_dur >= 0.08 and total_slides > 1
    burn_captions = opts.caption_style in ("tooncraft_pop", "karaoke", "box", "ticker")
    need_cues = opts.write_srt or burn_captions
    _step(1, total_units, f"Đã chuẩn bị {total_slides} slide...")

    for i, (img, raw_text) in enumerate(zip(slide_images, slide_texts), start=1):
        audio: Path | None = None
        ass_path: Path | None = None
        slide_text = normalize_note_text(raw_text) if raw_text else ""

        # Natural presenter choreography:
        # 1) After slide i finishes speaking -> silent presenter pause (`gap`, default 1.2s)
        # 2) Then slow smooth transition (`tr_dur`, default 1.2s) glides silently to slide i+1
        # 3) Slide i+1 settles calmly for 0.45s BEFORE starting its voice & subtitles!
        if use_trans:
            lead_in = 0.50 if i == 1 else (tr_dur + 0.45)
            effective_gap = (gap + tr_dur) if i < total_slides else max(gap, 1.4)
        else:
            lead_in = 0.35 if i == 1 else 0.30
            effective_gap = gap if i < total_slides else max(gap, 0.8)

        if slide_text:
            msg = f"[Slide {i}/{total_slides}] Đang tạo giọng đọc ({voice_id})..."
            _log(msg)
            _step(i, total_units, msg)
            audio = audio_dir / f"slide_{i:03d}{audio_ext}"
            if need_cues:
                _, raw_cues = text_to_speech_with_subs(
                    slide_text,
                    audio,
                    voice=voice_id,
                    speed=opts.speed,
                    rate=opts.rate,
                    target_wpm=opts.target_wpm,
                    engine=resolved_engine,
                    vieneu_mode=opts.vieneu_mode,
                    vieneu_precision=opts.vieneu_precision,
                    english_phonetics=opts.english_phonetics,
                )
                cues = _shift_cues(raw_cues, lead_in)
                top_texts: list[str] | None = None
                bot_texts: list[str] | None = None
                if cues and (top_lang != "vi" or bot_lang is not None):
                    _log(f"[Slide {i}/{total_slides}] Đang dịch chữ chạy {lang_tag} khớp chuẩn từng câu...")
                    src_clauses = [c.content for c in cues]
                    top_texts = (
                        src_clauses
                        if top_lang == "vi"
                        else translate_clauses(src_clauses, top_lang, source_lang="vi")
                    )
                    if bot_lang is not None:
                        bot_texts = (
                            src_clauses
                            if bot_lang == "vi"
                            else translate_clauses(src_clauses, bot_lang, source_lang="vi")
                        )

                if top_texts is not None or bot_texts is not None:
                    srt_cues: list[TimedCue] = []
                    for c_idx, cue in enumerate(cues):
                        t_line = top_texts[c_idx] if (top_texts and c_idx < len(top_texts)) else cue.content
                        b_line = bot_texts[c_idx] if (bot_texts and c_idx < len(bot_texts)) else ""
                        combined = f"{t_line}\n{b_line}".strip() if b_line else t_line
                        srt_cues.append(TimedCue(start=cue.start, end=cue.end, content=combined))
                    subtitle_segments.append((timeline_sec, srt_cues))
                else:
                    subtitle_segments.append((timeline_sec, cues))

                if burn_captions and cues:
                    ass_path = write_ass_subtitles(
                        cues,
                        subs_dir / f"slide_{i:03d}.ass",
                        style=opts.caption_style,
                        highlight_color=opts.caption_hi_color,
                        show_bg=opts.caption_bg,
                        width=vid_w,
                        height=vid_h,
                        top_texts=top_texts,
                        bottom_texts=bot_texts,
                    )
            else:
                text_to_speech(
                    slide_text,
                    audio,
                    voice=voice_id,
                    speed=opts.speed,
                    rate=opts.rate,
                    target_wpm=opts.target_wpm,
                    engine=resolved_engine,
                    vieneu_mode=opts.vieneu_mode,
                    vieneu_precision=opts.vieneu_precision,
                    english_phonetics=opts.english_phonetics,
                )
        else:
            msg = f"[Slide {i}/{total_slides}] Slide không lời (hiển thị {opts.default_slide_duration:g}s)..."
            _log(msg)
            _step(i, total_units, msg)

        clip = clips_dir / f"slide_{i:03d}.mp4"
        slide_idx = i - 1

        if slide_idx in animated_slides and audio and audio.is_file():
            _log(f"[Slide {i}/{total_slides}] Đang ghép video hiệu ứng 16:9...")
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
                aspect=opts.aspect,
                resolution=opts.video_resolution,
                slide_gap=effective_gap,
                lead_in=lead_in,
                subtitle_ass=ass_path,
            )
        else:
            make_slide_clip(
                img,
                audio,
                clip,
                default_duration=opts.default_slide_duration,
                fps=opts.fps,
                aspect=opts.aspect,
                resolution=opts.video_resolution,
                slide_gap=effective_gap,
                lead_in=lead_in,
                subtitle_ass=ass_path,
            )
        clips.append(clip)

        if audio and audio.is_file():
            clip_dur = lead_in + audio_duration(audio) + effective_gap
        else:
            clip_dur = max(opts.default_slide_duration, lead_in + effective_gap + 0.5, 0.5)
        overlap = min(tr_dur, clip_dur * 0.45) if (use_trans and i < total_slides) else 0.0
        timeline_sec += max(0.0, clip_dur - overlap)

    has_post = bool(
        (opts.bgm_path and Path(opts.bgm_path).is_file())
        or (opts.logo_path and Path(opts.logo_path).is_file())
        or opts.loudnorm
    )
    has_io = bool(
        (opts.intro_path and Path(opts.intro_path).is_file())
        or (opts.outro_path and Path(opts.outro_path).is_file())
    )

    tr_label = f" (chuyển cảnh: {opts.transition} · {opts.transition_duration:g}s)" if (opts.transition != "none" and len(clips) > 1) else ""
    _log(f"Đang ghép tất cả các slide thành video MP4{tr_label}...")
    _step(total_slides + 1, total_units, f"Đang ghép slide mượt mà{tr_label}...")
    merged_mp4 = work / "merged.mp4" if (has_post or has_io) else out
    concat_clips(
        clips,
        merged_mp4,
        transition=opts.transition,
        transition_duration=opts.transition_duration,
        fps=opts.fps,
    )
    current_mp4 = merged_mp4

    if has_post:
        _log("Đang áp dụng hậu kỳ (Logo / Nhạc nền Auto-Ducking / Loudnorm -14 LUFS)...")
        _step(total_slides + 2, total_units, "Đang xử lý hậu kỳ (Logo / BGM / Loudnorm)...")
        post_target = work / "post.mp4" if has_io else out
        current_mp4 = apply_post_processing(
            current_mp4,
            post_target,
            bgm_path=opts.bgm_path,
            bgm_volume=opts.bgm_volume,
            auto_ducking=opts.auto_ducking,
            loudnorm=opts.loudnorm,
            logo_path=opts.logo_path,
            logo_pos=opts.logo_pos,
            logo_opacity=opts.logo_opacity,
            width=vid_w,
        )

    if has_io:
        _log("Đang ghép Intro / Outro chuẩn 16:9...")
        _step(total_slides + 2, total_units, "Đang ghép Intro / Outro...")
        concat_with_intro_outro(
            current_mp4,
            out,
            intro_path=opts.intro_path,
            outro_path=opts.outro_path,
            width=vid_w,
            height=vid_h,
            fps=opts.fps,
        )

    srt_out: Path | None = None
    if opts.write_srt and subtitle_segments:
        srt_path = opts.srt_path or out.with_suffix(".srt")
        srt_body = merge_cues(subtitle_segments)
        write_srt(srt_body, srt_path)
        srt_out = srt_path.resolve()

    if not opts.keep_temp:
        shutil.rmtree(work, ignore_errors=True)

    _log(f"Hoàn tất! Video đã lưu tại: {out}")
    _step(total_units, total_units, "Hoàn tất xuất video MP4!")
    return ConvertResult(video=out, srt=srt_out)
