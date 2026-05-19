"""Text-to-speech via edge-tts."""

from __future__ import annotations

import asyncio
from pathlib import Path

import edge_tts
from edge_tts import SubMaker


async def synthesize(
    text: str,
    output_path: str | Path,
    *,
    voice: str = "zh-CN-XiaoxiaoNeural",
    rate: str = "+0%",
) -> Path:
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    communicate = edge_tts.Communicate(text, voice, rate=rate)
    await communicate.save(str(out))
    return out


async def synthesize_with_subs(
    text: str,
    output_path: str | Path,
    *,
    voice: str = "zh-CN-XiaoxiaoNeural",
    rate: str = "+0%",
) -> tuple[Path, SubMaker]:
    """Synthesize audio and collect sentence-level cues for SRT."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    communicate = edge_tts.Communicate(text, voice, rate=rate)
    submaker = SubMaker()

    with out.open("wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                submaker.feed(chunk)

    return out, submaker


def text_to_speech(
    text: str,
    output_path: str | Path,
    *,
    voice: str = "zh-CN-XiaoxiaoNeural",
    rate: str = "+0%",
) -> Path:
    return asyncio.run(
        synthesize(text, output_path, voice=voice, rate=rate)
    )


def text_to_speech_with_subs(
    text: str,
    output_path: str | Path,
    *,
    voice: str = "zh-CN-XiaoxiaoNeural",
    rate: str = "+0%",
) -> tuple[Path, SubMaker]:
    return asyncio.run(
        synthesize_with_subs(text, output_path, voice=voice, rate=rate)
    )


async def list_voices(locale: str | None = None) -> list[str]:
    voices = await edge_tts.list_voices()
    names = [v["ShortName"] for v in voices]
    if locale:
        names = [n for n in names if locale.lower() in n.lower()]
    return sorted(names)
