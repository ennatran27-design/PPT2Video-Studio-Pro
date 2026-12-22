"""Zero-dependency Windows MCI audio player with Play, Pause, Stop, Seek & Rewind."""

from __future__ import annotations

import ctypes
import subprocess
import sys
import threading
from pathlib import Path


class AudioPlayer:
    """Thread-safe audio player supporting WAV/MP3 Play, Pause, Stop, Seek, and Rewind on Windows."""

    def __init__(self, alias: str = "ppt2video_preview") -> None:
        self._alias = alias
        self._lock = threading.RLock()
        self._loaded_path: Path | None = None
        self._duration_ms: int = 0
        self._is_playing: bool = False
        self._is_paused: bool = False
        self._fallback_proc: subprocess.Popen | None = None

    def _mci(self, command: str) -> tuple[int, str]:
        if sys.platform != "win32":
            return 1, ""
        buf = ctypes.create_unicode_buffer(512)
        err = ctypes.windll.winmm.mciSendStringW(command, buf, len(buf), 0)
        return int(err), buf.value

    @property
    def duration_ms(self) -> int:
        return self._duration_ms

    @property
    def loaded_path(self) -> Path | None:
        return self._loaded_path

    def load(self, path: str | Path) -> int:
        """Load an audio file (WAV or MP3) and return its duration in milliseconds."""
        p = Path(path).resolve()
        with self._lock:
            self.close()
            self._loaded_path = p
            self._is_playing = False
            self._is_paused = False
            if sys.platform == "win32":
                is_wav = p.suffix.lower() == ".wav"
                candidates = (
                    [
                        f'open "{p}" type waveaudio alias {self._alias}',
                        f'open "{p}" type mpegvideo alias {self._alias}',
                        f'open "{p}" alias {self._alias}',
                    ]
                    if is_wav
                    else [
                        f'open "{p}" type mpegvideo alias {self._alias}',
                        f'open "{p}" alias {self._alias}',
                    ]
                )
                err = 1
                for cmd in candidates:
                    err, _ = self._mci(cmd)
                    if err == 0:
                        break
                if err != 0:
                    raise RuntimeError(f"Không mở được file âm thanh để phát (MCI error {err}).")
                self._mci(f"set {self._alias} time format milliseconds")
                _, length_str = self._mci(f"status {self._alias} length")
                try:
                    self._duration_ms = max(0, int(length_str.strip()))
                except ValueError:
                    self._duration_ms = 0
            else:
                self._duration_ms = 0
            return self._duration_ms

    def play(self) -> None:
        with self._lock:
            if not self._loaded_path:
                return
            if sys.platform == "win32":
                if self._is_paused:
                    self._mci(f"resume {self._alias}")
                else:
                    pos = self.position_ms()
                    if self._duration_ms > 0 and pos >= self._duration_ms - 120:
                        self._mci(f"seek {self._alias} to start")
                    self._mci(f"play {self._alias}")
                self._is_playing = True
                self._is_paused = False
            else:
                self._stop_fallback()
                opener = "afplay" if sys.platform == "darwin" else "xdg-open"
                self._fallback_proc = subprocess.Popen([opener, str(self._loaded_path)])
                self._is_playing = True

    def pause(self) -> None:
        with self._lock:
            if sys.platform == "win32" and self._loaded_path:
                self._mci(f"pause {self._alias}")
                self._is_playing = False
                self._is_paused = True

    def toggle_play_pause(self) -> bool:
        """Toggle between playing and paused; returns True if now playing."""
        with self._lock:
            if self.is_playing():
                self.pause()
                return False
            self.play()
            return True

    def stop(self) -> None:
        with self._lock:
            if sys.platform == "win32" and self._loaded_path:
                self._mci(f"stop {self._alias}")
                self._mci(f"seek {self._alias} to start")
            else:
                self._stop_fallback()
            self._is_playing = False
            self._is_paused = False

    def seek_ms(self, ms: int) -> None:
        with self._lock:
            if sys.platform != "win32" or not self._loaded_path:
                return
            target = max(0, min(self._duration_ms, int(ms)))
            was_playing = self.is_playing()
            self._mci(f"seek {self._alias} to {target}")
            if was_playing:
                self._mci(f"play {self._alias}")
                self._is_playing = True
                self._is_paused = False
            else:
                self._is_paused = target > 0

    def skip_seconds(self, delta_sec: float) -> int:
        with self._lock:
            cur = self.position_ms()
            target = max(0, min(self._duration_ms, cur + int(round(delta_sec * 1000))))
            self.seek_ms(target)
            return target

    def position_ms(self) -> int:
        with self._lock:
            if sys.platform != "win32" or not self._loaded_path:
                return 0
            err, val = self._mci(f"status {self._alias} position")
            if err != 0:
                return 0
            try:
                return max(0, int(val.strip()))
            except ValueError:
                return 0

    def is_playing(self) -> bool:
        with self._lock:
            if sys.platform != "win32" or not self._loaded_path:
                return self._is_playing
            err, mode = self._mci(f"status {self._alias} mode")
            if err != 0:
                return False
            playing = mode.strip().lower() == "playing"
            self._is_playing = playing
            return playing

    def _stop_fallback(self) -> None:
        if self._fallback_proc and self._fallback_proc.poll() is None:
            try:
                self._fallback_proc.terminate()
            except Exception:
                pass
        self._fallback_proc = None

    def close(self) -> None:
        with self._lock:
            if sys.platform == "win32":
                self._mci(f"stop {self._alias}")
                self._mci(f"close {self._alias}")
            else:
                self._stop_fallback()
            self._loaded_path = None
            self._duration_ms = 0
            self._is_playing = False
            self._is_paused = False


