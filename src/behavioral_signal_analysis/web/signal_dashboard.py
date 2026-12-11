"""Serve a local video with synchronized signal activity and event highlights."""

from __future__ import annotations

import argparse
import json
import mimetypes
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..analysis.dashboard_data import PROCESSED_SUBJECTS_DIR, load_dashboard_data
from .web_assets import FRONTEND_ASSETS, serve_frontend
from urllib.parse import urlparse



class _DashboardHandler(BaseHTTPRequestHandler):
    payload: bytes
    video_path: Path

    def reply(self, status, body, content_type, *, head=False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "private, no-store")
        self.end_headers()
        if not head:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_GET(self):
        self._local_route()

    def do_HEAD(self):
        self._local_route(head=True)

    def _local_route(self, *, head=False):
        route = urlparse(self.path).path
        if route == "/":
            self.send_response(302)
            self.send_header("Location", "/review")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif route == "/review":
            serve_frontend(self, "index.html", head=head)
        elif route in FRONTEND_ASSETS:
            serve_frontend(self, FRONTEND_ASSETS[route], head=head)
        elif route == "/api/data":
            self.reply(200, self.payload, "application/json", head=head)
        elif route == "/video":
            self._send_video(include_body=not head)
        else:
            self.reply(404, b"Not found", "text/plain", head=head)

    def _send_video(self, *, include_body: bool) -> None:
        size = self.video_path.stat().st_size
        range_header = self.headers.get("Range")
        start, end = 0, size - 1
        status = 200
        if range_header:
            try:
                unit, byte_range = range_header.split("=", 1)
                if unit != "bytes":
                    raise ValueError
                first, last = byte_range.split("-", 1)
                if first:
                    start = int(first)
                    end = min(size - 1, int(last)) if last else size - 1
                else:
                    suffix_length = int(last)
                    start = max(0, size - suffix_length)
                if start > end or start >= size:
                    raise ValueError
                status = 206
            except ValueError:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return

        length = end - start + 1
        content_type = mimetypes.guess_type(self.video_path.name)[0] or "application/octet-stream"
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Content-Length", str(length))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if include_body:
            try:
                with self.video_path.open("rb") as video_file:
                    video_file.seek(start)
                    remaining = length
                    while remaining:
                        chunk = video_file.read(min(1024 * 1024, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                # Browsers may cancel a range request when they start seeking or preload another range.
                return

    def log_message(self, format_string: str, *args: object) -> None:
        print(f"[{self.log_date_time_string()}] {format_string % args}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Review a local video with synchronized signal overlays.")
    parser.add_argument("--port", type=int, default=8765, help="Local web server port (default: 8765).")
    parser.add_argument("--no-browser", action="store_true", help="Do not open a browser automatically.")
    parser.add_argument("--analysis", type=Path, help="Select a specific frame_signals.parquet file.")
    arguments = parser.parse_args()

    frame_files = sorted(
        PROCESSED_SUBJECTS_DIR.rglob("frame_signals.parquet"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if not frame_files and arguments.analysis is None:
        raise FileNotFoundError(
            f"No frame signal outputs found in {PROCESSED_SUBJECTS_DIR}. Run src/notebooks/video_analysis.py first."
        )
    payload, video_path = load_dashboard_data(arguments.analysis or frame_files[0])
    _DashboardHandler.payload = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    _DashboardHandler.video_path = video_path

    address = ("127.0.0.1", arguments.port)
    server = ThreadingHTTPServer(address, _DashboardHandler)
    url = f"http://127.0.0.1:{arguments.port}/"
    print(f"Reviewing: {payload['video_file']}", flush=True)
    print(f"Signal intervals: {len(payload['events'])}", flush=True)
    print(f"Open {url} in your browser. Press Ctrl+C here to stop the dashboard.", flush=True)
    if not arguments.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping the local signal activity dashboard.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
