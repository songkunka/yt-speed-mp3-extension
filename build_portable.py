"""Build portable standalone distribution (server.exe + yt-dlp.exe + ffmpeg.exe + extension) into dist/YTSpeedMP3-Portable.zip."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SERVER_DIR = ROOT / "server"
EXT_DIR = ROOT / "extension"
PORTABLE_SRC = ROOT / "portable"
DIST_DIR = ROOT / "dist"
STAGE_DIR = DIST_DIR / "YTSpeedMP3-Portable"
ZIP_PATH = DIST_DIR / "YTSpeedMP3-Portable.zip"


def run(cmd: list[str], cwd: Path | None = None) -> None:
    print(">", " ".join(cmd))
    subprocess.run(cmd, cwd=cwd, check=True)


def main() -> None:
    ffmpeg_raw = shutil.which("ffmpeg")
    if not ffmpeg_raw:
        raise RuntimeError("ffmpeg.exe not found on PATH.")
    ffmpeg_bin = Path(ffmpeg_raw).resolve()

    if STAGE_DIR.exists():
        shutil.rmtree(STAGE_DIR)
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    app_dir = STAGE_DIR / "app"
    bin_dir = app_dir / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        build_work = td_path / "work"
        spec_dir = td_path / "spec"

        # 1. Build yt-speed-mp3-server.exe (--noconsole so no CMD window flashes)
        run(
            [
                sys.executable,
                "-m",
                "PyInstaller",
                "--noconfirm",
                "--clean",
                "--onefile",
                "--noconsole",
                "--name",
                "yt-speed-mp3-server",
                "--paths",
                str(SERVER_DIR),
                "--distpath",
                str(app_dir),
                "--workpath",
                str(build_work / "server"),
                "--specpath",
                str(spec_dir),
                str(SERVER_DIR / "server.py"),
            ]
        )

        # 2. Build standalone yt-dlp.exe from installed yt_dlp package
        yt_entry = td_path / "yt_dlp_entry.py"
        yt_entry.write_text(
            "import sys\nfrom yt_dlp import main\nif __name__ == '__main__':\n    sys.exit(main())\n",
            encoding="utf-8",
        )
        run(
            [
                sys.executable,
                "-m",
                "PyInstaller",
                "--noconfirm",
                "--clean",
                "--onefile",
                "--console",
                "--name",
                "yt-dlp",
                "--collect-all",
                "yt_dlp",
                "--collect-all",
                "certifi",
                "--collect-all",
                "curl_cffi",
                "--collect-all",
                "websockets",
                "--distpath",
                str(bin_dir),
                "--workpath",
                str(build_work / "ytdlp"),
                "--specpath",
                str(spec_dir),
                str(yt_entry),
            ]
        )

    # 3. Copy ffmpeg.exe
    shutil.copy2(ffmpeg_bin, bin_dir / "ffmpeg.exe")

    # 4. Copy Chrome extension & user scripts
    shutil.copytree(EXT_DIR, STAGE_DIR / "extension")
    for fname in ("Setup.bat", "Update_ytdlp.bat", "Uninstall.bat", "README-วิธีติดตั้ง.txt"):
        shutil.copy2(PORTABLE_SRC / fname, STAGE_DIR / fname)

    # 5. Create zip archive
    if ZIP_PATH.exists():
        ZIP_PATH.unlink()
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(STAGE_DIR.rglob("*")):
            if file_path.is_file():
                zf.write(file_path, arcname=file_path.relative_to(STAGE_DIR))

    size_mb = ZIP_PATH.stat().st_size / (1024 * 1024)
    print(f"\nBuilt portable package: {ZIP_PATH} ({size_mb:.1f} MB)")


if __name__ == "__main__":
    main()
