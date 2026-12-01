"""Optional standalone HTTP server for the YouTube Speed MP3 Chrome extension."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import urllib.parse
import uuid
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from converter_core import (
    convert_youtube_to_mp3,
    is_valid_youtube_url,
    resolve_tool,
)

PORT = int(os.environ.get("PORT", os.environ.get("YT_SPEED_MP3_PORT", "8765")))
HOST = os.environ.get("HOST", "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1")
WEBAPP_DIR = Path(__file__).resolve().parent.parent / "webapp"
STATIC_MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
}
JOB_TTL_SECONDS = 30 * 60
TEMP_ROOT = Path(tempfile.gettempdir()) / "yt-speed-mp3-jobs"
TEMP_ROOT.mkdir(parents=True, exist_ok=True)


@dataclass
class JobState:
    job_id: str
    url: str
    speed: float
    bitrate: str
    preserve_pitch: bool
    title: str = ""
    status: str = "queued"
    progress: float = 0.0
    message: str = "Queued..."
    filename: str = ""
    output_path: Path | None = None
    work_dir: Path | None = None
    error: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {
            "job_id": self.job_id,
            "status": self.status,
            "progress": round(self.progress, 1),
            "message": self.message,
            "title": self.title,
            "filename": self.filename,
            "error": self.error,
        }


JOBS: dict[str, JobState] = {}
JOBS_LOCK = threading.Lock()


def update_job(job_id: str, **kwargs) -> None:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            return
        for key, value in kwargs.items():
            setattr(job, key, value)
        job.updated_at = time.time()


def get_job(job_id: str) -> JobState | None:
    with JOBS_LOCK:
        return JOBS.get(job_id)


def cleanup_expired_jobs() -> None:
    now = time.time()
    expired_dirs: list[Path] = []
    with JOBS_LOCK:
        expired_ids = [
            jid
            for jid, job in JOBS.items()
            if now - job.updated_at > JOB_TTL_SECONDS
        ]
        for jid in expired_ids:
            job = JOBS.pop(jid)
            if job.work_dir and job.work_dir.exists():
                expired_dirs.append(job.work_dir)
    for directory in expired_dirs:
        shutil.rmtree(directory, ignore_errors=True)


def run_conversion_job(job_id: str) -> None:
    job = get_job(job_id)
    if not job:
        return

    work_dir = TEMP_ROOT / job_id
    update_job(job_id, work_dir=work_dir)

    try:
        def on_progress(status: str, progress: float, message: str, title: str) -> None:
            update_job(
                job_id,
                status=status,
                progress=progress,
                message=message,
                title=title or job.title,
            )

        result = convert_youtube_to_mp3(
            url=job.url,
            speed=job.speed,
            bitrate=job.bitrate,
            preserve_pitch=job.preserve_pitch,
            work_dir=work_dir,
            on_progress=on_progress,
            title_hint=job.title,
        )

        update_job(
            job_id,
            status="done",
            progress=100.0,
            message=f"Ready: {result.filename}",
            title=result.title,
            filename=result.filename,
            output_path=result.output_path,
        )
    except Exception as exc:  # noqa: BLE001
        update_job(
            job_id,
            status="error",
            message=str(exc),
            error=str(exc),
        )


class RequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        print(f"[{time.strftime('%H:%M:%S')}] {self.address_string()} - {format % args}")

    def _send_cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Expose-Headers", "Content-Disposition")

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        cleanup_expired_jobs()
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path in {"/", "/index.html", "/styles.css", "/app.js", "/config.js"} and WEBAPP_DIR.is_dir():
            rel = "index.html" if path == "/" else path.lstrip("/")
            static_file = (WEBAPP_DIR / rel).resolve()
            if static_file.is_file() and static_file.parent == WEBAPP_DIR.resolve():
                body = static_file.read_bytes()
                ctype = STATIC_MIME_TYPES.get(static_file.suffix, "application/octet-stream")
                self.send_response(HTTPStatus.OK)
                self._send_cors_headers()
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

        if path == "/health":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "yt_dlp": bool(resolve_tool("yt-dlp")),
                    "ffmpeg": bool(resolve_tool("ffmpeg")),
                },
            )
            return

        if path.startswith("/status/"):
            job_id = path.removeprefix("/status/").strip("/")
            job = get_job(job_id)
            if not job:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Job not found"})
                return
            self._send_json(HTTPStatus.OK, job.to_dict())
            return

        if path.startswith("/download/"):
            job_id = path.removeprefix("/download/").strip("/")
            job = get_job(job_id)
            if not job or job.status != "done" or not job.output_path or not job.output_path.exists():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "File not ready"})
                return

            file_size = job.output_path.stat().st_size
            ascii_fallback = re.sub(r"[^\x20-\x7e]", "_", job.filename).replace('"', "'")
            utf8_encoded = urllib.parse.quote(job.filename)

            self.send_response(HTTPStatus.OK)
            self._send_cors_headers()
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(file_size))
            self.send_header(
                "Content-Disposition",
                f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{utf8_encoded}',
            )
            self.end_headers()

            with job.output_path.open("rb") as fh:
                while chunk := fh.read(64 * 1024):
                    self.wfile.write(chunk)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint"})

    def do_POST(self) -> None:  # noqa: N802
        cleanup_expired_jobs()
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/convert":
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON body"})
            return

        url = str(data.get("url", "")).strip()
        if not is_valid_youtube_url(url):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid YouTube URL"})
            return

        try:
            speed = float(data.get("speed", 1.0))
        except (TypeError, ValueError):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid speed value"})
            return

        if not (0.25 <= speed <= 8.0):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Speed must be between 0.25 and 8.0"})
            return

        bitrate = str(data.get("bitrate", "192k"))
        if bitrate not in {"128k", "192k", "256k", "320k"}:
            bitrate = "192k"

        preserve_pitch = bool(data.get("preserve_pitch", True))
        title_hint = str(data.get("title", "")).strip()
        job_id = uuid.uuid4().hex[:12]
        job = JobState(
            job_id=job_id,
            url=url,
            speed=speed,
            bitrate=bitrate,
            preserve_pitch=preserve_pitch,
            title=title_hint,
        )
        with JOBS_LOCK:
            JOBS[job_id] = job

        worker = threading.Thread(target=run_conversion_job, args=(job_id,), daemon=True)
        worker.start()

        self._send_json(HTTPStatus.ACCEPTED, {"job_id": job_id})


def configure_hidden_stdio() -> None:
    """Redirect stdout/stderr to server.log when launched without a console."""
    if sys.stdout is None or sys.stderr is None:
        base_dir = (
            Path(sys.executable).resolve().parent
            if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parent
        )
        log_path = base_dir / "server.log"
        log_fh = log_path.open("a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = log_fh
        if sys.stderr is None:
            sys.stderr = log_fh


def main() -> None:
    configure_hidden_stdio()
    if not resolve_tool("yt-dlp"):
        print("ERROR: yt-dlp not found on PATH.")
    if not resolve_tool("ffmpeg"):
        print("ERROR: ffmpeg not found on PATH.")

    try:
        server = ThreadingHTTPServer((HOST, PORT), RequestHandler)
    except OSError as exc:
        print(f"Port {PORT} unavailable ({exc}); server may already be running.")
        return

    print(f"YT Speed MP3 server running at http://{HOST}:{PORT}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
        server.shutdown()


if __name__ == "__main__":
    main()
