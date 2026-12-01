"""Chrome Native Messaging host for YouTube Speed MP3.

Launched on-demand by Chrome when the user runs a ping or conversion,
and exits immediately once the download finishes or the port disconnects.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from converter_core import (
    convert_youtube_to_mp3,
    is_valid_youtube_url,
    resolve_tool,
)

if os.name == "nt":
    import msvcrt

    msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
    msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)

STDOUT_LOCK = threading.Lock()
STATE_LOCK = threading.Lock()
ACTIVE_PROC: subprocess.Popen | None = None
CANCEL_EVENT = threading.Event()
DONE_EVENT = threading.Event()


def send_message(payload: dict) -> None:
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    header = struct.pack("<I", len(encoded))
    with STDOUT_LOCK:
        sys.stdout.buffer.write(header)
        sys.stdout.buffer.write(encoded)
        sys.stdout.buffer.flush()


def read_message() -> dict | None:
    raw_len = sys.stdin.buffer.read(4)
    if len(raw_len) < 4:
        return None
    msg_len = struct.unpack("<I", raw_len)[0]
    if msg_len == 0:
        return {}
    payload = sys.stdin.buffer.read(msg_len)
    if len(payload) < msg_len:
        return None
    return json.loads(payload.decode("utf-8"))


def set_active_proc(proc: subprocess.Popen | None) -> None:
    global ACTIVE_PROC
    with STATE_LOCK:
        ACTIVE_PROC = proc


def terminate_active_proc() -> None:
    with STATE_LOCK:
        proc = ACTIVE_PROC
    if proc and proc.poll() is None:
        try:
            proc.terminate()
        except OSError:
            pass


def start_ephemeral_file_server(
    file_path: Path, filename: str
) -> tuple[ThreadingHTTPServer, int]:
    """Serve a single converted MP3 over 127.0.0.1:<ephemeral_port> for Chrome downloads."""

    class OneShotHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            if self.path.split("?", 1)[0] != "/download" or not file_path.exists():
                self.send_response(HTTPStatus.NOT_FOUND)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            file_size = file_path.stat().st_size
            ascii_fallback = re.sub(r"[^\x20-\x7e]", "_", filename).replace('"', "'")
            utf8_encoded = urllib.parse.quote(filename)

            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(file_size))
            self.send_header(
                "Content-Disposition",
                f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{utf8_encoded}',
            )
            self.end_headers()

            with file_path.open("rb") as fh:
                while chunk := fh.read(64 * 1024):
                    self.wfile.write(chunk)

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), OneShotHandler)
    port = int(httpd.server_address[1])
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, port


def run_convert(msg: dict) -> None:
    url = str(msg.get("url", "")).strip()
    if not is_valid_youtube_url(url):
        send_message({"type": "error", "error": "Invalid YouTube URL"})
        DONE_EVENT.set()
        return

    try:
        speed = float(msg.get("speed", 1.0))
    except (TypeError, ValueError):
        send_message({"type": "error", "error": "Invalid speed value"})
        DONE_EVENT.set()
        return

    if not (0.25 <= speed <= 8.0):
        send_message({"type": "error", "error": "Speed must be between 0.25 and 8.0"})
        DONE_EVENT.set()
        return

    bitrate = str(msg.get("bitrate", "192k"))
    if bitrate not in {"128k", "192k", "256k", "320k"}:
        bitrate = "192k"

    preserve_pitch = bool(msg.get("preserve_pitch", True))
    work_dir = Path(tempfile.gettempdir()) / f"yt-speed-mp3-native-{uuid.uuid4().hex[:10]}"
    httpd: ThreadingHTTPServer | None = None

    try:
        def on_progress(status: str, progress: float, message: str, title: str) -> None:
            if CANCEL_EVENT.is_set():
                return
            send_message(
                {
                    "type": "progress",
                    "status": status,
                    "progress": round(progress, 1),
                    "message": message,
                    "title": title,
                }
            )

        preserve_pitch = bool(msg.get("preserve_pitch", True))
        result = convert_youtube_to_mp3(
            url=url,
            speed=speed,
            bitrate=bitrate,
            preserve_pitch=preserve_pitch,
            work_dir=work_dir,
            on_progress=on_progress,
            register_proc=set_active_proc,
            title_hint=str(msg.get("title", "")),
        )

        if CANCEL_EVENT.is_set():
            return

        httpd, port = start_ephemeral_file_server(result.output_path, result.filename)
        send_message(
            {
                "type": "ready",
                "status": "done",
                "progress": 100.0,
                "message": f"Downloading: {result.filename}",
                "title": result.title,
                "filename": result.filename,
                "download_url": f"http://127.0.0.1:{port}/download",
            }
        )

        # Wait until extension acknowledges download complete or disconnects port (max 180s)
        DONE_EVENT.wait(timeout=180)
    except Exception as exc:  # noqa: BLE001
        if not CANCEL_EVENT.is_set():
            send_message({"type": "error", "error": str(exc)})
        DONE_EVENT.set()
    finally:
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        shutil.rmtree(work_dir, ignore_errors=True)


def install_native_host(ext_id: str = "kbgmilojnbohinnjejcpepmmmholcimh") -> None:
    """Write Native Messaging manifest and register it in Windows Registry (HKCU)."""
    if os.name != "nt":
        raise RuntimeError("--install is only supported on Windows.")
    import winreg

    host_name = "com.ytspeedmp3.host"
    script_dir = Path(__file__).resolve().parent
    manifest_path = script_dir / f"{host_name}.json"
    bat_path = script_dir / "native_host.bat"
    bat_path.write_text(
        f'@echo off\r\n"{sys.executable}" -X utf8 -u "%~dp0native_host.py" %*\r\n',
        encoding="utf-8",
    )

    manifest = {
        "name": host_name,
        "description": "YouTube Speed MP3 Native Messaging Host",
        "path": str(bat_path),
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{ext_id}/"],
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    reg_paths = [
        rf"Software\Google\Chrome\NativeMessagingHosts\{host_name}",
        rf"Software\Microsoft\Edge\NativeMessagingHosts\{host_name}",
        rf"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts\{host_name}",
    ]
    for reg_path in reg_paths:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, reg_path) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(manifest_path))

    print(f"Manifest written: {manifest_path}")
    print(f"Registered HKCU NativeMessagingHosts for Extension ID: {ext_id}")


def uninstall_native_host() -> None:
    if os.name != "nt":
        return
    import winreg

    host_name = "com.ytspeedmp3.host"
    reg_paths = [
        rf"Software\Google\Chrome\NativeMessagingHosts\{host_name}",
        rf"Software\Microsoft\Edge\NativeMessagingHosts\{host_name}",
        rf"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts\{host_name}",
    ]
    for reg_path in reg_paths:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, reg_path)
        except FileNotFoundError:
            pass
    print("Native Messaging Host unregistered.")


def main() -> None:
    if len(sys.argv) >= 2 and sys.argv[1] == "--install":
        ext_id = sys.argv[2] if len(sys.argv) >= 3 else "kbgmilojnbohinnjejcpepmmmholcimh"
        install_native_host(ext_id)
        return
    if len(sys.argv) >= 2 and sys.argv[1] == "--uninstall":
        uninstall_native_host()
        return

    first_msg = read_message()
    if first_msg is None:
        return

    cmd = first_msg.get("cmd")
    if cmd == "ping":
        yt_dlp_ok = bool(resolve_tool("yt-dlp"))
        ffmpeg_ok = bool(resolve_tool("ffmpeg"))
        send_message(
            {
                "type": "pong",
                "ok": yt_dlp_ok and ffmpeg_ok,
                "yt_dlp": yt_dlp_ok,
                "ffmpeg": ffmpeg_ok,
            }
        )
        return

    if cmd != "convert":
        send_message({"type": "error", "error": f"Unknown command: {cmd}"})
        return

    worker = threading.Thread(target=run_convert, args=(first_msg,), daemon=True)
    worker.start()

    # Keep reading stdin so we detect acks ("done"/"cancel") or Chrome port disconnect (EOF)
    while not DONE_EVENT.is_set():
        next_msg = read_message()
        if next_msg is None:
            CANCEL_EVENT.set()
            terminate_active_proc()
            DONE_EVENT.set()
            break
        if next_msg.get("cmd") == "done":
            DONE_EVENT.set()
            break
        if next_msg.get("cmd") == "cancel":
            CANCEL_EVENT.set()
            terminate_active_proc()
            DONE_EVENT.set()
            break

    worker.join(timeout=5)


if __name__ == "__main__":
    main()
