"""Shared YouTube audio download and speed-adjusted MP3 conversion pipeline."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass
class ConversionResult:
    output_path: Path
    filename: str
    title: str


def resolve_tool(name: str) -> str | None:
    """Find an executable bundled in bin/, next to the exe, or on PATH."""
    exe_name = f"{name}.exe" if os.name == "nt" else name
    base_dirs = [Path(__file__).resolve().parent]
    if getattr(sys, "frozen", False):
        base_dirs.insert(0, Path(sys.executable).resolve().parent)

    for base in base_dirs:
        for candidate in (base / "bin" / exe_name, base / exe_name):
            if candidate.is_file():
                return str(candidate)

    found = shutil.which(name)
    if found:
        return found
    if os.name == "nt":
        candidates = [
            Path(sys.executable).parent / "Scripts" / exe_name,
            Path.home() / "AppData/Local/Microsoft/WinGet/Links" / exe_name,
        ]
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
    return None


def build_atempo_chain(speed: float) -> str:
    """Build a compatible ffmpeg atempo filter chain for any positive multiplier."""
    if abs(speed - 1.0) < 1e-4:
        return "anull"
    filters: list[str] = []
    remaining = speed
    while remaining > 2.0 + 1e-6:
        filters.append("atempo=2.0")
        remaining /= 2.0
    while remaining < 0.5 - 1e-6:
        filters.append("atempo=0.5")
        remaining /= 0.5
    filters.append(f"atempo={remaining:.6f}")
    return ",".join(filters)


def build_audio_filter(speed: float, preserve_pitch: bool) -> str:
    if abs(speed - 1.0) < 1e-4:
        return "anull"
    if preserve_pitch:
        return build_atempo_chain(speed)
    return f"aresample=44100,asetrate={44100 * speed:.2f},aresample=44100"


def format_speed_tag(speed: float) -> str:
    text = f"{speed:.2f}".rstrip("0").rstrip(".")
    return f"x{text}"


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().strip(".")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:140] if cleaned else "youtube-audio"


def is_valid_youtube_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    return host in {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtu.be",
    }


def _probe_duration_seconds(
    input_path: Path,
    ffmpeg_bin: str,
    ffprobe_bin: str | None,
    creationflags: int,
) -> float:
    """Return input duration in seconds using ffprobe or ffmpeg stderr fallback."""
    if ffprobe_bin:
        try:
            dur_proc = subprocess.run(
                [
                    ffprobe_bin,
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    str(input_path),
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                creationflags=creationflags,
                timeout=20,
            )
            return float(dur_proc.stdout.strip())
        except (ValueError, subprocess.TimeoutExpired):
            pass

    try:
        probe_proc = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-i", str(input_path)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
            timeout=20,
        )
        match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", probe_proc.stderr)
        if match:
            hrs, mins, secs = match.groups()
            return int(hrs) * 3600 + int(mins) * 60 + float(secs)
    except (ValueError, subprocess.TimeoutExpired):
        pass
    return 0.0


def convert_youtube_to_mp3(
    url: str,
    speed: float,
    bitrate: str,
    preserve_pitch: bool,
    work_dir: Path,
    on_progress: Callable[[str, float, str, str], None],
    register_proc: Callable[[subprocess.Popen | None], None] | None = None,
    title_hint: str = "",
) -> ConversionResult:
    """Download YouTube audio and convert to speed-adjusted MP3."""
    yt_dlp_bin = resolve_tool("yt-dlp")
    ffmpeg_bin = resolve_tool("ffmpeg")
    ffprobe_bin = resolve_tool("ffprobe")
    if not yt_dlp_bin:
        raise RuntimeError("yt-dlp executable not found on PATH.")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg executable not found on PATH.")

    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    utf8_env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    work_dir.mkdir(parents=True, exist_ok=True)
    title = title_hint.strip()

    on_progress("downloading", 5.0, "Fetching video info & downloading audio...", title)

    try:
        title_proc = subprocess.run(
            [
                yt_dlp_bin,
                "--no-playlist",
                "--no-warnings",
                "--encoding",
                "utf-8",
                "--print",
                "%(title)j",
                url,
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=utf8_env,
            creationflags=creationflags,
            timeout=60,
        )
        raw_title_line = (
            title_proc.stdout.strip().splitlines()[0]
            if title_proc.stdout.strip()
            else ""
        )
    except subprocess.TimeoutExpired:
        raw_title_line = ""

    if raw_title_line:
        try:
            decoded = json.loads(raw_title_line)
            if isinstance(decoded, str) and decoded.strip():
                candidate = decoded.strip()
                if not (title and set(candidate) <= {"?", " "}):
                    title = candidate
        except json.JSONDecodeError:
            if not (title and set(raw_title_line) <= {"?", " "}):
                title = raw_title_line

    if not title:
        title = "youtube-audio"
    on_progress("downloading", 10.0, "Downloading audio...", title)

    source_template = str(work_dir / "source.%(ext)s")
    dl_proc = subprocess.Popen(
        [
            yt_dlp_bin,
            "--no-playlist",
            "--newline",
            "--no-warnings",
            "--encoding",
            "utf-8",
            "-f",
            "bestaudio/best",
            "-o",
            source_template,
            url,
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=utf8_env,
        creationflags=creationflags,
    )
    if register_proc:
        register_proc(dl_proc)

    dl_errors: list[str] = []
    assert dl_proc.stdout is not None
    for raw_line in dl_proc.stdout:
        line = raw_line.strip()
        if not line:
            continue
        dl_errors.append(line)
        match = re.search(r"\[download\]\s+(\d+(?:\.\d+)?)%", line)
        if match:
            pct = float(match.group(1))
            mapped = 10.0 + (pct * 0.5)
            on_progress("downloading", mapped, f"Downloading audio... {pct:.0f}%", title)

    dl_rc = dl_proc.wait()
    if register_proc:
        register_proc(None)
    if dl_rc != 0:
        tail = "\n".join(dl_errors[-5:])
        raise RuntimeError(f"yt-dlp failed (exit {dl_rc}): {tail}")

    downloaded_files = [
        p
        for p in work_dir.iterdir()
        if p.is_file() and p.name.startswith("source.") and not p.name.endswith(".part")
    ]
    if not downloaded_files:
        raise RuntimeError("No audio file downloaded by yt-dlp.")
    input_path = downloaded_files[0]

    speed_tag = format_speed_tag(speed)
    safe_title = sanitize_filename(title)
    out_filename = (
        f"{safe_title} [{speed_tag}].mp3"
        if abs(speed - 1.0) >= 1e-4
        else f"{safe_title}.mp3"
    )
    output_path = work_dir / "output.mp3"

    on_progress("converting", 65.0, f"Converting to MP3 ({speed_tag})...", title)

    src_duration = _probe_duration_seconds(input_path, ffmpeg_bin, ffprobe_bin, creationflags)
    expected_duration = max(src_duration / speed, 0.1) if src_duration > 0 else 0.0

    audio_filter = build_audio_filter(speed, preserve_pitch)
    ff_log_path = work_dir / "ffmpeg.log"
    ff_cmd = [
        ffmpeg_bin,
        "-y",
        "-loglevel",
        "error",
        "-i",
        str(input_path),
        "-vn",
        "-af",
        audio_filter,
        "-c:a",
        "libmp3lame",
        "-b:a",
        bitrate,
        "-progress",
        "pipe:1",
        "-nostats",
        str(output_path),
    ]
    with ff_log_path.open("w", encoding="utf-8", errors="replace") as ff_log_fh:
        ff_proc = subprocess.Popen(
            ff_cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=ff_log_fh,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        if register_proc:
            register_proc(ff_proc)

        assert ff_proc.stdout is not None
        for raw_line in ff_proc.stdout:
            line = raw_line.strip()
            if line.startswith("out_time_us=") and expected_duration > 0:
                try:
                    out_us = int(line.split("=", 1)[1])
                    ratio = min(max(out_us / (expected_duration * 1_000_000), 0.0), 1.0)
                    mapped = 65.0 + (ratio * 34.0)
                    on_progress(
                        "converting",
                        mapped,
                        f"Encoding MP3 ({speed_tag})... {ratio * 100:.0f}%",
                        title,
                    )
                except ValueError:
                    pass

        ff_rc = ff_proc.wait()
        if register_proc:
            register_proc(None)

    if ff_rc != 0 or not output_path.exists():
        stderr_output = (
            ff_log_path.read_text(encoding="utf-8", errors="replace")
            if ff_log_path.exists()
            else ""
        )
        tail = "\n".join(stderr_output.splitlines()[-6:])
        raise RuntimeError(f"ffmpeg failed (exit {ff_rc}): {tail}")

    input_path.unlink(missing_ok=True)
    return ConversionResult(
        output_path=output_path,
        filename=out_filename,
        title=title,
    )
