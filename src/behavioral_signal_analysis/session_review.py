"""Authenticated review endpoints for the opt-in synthetic fixture."""

import json
import os
from pathlib import Path
import sqlite3

REVIEW_PATH = "/experiments/session-review"
API_PATH = "/api/experiment-session"
ASSETS = Path(__file__).with_name("review_assets")
RESPONSES = (
    {"id": "q01", "start": 0, "end": 4, "question": "What did you notice first?",
     "transcript": "I noticed the color bars."},
    {"id": "q02", "start": 4, "end": 8, "question": "Describe the motion in the frame.",
     "transcript": "The pattern moved across the bottom."},
    {"id": "q03", "start": 8, "end": 12, "question": "What changed near the end?",
     "transcript": "The colors continued to cycle."},
)


def fixture_directory() -> Path | None:
    value = os.environ.get("BSA_SYNTHETIC_REVIEW_DIR")
    return Path(value).resolve() if value else None


def session_data(directory: Path) -> dict:
    database = directory / "corrections.sqlite3"
    corrections = {}
    if database.is_file():
        with sqlite3.connect(database) as connection:
            corrections = dict(connection.execute("SELECT response_id, transcript FROM corrections"))
    return {
        "id": "synthetic_001",
        "video": API_PATH + "/video",
        "responses": [
            {**response, "correction": corrections.get(response["id"])} for response in RESPONSES
        ],
    }


def save_correction(directory: Path, payload: dict) -> None:
    if not isinstance(payload, dict) or payload.get("id") not in {
        response["id"] for response in RESPONSES
    }:
        raise ValueError("Unknown response.")
    transcript = payload.get("transcript")
    if not isinstance(transcript, str) or len(transcript) > 4000:
        raise ValueError("Enter a transcript of up to 4,000 characters.")
    with sqlite3.connect(directory / "corrections.sqlite3") as connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS corrections (response_id TEXT PRIMARY KEY, transcript TEXT)"
        )
        connection.execute(
            "INSERT INTO corrections VALUES (?, ?) ON CONFLICT(response_id) "
            "DO UPDATE SET transcript = excluded.transcript",
            (payload["id"], transcript),
        )


def reply_json(handler, status: int, data: dict, *, head=False) -> None:
    handler._reply(status, json.dumps(data).encode(), "application/json", head=head)


def route_review(handler, route: str, *, head=False) -> bool:
    if route not in {REVIEW_PATH, API_PATH, API_PATH + "/video",
                      REVIEW_PATH + "/app.js", REVIEW_PATH + "/app.css"}:
        return False
    directory = fixture_directory()
    if directory is None:
        reply_json(handler, 404, {"error": "Session review unavailable."}, head=head)
    elif route == API_PATH:
        try:
            reply_json(handler, 200, session_data(directory), head=head)
        except sqlite3.Error:
            reply_json(handler, 503, {"error": "Corrections are unavailable."}, head=head)
    elif route == API_PATH + "/video":
        handler.video_path = directory / "synthetic.mp4"
        if handler.video_path.is_file():
            handler._send_video(include_body=not head)
        else:
            reply_json(handler, 404, {"error": "Synthetic video is missing."}, head=head)
    else:
        name, media_type = {
            REVIEW_PATH: ("index.html", "text/html"),
            REVIEW_PATH + "/app.js": ("app.js", "text/javascript"),
            REVIEW_PATH + "/app.css": ("app.css", "text/css"),
        }[route]
        try:
            content = (ASSETS / name).read_bytes()
        except OSError:
            reply_json(handler, 503, {"error": "Build the review frontend to continue."}, head=head)
        else:
            handler._reply(200, content, f"{media_type}; charset=utf-8", head=head)
    return True


def post_review(handler, route: str) -> None:
    directory = fixture_directory()
    if directory is None or route != API_PATH:
        reply_json(handler, 404, {"error": "Session review unavailable."})
        return
    if handler.headers.get("Sec-Fetch-Site") not in {None, "same-origin"}:
        reply_json(handler, 403, {"error": "Open the review directly to save corrections."})
        return
    if handler.headers.get_content_type() != "application/json":
        reply_json(handler, 415, {"error": "Expected JSON."})
        return
    try:
        size = int(handler.headers.get("Content-Length", 0))
        if not 0 < size <= 32768:
            raise ValueError("Invalid request size.")
        save_correction(directory, json.loads(handler.rfile.read(size)))
    except (ValueError, RecursionError):
        reply_json(handler, 400, {"error": "Invalid response ID or transcript."})
    except sqlite3.Error:
        reply_json(handler, 503, {"error": "Could not save the correction."})
    else:
        reply_json(handler, 200, {"saved": True})
