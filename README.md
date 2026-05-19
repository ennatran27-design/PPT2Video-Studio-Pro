# ppt2video

Convert **PowerPoint** (`.pptx`) decks into **narrated MP4** videos using **speaker notes** and [edge-tts](https://github.com/rany2/edge-tts) (Microsoft Edge neural voices).

[中文说明](#中文说明)

## Features

- Reads **speaker notes** per slide (`python-pptx`)
- **Text-to-speech** with edge-tts (many locales, e.g. `en-US-AriaNeural`, `zh-CN-XiaoxiaoNeural`)
- Exports slides to video via **static PNG** or **PowerPoint animations** (embedded movies)
- Optional **SRT subtitles** aligned to the final timeline
- **ffmpeg** assembly with stable audio/video sync

## Requirements

| Tool | Purpose |
|------|---------|
| Python 3.10+ | Runtime |
| [ffmpeg](https://ffmpeg.org/) | `ffmpeg` + `ffprobe` on `PATH` |
| **Windows:** Microsoft PowerPoint | Best quality: PNG export, embedded-video slides, animations |
| **Fallback:** LibreOffice + Poppler | Headless `soffice` → PDF → PNG (`pdf2image`) |

On Windows, install COM support:

```bash
pip install "ppt2video[windows]"
# or: pip install pywin32
```

## Install

```bash
git clone https://github.com/qinsz01/ppt2video.git
cd ppt2video
pip install -e .
```

Or from `requirements.txt`:

```bash
pip install -r requirements.txt
pip install pywin32   # Windows only
```

## Usage

```bash
# Basic: output presentation.mp4 next to the .pptx
ppt2video presentation.pptx

# Custom output and English voice
ppt2video deck.pptx -o talk.mp4 --voice en-US-AriaNeural

# SRT subtitles (same basename by default)
ppt2video deck.pptx --srt

# List voices
ppt2video --list-voices en-US
ppt2video --list-voices zh-CN

# Keep temp files (slides/, audio/, clips/) for debugging
ppt2video deck.pptx --keep-temp

# Static slides only (no embedded-video export)
ppt2video deck.pptx --no-animations
```

### CLI options

| Option | Description |
|--------|-------------|
| `-o`, `--output` | Output `.mp4` path |
| `--voice` | edge-tts voice name (default: `zh-CN-XiaoxiaoNeural`) |
| `--rate` | Speech rate, e.g. `+10%` / `-5%` |
| `--default-duration` | Seconds for slides **without** notes (default: `3`) |
| `--fps` | Output frame rate (default: `30`) |
| `--srt` | Write `.srt` subtitles |
| `--srt-path` | Custom SRT path |
| `--no-animations` | Skip PowerPoint `CreateVideo` for embedded media |
| `--keep-temp` | Do not delete work directory |
| `--list-voices [LOCALE]` | Print available voices |

## Speaker notes

In PowerPoint: **View → Notes** and write narration for each slide.

- Slides **with** notes: duration follows TTS audio.
- Slides **without** notes: static display for `--default-duration` seconds.

## Embedded video & animations

Slides with **embedded video** are detected automatically. On Windows, PowerPoint exports an animated MP4 (`CreateVideo`); TTS narration is muxed on top. If narration is longer than the animation, the **last frame is held** until speech ends.

Use `--no-animations` to force static PNG export only (embedded videos will not play).

## Project layout

```
ppt2video/
├── ppt2video/
│   ├── notes.py         # Extract speaker notes
│   ├── tts.py           # edge-tts synthesis
│   ├── subtitles.py     # SRT merge
│   ├── renderer.py      # Slide → PNG / animated MP4
│   ├── slide_detect.py  # Embedded media detection
│   ├── video.py         # ffmpeg clip + concat
│   ├── converter.py     # End-to-end pipeline
│   └── __main__.py      # CLI
├── pyproject.toml
├── requirements.txt
└── LICENSE
```

## License

MIT — see [LICENSE](LICENSE).

---

## 中文说明

将 PPT **演讲者备注** 转为旁白视频：

1. 备注文本 → **edge-tts** 配音  
2. 幻灯片 → 图片或动画视频（含嵌入视频时自动用 PowerPoint 导出）  
3. **ffmpeg** 合成 MP4，可选 **SRT 字幕**

```bash
pip install -e .
ppt2video 报告.pptx -o 报告.mp4 --voice zh-CN-XiaoxiaoNeural --srt
```

有嵌入视频的页面会自动走动画导出；旁白比动画长时会定格最后一帧。

## Acknowledgements

- [edge-tts](https://github.com/rany2/edge-tts) — neural TTS  
- [python-pptx](https://github.com/scanny/python-pptx) — PPTX parsing  
