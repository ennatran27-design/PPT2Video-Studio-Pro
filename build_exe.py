"""Build standalone Windows PPT2Video_Pro.exe using PyInstaller."""

from __future__ import annotations

import argparse
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

APP_NAME = "PPT2Video_Pro"


def _has_module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _ensure_icon(root: Path) -> Path:
    ico = root / "ppt2video" / "assets" / "app_icon.ico"
    png_out = root / "ppt2video" / "assets" / "app_icon.png"
    ico.parent.mkdir(parents=True, exist_ok=True)
    from PIL import Image, ImageDraw, ImageFilter

    # Render at 1024x1024 (4x supersampling) for razor-sharp anti-aliased edges at every Windows DPI
    S = 1024

    # 1. Rich metallic gold diagonal gradient background
    grad = Image.new("RGBA", (S, S))
    px = grad.load()
    for y in range(S):
        fy = y / (S - 1)
        for x in range(S):
            t = 0.42 * (x / (S - 1)) + 0.58 * fy
            if t < 0.45:
                u = t / 0.45
                r = int(254 + (245 - 254) * u)
                g = int(226 + (166 - 226) * u)
                b = int(84 + (16 - 84) * u)
            else:
                u = (t - 0.45) / 0.55
                r = int(245 + (176 - 245) * u)
                g = int(166 + (82 - 166) * u)
                b = int(16 + (8 - 16) * u)
            px[x, y] = (r, g, b, 255)

    # Squircle outer mask (minimal margin so icon fills full Windows taskbar slot cleanly)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle((28, 28, S - 28, S - 28), radius=228, fill=255)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)

    # Subtle inner specular rim
    rim = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(rim).rounded_rectangle(
        (36, 36, S - 36, S - 36),
        radius=220,
        outline=(255, 250, 205, 165),
        width=14,
    )
    img = Image.alpha_composite(img, rim)

    # 2. Deep obsidian 16:9 studio screen centered cleanly
    screen = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(screen)
    # Soft drop shadow under screen
    sd.rounded_rectangle((132, 232, S - 132, S - 196), radius=96, fill=(75, 35, 5, 110))
    # Main dark obsidian screen body
    sd.rounded_rectangle(
        (124, 212, S - 124, S - 212),
        radius=92,
        fill=(11, 15, 25, 255),
        outline=(254, 240, 138, 230),
        width=18,
    )
    img = Image.alpha_composite(img, screen)

    # 3. Bold sculpted Gold Play triangle (uncluttered, ultra-crisp even at 16x16 & 32x32)
    play_layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    pd = ImageDraw.Draw(play_layer)
    # Optically centered play triangle (shifted slightly right for visual balance)
    tri = [(376, 328), (376, 696), (712, 512)]
    # Subtle glow behind triangle
    pd.polygon([(380, 340), (380, 708), (716, 524)], fill=(0, 0, 0, 110))
    # Crisp bright gold triangle fill with clean rounded apex feel
    tri_mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(tri_mask).polygon(tri, fill=255)
    play_grad = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ppx = play_grad.load()
    for y in range(320, 705):
        u = max(0.0, min(1.0, (y - 328) / 368.0))
        r = int(255 + (245 - 255) * u)
        g = int(238 + (158 - 238) * u)
        b = int(130 + (11 - 130) * u)
        for x in range(370, 720):
            ppx[x, y] = (r, g, b, 255)
    play_layer.paste(play_grad, (0, 0), tri_mask)
    img = Image.alpha_composite(img, play_layer)

    # Save crisp 512x512 PNG for in-app HiDPI header & taskbar iconphoto
    png_512 = img.resize((512, 512), Image.Resampling.LANCZOS)
    png_512.save(png_out, format="PNG")

    # Build individual LANCZOS-sharpened frames for every Windows ICO size (256 -> 16)
    ico_sizes = [256, 128, 64, 48, 40, 32, 24, 16]
    frames: list[Image.Image] = []
    for sz in ico_sizes:
        resized = img.resize((sz, sz), Image.Resampling.LANCZOS)
        if sz <= 64:
            # Gentle unsharp mask keeps small taskbar icons (32/48px) razor sharp
            rgb = resized.convert("RGB").filter(ImageFilter.UnsharpMask(radius=0.7, percent=115, threshold=2))
            alpha = resized.getchannel("A")
            resized = Image.merge("RGBA", (*rgb.split(), alpha))
        frames.append(resized)

    frames[0].save(
        ico,
        format="ICO",
        sizes=[(sz, sz) for sz in ico_sizes],
        append_images=frames[1:],
    )
    return ico