def _read_exact(stream: object, nbytes: int) -> bytes:
    """Read exactly `nbytes` from a binary pipe (handles Windows short reads cleanly)."""
    buf = bytearray()
    read_fn = getattr(stream, "read")
    while len(buf) < nbytes:
        part = read_fn(nbytes - len(buf))
        if not part:
            break
        buf.extend(part)
    return bytes(buf)


class EmbeddedVideoDecoder:
    """
    Lightweight zero-dependency MP4 video frame decoder using bundled ffmpeg
    RGB24 pipe, designed to sync directly with AudioPlayer's millisecond clock.
    """

    def __init__(self, width: int = 480, height: int = 270, fps: int = 20) -> None:
        self.width = int(width)
        self.height = int(height)
        self.fps = max(10, int(fps))
        self._frame_bytes = self.width * self.height * 3
        self._lock = threading.RLock()
        self._video_path: Path | None = None
        self._audio_wav: Path | None = None
        self._duration_ms: int = 0
        self._proc: subprocess.Popen | None = None
        self._stop_ev = threading.Event()
        self._buf: list[tuple[int, bytes]] = []
        self._no_win: dict[str, int] = (
            {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        )

    @property
    def video_path(self) -> Path | None:
        return self._video_path

    @property
    def audio_wav(self) -> Path | None:
        return self._audio_wav

    @property
    def duration_ms(self) -> int:
        return self._duration_ms

    def _ffmpeg_bin(self) -> str:
        from .video import _ffmpeg

        return _ffmpeg()

    def _scale_vf(self) -> str:
        w, h = self.width, self.height
        return (
            f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black"
        )

    def load(self, video_path: str | Path, cache_dir: Path) -> tuple[Path, int, bytes | None]:
        """
        Prepare MP4 for embedded playback: extract compact PCM WAV for exact MCI sync
        and grab a crisp initial frame. Returns (audio_wav, duration_ms, first_rgb_bytes).
        """
        from .video import audio_duration

        vpath = Path(video_path).resolve()
        if not vpath.is_file():
            raise FileNotFoundError(f"Không tìm thấy video: {vpath}")

        self.stop_stream()
        cache_dir.mkdir(parents=True, exist_ok=True)
        ffmpeg = self._ffmpeg_bin()
        dur_sec = max(0.1, audio_duration(vpath))
        dur_ms = int(round(dur_sec * 1000))

        wav_out = cache_dir / f"vidprev_{abs(hash((str(vpath), vpath.stat().st_mtime_ns))) % 1000000}.wav"
        if not wav_out.is_file():
            cmd = [
                ffmpeg,
                "-y",
                "-i",
                str(vpath),
                "-vn",
                "-acodec",
                "pcm_s16le",
                "-ar",
                "22050",
                "-ac",
                "1",
                str(wav_out),
            ]
            proc = subprocess.run(cmd, capture_output=True, **self._no_win)
            if proc.returncode != 0 or not wav_out.is_file():
                subprocess.run(
                    [
                        ffmpeg,
                        "-y",
                        "-f",
                        "lavfi",
                        "-i",
                        "anullsrc=channel_layout=mono:sample_rate=22050",
                        "-t",
                        f"{dur_sec:.3f}",
                        "-acodec",
                        "pcm_s16le",
                        str(wav_out),
                    ],
                    capture_output=True,
                    check=True,
                    **self._no_win,
                )

        with self._lock:
            self._video_path = vpath
            self._audio_wav = wav_out
            self._duration_ms = dur_ms

        poster = self.grab_frame_rgb(min(0.2, max(0.0, dur_sec * 0.05)))
        if poster is None:
            poster = self.grab_frame_rgb(0.0)
        return wav_out, dur_ms, poster

    def grab_frame_rgb(self, sec: float) -> bytes | None:
        """Decode a single RGB24 frame at `sec` for poster / paused seek preview."""
        with self._lock:
            vpath = self._video_path
        if not vpath or not vpath.is_file():
            return None
        try:
            cmd = [self._ffmpeg_bin()]
            if sec > 0.01:
                cmd += ["-ss", f"{sec:.3f}"]
            cmd += [
                "-i",
                str(vpath),
                "-frames:v",
                "1",
                "-vf",
                self._scale_vf(),
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-v",
                "error",
                "pipe:1",
            ]
            proc = subprocess.run(cmd, capture_output=True, timeout=15, **self._no_win)
            if proc.returncode == 0 and len(proc.stdout) >= self._frame_bytes:
                return proc.stdout[: self._frame_bytes]
        except Exception:
            pass
        return None

    def start_stream(self, start_ms: int = 0) -> None:
        """Start background ffmpeg RGB24 frame stream from `start_ms`."""
        self.stop_stream()
        with self._lock:
            vpath = self._video_path
            if not vpath or not vpath.is_file():
                return
            self._stop_ev = threading.Event()
            stop_ev = self._stop_ev
            self._buf.clear()
            start_sec = max(0.0, start_ms / 1000.0)
            cmd = [self._ffmpeg_bin()]
            if start_sec > 0.01:
                cmd += ["-ss", f"{start_sec:.3f}"]
            cmd += [
                "-i",
                str(vpath),
                "-vf",
                f"fps={self.fps},{self._scale_vf()}",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-v",
                "error",
                "pipe:1",
            ]
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=self._frame_bytes * 2,
                **self._no_win,
            )
            self._proc = proc

        def _reader() -> None:
            idx = 0
            fbytes = self._frame_bytes
            try:
                stdout = proc.stdout
                if stdout is None:
                    return
                while not stop_ev.is_set():
                    while not stop_ev.is_set():
                        with self._lock:
                            if len(self._buf) < 16:
                                break
                        stop_ev.wait(0.015)
                    if stop_ev.is_set():
                        break
                    chunk = _read_exact(stdout, fbytes)
                    if len(chunk) < fbytes:
                        break
                    pts_ms = int(round((start_sec + idx / float(self.fps)) * 1000))
                    idx += 1
                    with self._lock:
                        if not stop_ev.is_set():
                            self._buf.append((pts_ms, chunk))
            except Exception:
                pass
            finally:
                try:
                    if proc.stdout:
                        proc.stdout.close()
                except Exception:
                    pass

        threading.Thread(target=_reader, daemon=True).start()

    def pop_frame_for_ms(self, pos_ms: int) -> bytes | None:
        """Return the RGB24 frame synced to `pos_ms`, dropping any stale frames."""
        with self._lock:
            if not self._buf:
                return None
            while len(self._buf) > 1 and self._buf[1][0] <= pos_ms:
                self._buf.pop(0)
            if self._buf[0][0] <= pos_ms + 50:
                _, raw = self._buf.pop(0)
                return raw
            return None

    def is_stream_active(self) -> bool:
        with self._lock:
            return (self._proc is not None and self._proc.poll() is None) or bool(self._buf)

    def stop_stream(self) -> None:
        with self._lock:
            self._stop_ev.set()
            proc = self._proc
            self._proc = None
            self._buf.clear()
        if proc is not None:
            try:
                proc.kill()
            except Exception:
                pass
            try:
                proc.wait(timeout=1.0)
            except Exception:
                pass

    def close(self) -> None:
        self.stop_stream()
        with self._lock:
            self._video_path = None
            self._audio_wav = None
            self._duration_ms = 0
