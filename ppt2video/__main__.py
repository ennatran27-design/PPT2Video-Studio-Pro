"""CLI: python -m ppt2video input.pptx -o output.mp4"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from .converter import ConvertOptions, convert
from .tts import list_voices


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="将 PPT 转为视频：备注文本 -> edge-tts 配音 -> ffmpeg 合成"
    )
    parser.add_argument(
        "pptx",
        type=Path,
        nargs="?",
        default=None,
        help="输入 .pptx 文件",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="输出 .mp4（默认与 pptx 同目录同名）",
    )
    parser.add_argument(
        "--voice",
        default="zh-CN-XiaoxiaoNeural",
        help="edge-tts 音色，如 zh-CN-YunxiNeural",
    )
    parser.add_argument(
        "--rate",
        default="+0%",
        help="语速，如 +10%% 或 -5%%",
    )
    parser.add_argument(
        "--default-duration",
        type=float,
        default=3.0,
        help="无备注页时的默认展示秒数",
    )
    parser.add_argument(
        "--fps",
        type=int,
        default=30,
        help="输出视频帧率",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=None,
        help="中间文件目录（默认在输出旁临时目录）",
    )
    parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="保留 slides/audio/clips 中间文件",
    )
    parser.add_argument(
        "--srt",
        action="store_true",
        help="同时生成 SRT 字幕（与视频时间轴对齐，默认与 mp4 同目录同名）",
    )
    parser.add_argument(
        "--srt-path",
        type=Path,
        default=None,
        help="SRT 输出路径（需配合 --srt）",
    )
    parser.add_argument(
        "--no-animations",
        action="store_true",
        help="禁用动画/嵌入视频导出（仅静态 PNG，含嵌入视频的页会异常）",
    )
    parser.add_argument(
        "--list-voices",
        metavar="LOCALE",
        nargs="?",
        const="zh-CN",
        help="列出 edge-tts 音色（可选过滤，如 zh-CN、en-US）",
    )

    args = parser.parse_args(argv)

    if args.list_voices is not None:
        names = asyncio.run(list_voices(args.list_voices))
        for name in names:
            print(name)
        return 0

    if args.pptx is None:
        parser.error("请提供 .pptx 文件，或使用 --list-voices 查看音色")

    if not args.pptx.is_file():
        print(f"文件不存在: {args.pptx}", file=sys.stderr)
        return 1

    out = args.output
    if out is None:
        out = args.pptx.with_suffix(".mp4")

    opts = ConvertOptions(
        voice=args.voice,
        rate=args.rate,
        default_slide_duration=args.default_duration,
        fps=args.fps,
        keep_temp=args.keep_temp,
        write_srt=args.srt,
        srt_path=args.srt_path,
        export_animations=not args.no_animations,
    )

    try:
        result = convert(
            args.pptx,
            out,
            work_dir=args.work_dir,
            options=opts,
        )
    except Exception as e:
        print(f"转换失败: {e}", file=sys.stderr)
        return 1

    print(f"已生成视频: {result.video}")
    if result.srt:
        print(f"已生成字幕: {result.srt}")
    return 0


def cli() -> None:
    """Console entry point for setuptools."""
    raise SystemExit(main())


if __name__ == "__main__":
    cli()
