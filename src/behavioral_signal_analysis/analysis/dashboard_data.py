"""Load review measurements and resolve the corresponding local video."""

from hashlib import sha256
import json
import os
from pathlib import Path

import pyarrow.parquet as pq


PROJECT_ROOT = Path(__file__).resolve().parents[3]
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

    video_output_dir = frame_signal_path.parents[3]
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
