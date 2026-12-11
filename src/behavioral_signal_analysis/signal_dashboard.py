"""Serve a local video with synchronized signal activity and event highlights."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
import mimetypes
import os
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .web_assets import FRONTEND_ASSETS, serve_frontend
from urllib.parse import urlparse

import pyarrow.parquet as pq


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get('BSA_DATA_DIR', str(PROJECT_ROOT / 'data'))).expanduser()
PROCESSED_SUBJECTS_DIR = DATA_ROOT / "processed" / "subjects"
SOURCE_VIDEO_DIR = DATA_ROOT / "source_videos"
SIGNALS = ("jaw_open", "mouth_smile", "mouth_frown", "brow_down", "eye_blink", "eye_squint", "brow_raise", "brow_asymmetry", "lip_press", "lip_pucker", "mouth_corner", "jaw_lateral", "nose_wrinkle")


def _face_bounds(rows: list[dict]) -> dict[int, dict[str, float]]:
    bounds = {}
    for row in rows:
        points = row["face_landmarks"] or []
        if not points:
            continue
        xs = [min(1.0, max(0.0, float(point["x"]))) for point in points]
        ys = [min(1.0, max(0.0, float(point["y"]))) for point in points]
        left, right = min(xs), max(xs)
        top, bottom = min(ys), max(ys)
        bounds[int(row["frame_index"])] = {
            "x": left,
            "y": top,
            "w": max(0.0, right - left),
            "h": max(0.0, bottom - top),
        }
    return bounds


def _sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as file_handle:
        for chunk in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_dashboard_data(frame_signal_path: Path) -> tuple[dict, Path]:
    event_path = frame_signal_path.parent / "candidate_events.parquet"
    if not event_path.is_file():
        raise FileNotFoundError(f"Could not find matching candidate events file: {event_path}")

    signal_rows = pq.read_table(frame_signal_path).to_pylist()
    if not signal_rows:
        raise ValueError(f"The frame signal file has no rows: {frame_signal_path}")
    video_file = signal_rows[0]["video_file"]
    video_sha256 = signal_rows[0]["video_sha256"]
    subject_id = signal_rows[0].get("subject_id") or f"subject-{signal_rows[0]['subject_slug']}"
    subject_name = signal_rows[0]["subject_name"]
    subject_slug = signal_rows[0]["subject_slug"]
    video_id = signal_rows[0]["video_id"]
    if Path(video_file).name != video_file:
        raise ValueError("The analysis file contains an invalid video filename.")
    source_root = SOURCE_VIDEO_DIR.resolve(strict=True)
    video_matches = [
        path.resolve(strict=True)
        for path in SOURCE_VIDEO_DIR.rglob(video_file)
        if path.is_file()
    ]
    video_path = next(
        (
            path
            for path in video_matches
            if path.is_relative_to(source_root) and _sha256_file(path) == video_sha256
        ),
        None,
    )
    if video_path is None:
        raise FileNotFoundError(
            f"Could not find the matching source video '{video_file}' under {SOURCE_VIDEO_DIR}."
        )

    video_output_dir = frame_signal_path.parents[2]
    transcript, words = [], []
    for candidate in sorted((video_output_dir / 'audio').glob('*/manifest.json'), key=lambda p: p.stat().st_mtime, reverse=True):
        manifest = json.loads(candidate.read_text())
        if manifest.get('video_sha256') == video_sha256:
            transcript = pq.read_table(candidate.parent / 'transcript.parquet').to_pylist()
            words = pq.read_table(candidate.parent / 'words.parquet').to_pylist()
            break
    def latest_measurements(stage, filename, columns):
        for candidate in sorted((video_output_dir / stage).glob('*/manifest.json'), key=lambda p:p.stat().st_mtime, reverse=True):
            manifest=json.loads(candidate.read_text())
            if manifest.get('video_sha256')==video_sha256:
                return pq.read_table(candidate.parent / filename, columns=columns).to_pylist()
        return []
    acoustic=latest_measurements('acoustic','acoustic_features.parquet', ['start_ms','end_ms','pitch_hz','pitch_std_hz','rms_dbfs','words_per_second'])
    body_pose=latest_measurements('body_pose','pose_landmarks.parquet', ['timestamp_ms','shoulder_angle_deg','torso_lean_deg','left_wrist_speed','right_wrist_speed'])
    frames = []
    for row in signal_rows:
        frame_index = int(row["frame_index"])
        frames.append(
            {
                "t": int(row["timestamp_ms"]) / 1000,
                "face": bool(row["face_detected"]),
                "signals": {
                    signal: row.get(f"{signal}_score_smoothed")
                    for signal in SIGNALS
                },
            }
        )
    events = pq.read_table(event_path).to_pylist()
    events = [event for event in events if event['signal'] != 'eye_blink']
    events.sort(key=lambda event: (event["start_ms"], event["signal"]))
    from .speech_context import preceding_speech
    for event in events:
        event['speech_context'] = preceding_speech(words, event['start_ms'])
    data = {
        "video_file": video_file,
        "subject_id": subject_id,
        "subject_name": subject_name,
        "subject_slug": subject_slug,
        "video_id": video_id,
        "frames": frames,
        "events": events,
        "transcript": transcript,
        "words": words,
        "acoustic": acoustic,
        "body_pose": body_pose,
    }
    return data, video_path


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