def build(onefile: bool = False) -> Path:
    root = Path(__file__).resolve().parent
    entry = root / "run_app.py"
    icon = _ensure_icon(root)
    assets_dir = root / "ppt2video" / "assets"
    sep = ";" if sys.platform == "win32" else ":"

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name",
        APP_NAME,
        "--icon",
        str(icon),
        "--add-data",
        f"{assets_dir}{sep}ppt2video/assets",
        "--collect-all",
        "customtkinter",
        "--collect-all",
        "edge_tts",
        "--collect-all",
        "pptx",
        "--hidden-import",
        "PIL._tkinter_finder",
    ]

    if sys.platform == "win32":
        cmd += ["--hidden-import", "win32com.client", "--hidden-import", "pythoncom"]

    # Collect VieNeu-TTS & its assets/phonemizer/HF hub automatically if installed
    for optional_pkg in (
        "vieneu",
        "vieneu_utils",
        "sea_g2p",
        "onnxruntime",
        "soundfile",
        "soxr",
        "tokenizers",
        "kaldi_native_fbank",
        "huggingface_hub",
        "certifi",
    ):
        if _has_module(optional_pkg):
            cmd += ["--collect-all", optional_pkg]

    cmd.append("--onefile" if onefile else "--onedir")
    cmd.append(str(entry))

    print("Đang đóng gói PPT2Video_Pro.exe ...")
    subprocess.run(cmd, cwd=str(root), check=True)

    if onefile:
        out_exe = root / "dist" / f"{APP_NAME}.exe"
        target_dir = root / "dist"
    else:
        target_dir = root / "dist" / APP_NAME
        out_exe = target_dir / f"{APP_NAME}.exe"

    # Copy ffmpeg.exe and ffprobe.exe next to the built .exe so it runs on any PC
    for tool in ("ffmpeg", "ffprobe"):
        exe_name = f"{tool}.exe" if sys.platform == "win32" else tool
        found = shutil.which(tool)
        if not found and sys.platform == "win32":
            local_ff = Path.home() / "AppData" / "Local" / "ffmpeg"
            if local_ff.is_dir():
                hit = next(local_ff.rglob(exe_name), None)
                if hit:
                    found = str(hit)
        if found:
            dst = target_dir / Path(found).name
            if not dst.exists():
                shutil.copy2(found, dst)
                print(f"Đã đóng gói kèm: {dst.name}")

    print("\n" + "=" * 60)
    print(f"ĐÓNG GÓI THÀNH CÔNG: {out_exe}")
    print("=" * 60)
    return out_exe


def package_portable_zip(root: Path) -> Path:
    """Package dist/PPT2Video_Pro into a self-contained portable ZIP ready to share to other PCs."""
    import zipfile

    dist_dir = root / "dist" / APP_NAME
    if not (dist_dir / f"{APP_NAME}.exe").is_file():
        build(onefile=False)

    guide = (
        "PPT2Video Studio Pro — Bản Portable (Chạy ngay không cần cài đặt)\r\n"
        "==================================================================\r\n"
        "1. Giải nén TOÀN BỘ file ZIP này ra một thư mục (vd: D:\\PPT2Video_Pro).\r\n"
        "   (Không bấm chạy trực tiếp bên trong cửa sổ ZIP!)\r\n"
        "2. Mở file PPT2Video_Pro.exe để dùng ngay.\r\n"
        "   (Hoặc bấm đúp Tao_Shortcut_Desktop.bat để tạo icon ngoài Desktop).\r\n"
        "3. Lưu ý cho máy tính nhận:\r\n"
        "   - KHÔNG cần cài Python hay FFmpeg (đã đóng gói sẵn).\r\n"
        "   - Lần đầu nghe thử/xuất giọng Hải Đăng (VieNeu TTS), máy mới cần mạng 1 lần để tự tải bộ giọng (~200MB), sau đó chạy offline hoàn toàn.\r\n"
        "   - Mở file PowerPoint (.pptx) cần máy có Microsoft PowerPoint; hoặc bấm '+ Thêm ảnh' để tạo video trực tiếp từ ảnh PNG/JPG.\r\n"
    )
    (dist_dir / "HUONG_DAN_SU_DUNG.txt").write_text(guide, encoding="utf-8-sig")

    bat = (
        "@echo off\r\n"
        "powershell -NoProfile -Command \"$ws=New-Object -ComObject WScript.Shell;"
        "$sc=$ws.CreateShortcut([Environment]::GetFolderPath('Desktop')+'\\PPT2Video Studio Pro.lnk');"
        "$sc.TargetPath='%~dp0PPT2Video_Pro.exe';$sc.WorkingDirectory='%~dp0';"
        "$sc.IconLocation='%~dp0PPT2Video_Pro.exe,0';$sc.Save()\"\r\n"
        "echo Da tao icon PPT2Video Studio Pro ngoai Desktop!\r\n"
        "pause\r\n"
    )
    (dist_dir / "Tao_Shortcut_Desktop.bat").write_text(bat, encoding="ascii")

    zip_path = root / f"{APP_NAME}_Portable.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in sorted(dist_dir.rglob("*")):
            if p.is_file():
                zf.write(p, arcname=str(Path(APP_NAME) / p.relative_to(dist_dir)))
    return zip_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Đóng gói PPT2Video Studio Pro thành file .exe")
    parser.add_argument(
        "--onefile",
        action="store_true",
        help="Gom thành 1 file .exe duy nhất (mặc định --onedir để mở nhanh và ổn định hơn)",
    )
    parser.add_argument(
        "--zip",
        action="store_true",
        help="Đóng gói kèm hướng dẫn & shortcut thành file PPT2Video_Pro_Portable.zip gửi qua máy khác",
    )
    args = parser.parse_args()
    build(onefile=args.onefile)
    if args.zip and not args.onefile:
        z = package_portable_zip(Path(__file__).resolve().parent)
        print(f"ĐÃ TẠO GÓI GỬI MÁY KHÁC: {z} ({z.stat().st_size / 1048576:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
