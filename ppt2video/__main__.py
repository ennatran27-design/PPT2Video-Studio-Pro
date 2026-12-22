"""CLI: python -m ppt2video input.pptx -o output.mp4"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from .converter import ConvertOptions, convert
from .tts import list_voices
from .voices import DEFAULT_VOICE, format_voice_table


def main(argv: list[str] | None = None) -> int:
    # Ensure Vietnamese output renders cleanly on Windows terminals
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = argparse.ArgumentParser(
        description="Chuyển PowerPoint (.pptx) thành video MP4 16:9 thuyết trình tiếng Việt (VieNeu-TTS + Edge-TTS)"
    )
    parser.add_argument(
        "pptx",
        type=Path,
        nargs="?",
        default=None,
        help="File PowerPoint đầu vào (.pptx)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="File video đầu ra .mp4 (mặc định cùng thư mục với .pptx)",
    )
    parser.add_argument(
        "--script",
        type=Path,
        default=None,
        help="File kịch bản .txt khớp từng slide ([Slide 1] ... [Slide 2] ...), thay cho Speaker Notes",
    )
    parser.add_argument(
        "--voice",
        default=DEFAULT_VOICE,
        help='Tên hoặc số thứ tự giọng (1-27). Mặc định: "Hải Đăng" (hoặc nhập 1)',
    )
    parser.add_argument(
        "--engine",
        choices=("auto", "vieneu", "edge"),
        default="auto",
        help="Engine TTS: auto (tự nhận theo giọng), vieneu (offline 48kHz), edge (online)",
    )
    parser.add_argument(
        "--precision",
        choices=("fp32", "int8"),
        default="fp32",
        help="Độ chính xác VieNeu trên CPU: fp32 (đẹp nhất) hoặc int8 (nhanh hơn)",
    )
    parser.add_argument(
        "--vieneu-mode",
        choices=("v3turbo", "v3nano"),
        default="v3turbo",
        help="Model VieNeu: v3turbo (mặc định, 25 giọng 48kHz) hoặc v3nano (nhẹ cho CPU yếu)",
    )
    parser.add_argument(
        "--aspect",
        choices=("16:9", "original"),
        default="16:9",
        help="Tỷ lệ khung hình video: 16:9 (mặc định) hoặc original (giữ nguyên slide)",
    )
    parser.add_argument(
        "--resolution",
        type=int,
        choices=(720, 1080),
        default=1080,
        help="Độ phân giải chiều cao khi xuất 16:9: 1080 (1920x1080, mặc định) hoặc 720 (1280x720)",
    )
    parser.add_argument(
        "--slide-gap",
        type=float,
        default=0.3,
        help="Khoảng nghỉ (giây) sau khi đọc xong mỗi slide trước khi chuyển slide kế (mặc định: 0.3)",
    )
    parser.add_argument(
        "--speed",
        type=float,
        default=1.0,
        help="Tốc độ đọc theo hệ số (0.50 đến 2.00, mặc định: 1.00)",
    )
    parser.add_argument(
        "--target-wpm",
        type=int,
        default=0,
        help="Tốc độ mục tiêu từ/phút (0 = tắt)",
    )
    parser.add_argument(
        "--caption-style",
        choices=("tooncraft_pop", "karaoke", "box", "ticker", "none"),
        default="tooncraft_pop",
        help="Kiểu chữ chạy in trực tiếp lên video: tooncraft_pop, karaoke, box, ticker, hoặc none",
    )
    parser.add_argument(
        "--rate",
        default="+0%",
        help="Tốc độ đọc dạng phần trăm (tùy chọn cũ, ví dụ +10%%)",
    )
    parser.add_argument(
        "--default-duration",
        type=float,
        default=3.0,
        help="Số giây hiển thị cho slide không có lời đọc (mặc định: 3)",
    )
    parser.add_argument(
        "--fps",
        type=int,
        default=30,
        help="Tốc độ khung hình video (mặc định: 30)",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=None,
        help="Thư mục tạm chứa file trung gian",
    )
    parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="Giữ lại thư mục tạm slides/audio/clips",
    )
    parser.add_argument(
        "--srt",
        action="store_true",
        help="Xuất kèm phụ đề .srt khớp với giọng đọc",
    )
    parser.add_argument(
        "--srt-path",
        type=Path,
        default=None,
        help="Đường dẫn file .srt tùy chỉnh (dùng kèm --srt)",
    )
    parser.add_argument(
        "--no-animations",
        action="store_true",
        help="Chỉ xuất slide dạng ảnh tĩnh PNG (bỏ qua video nhúng trong slide)",
    )
    parser.add_argument(
        "--list-voices",
        metavar="FILTER",
        nargs="?",
        const="vi",
        help="Xem danh sách 27 giọng Việt (lọc: nam, nu, vieneu, edge; hoặc mã locale Edge như en-US)",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Mở giao diện đồ họa chọn file, xem từng slide & khớp kịch bản",
    )

    args = parser.parse_args(argv)

    if args.gui:
        from .gui import launch_gui

        launch_gui()
        return 0

    if args.list_voices is not None:
        flt = args.list_voices.strip().lower()
        if flt in ("vi", "all", ""):
            print(format_voice_table())
        elif flt in ("nam", "male", "nu", "nữ", "female"):
            print(format_voice_table(gender=flt))
        elif flt in ("vieneu", "edge"):
            print(format_voice_table(engine=flt))
        else:
            names = asyncio.run(list_voices(args.list_voices))
            for name in names:
                print(name)
        return 0

    if args.pptx is None:
        parser.error("Vui lòng chọn file .pptx, dùng --gui để mở giao diện, hoặc --list-voices để xem giọng đọc")

    if not args.pptx.is_file():
        print(f"Không tìm thấy file: {args.pptx}", file=sys.stderr)
        return 1

    if args.script is not None and not args.script.is_file():
        print(f"Không tìm thấy file kịch bản: {args.script}", file=sys.stderr)
        return 1

    out = args.output
    if out is None:
        out = args.pptx.with_suffix(".mp4")

    opts = ConvertOptions(
        voice=args.voice,
        speed=args.speed,
        rate=args.rate,
        target_wpm=args.target_wpm,
        engine=args.engine,
        vieneu_mode=args.vieneu_mode,
        vieneu_precision=args.precision,
        aspect=args.aspect,
        video_resolution=args.resolution,
        slide_gap=args.slide_gap,
        default_slide_duration=args.default_duration,
        fps=args.fps,
        keep_temp=args.keep_temp,
        write_srt=args.srt,
        srt_path=args.srt_path,
        caption_style=args.caption_style,
        script_path=args.script,
        export_animations=not args.no_animations,
    )

    try:
        result = convert(
            args.pptx,
            out,
            work_dir=args.work_dir,
            options=opts,
            on_progress=print,
        )
    except Exception as e:
        print(f"Lỗi chuyển đổi: {e}", file=sys.stderr)
        return 1

    print(f"Đã tạo video: {result.video}")
    if result.srt:
        print(f"Đã tạo phụ đề: {result.srt}")
    return 0


def cli() -> None:
    """Console entry point for setuptools."""
    raise SystemExit(main())


if __name__ == "__main__":
    cli()
