"""Extract per-frame MediaPipe face landmarks to local Parquet."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from statistics import median
from typing import Callable

import cv2
import mediapipe as mp
import pyarrow as pa
import pyarrow.parquet as pq

from .video import source_video_identity


PARQUET_SCHEMA = pa.schema(
    [
        ("video_file", pa.string()),
        ("video_sha256", pa.string()),
        ("model_sha256", pa.string()),
        ("subject_id", pa.string()),
        ("subject_name", pa.string()),
        ("subject_slug", pa.string()),
        ("video_id", pa.string()),
        ("run_id", pa.string()),
        ("source_video_relative_path", pa.string()),
        ("frame_index", pa.int64()),
        ("timestamp_ms", pa.int64()),
        ("source_fps", pa.float64()),
        ("video_width", pa.int32()),
        ("video_height", pa.int32()),
        ("face_detected", pa.bool_()),
        (
            "face_landmarks",
            pa.list_(
                pa.struct(
                    [("x", pa.float32()), ("y", pa.float32()), ("z", pa.float32())]
                )
            ),
        ),
        (
            "blendshapes",
            pa.list_(
                pa.struct(
                    [("category_name", pa.string()), ("score", pa.float32())]
                )
            ),
        ),
    ]
)


def sha256_file(path: Path | str) -> str:
    """Return a file's SHA-256 digest without loading the full file into memory."""
    digest = sha256()
    with Path(path).open("rb") as file_handle:
        for chunk in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def extract_video_landmarks(
    video_path: Path | str,
    model_path: Path | str,
    output_dir: Path | str,
    video_sha256: str,
    model_sha256: str,
    source_video_dir: Path | str,
    batch_size: int = 300,
    progress_callback: Callable[[int, int], None] | None = None,
) -> dict:
    """Analyze every readable frame and atomically write frame features to Parquet.

    Landmark x/y/z values are MediaPipe-normalized coordinates. Blendshape scores
    are model outputs and are not emotion classifications.
    """
    source_path = Path(video_path).expanduser().resolve(strict=True)
    task_path = Path(model_path).expanduser().resolve(strict=True)
    identity = source_video_identity(source_path, source_video_dir)
    video_id = f"{identity['video_slug']}--{video_sha256[:12]}"
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1.")

    capture = cv2.VideoCapture(str(source_path))
    if not capture.isOpened():
        capture.release()
        raise RuntimeError(f"OpenCV could not open {source_path.name}.")

    fps = float(capture.get(cv2.CAP_PROP_FPS))
    expected_frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if fps <= 0 or expected_frames <= 0:
        capture.release()
        raise RuntimeError("Could not read frame rate or frame count from this video.")

    video_output_dir = (
        Path(output_dir).expanduser()
        / identity["subject_slug"]
        / "videos"
        / video_id
    )
    from behavioral_signal_analysis.analysis.run_retention import new_run_id
    run_id = new_run_id(video_output_dir / 'face_landmarks')
    destination_dir = video_output_dir / "face_landmarks" / run_id
    destination_dir.mkdir(parents=True, exist_ok=True)
    output_path = destination_dir / "landmarks.parquet"
    temporary_path = output_path.with_suffix(".parquet.tmp")

    options = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(task_path)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_faces=1,
        output_face_blendshapes=True,
    )
    sample_indices = {
        round((expected_frames - 1) * fraction)
        for fraction in (0.0, 0.25, 0.5, 0.75, 1.0)
    }
    sample_frames = []
    face_widths = []
    face_heights = []
    second_counts = defaultdict(lambda: [0, 0])
    frames_processed = 0
    frames_with_face = 0
    writer = None
    batch = []

    try:
        writer = pq.ParquetWriter(temporary_path, PARQUET_SCHEMA, compression="zstd")
        with mp.tasks.vision.FaceLandmarker.create_from_options(options) as landmarker:
            frame_index = 0
            while True:
                ok, frame = capture.read()
                if not ok:
                    break

                timestamp_ms = round(frame_index * 1000 / fps)
                rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
                result = landmarker.detect_for_video(image, timestamp_ms)
                detected = bool(result.face_landmarks)
                landmarks = []
                blendshapes = []
                annotated = frame.copy() if frame_index in sample_indices else None

                if detected:
                    frames_with_face += 1
                    points = result.face_landmarks[0]
                    landmarks = [
                        {"x": point.x, "y": point.y, "z": point.z}
                        for point in points
                    ]
                    xs = [point.x * width for point in points]
                    ys = [point.y * height for point in points]
                    face_widths.append(max(xs) - min(xs))
                    face_heights.append(max(ys) - min(ys))
                    if result.face_blendshapes:
                        blendshapes = [
                            {"category_name": item.category_name, "score": item.score}
                            for item in result.face_blendshapes[0]
                        ]
                    if annotated is not None:
                        radius = max(1, round(width / 700))
                        for point in points:
                            x = min(width - 1, max(0, round(point.x * width)))
                            y = min(height - 1, max(0, round(point.y * height)))
                            cv2.circle(annotated, (x, y), radius, (0, 255, 0), -1)

                if annotated is not None:
                    sample_frames.append((timestamp_ms, annotated, detected))

                batch.append(
                    {
                        "video_file": source_path.name,
                        "video_sha256": video_sha256,
                        "model_sha256": model_sha256,
                        "subject_id": identity["subject_id"],
                        "subject_name": identity["subject_name"],
                        "subject_slug": identity["subject_slug"],
                        "video_id": video_id,
                        "run_id": run_id,
                        "source_video_relative_path": identity["source_video_relative_path"],
                        "frame_index": frame_index,
                        "timestamp_ms": timestamp_ms,
                        "source_fps": fps,
                        "video_width": width,
                        "video_height": height,
                        "face_detected": detected,
                        "face_landmarks": landmarks,
                        "blendshapes": blendshapes,
                    }
                )
                second_counts[timestamp_ms // 1000][0] += 1
                second_counts[timestamp_ms // 1000][1] += int(detected)
                frames_processed += 1
                frame_index += 1

                if len(batch) >= batch_size:
                    writer.write_table(pa.Table.from_pylist(batch, schema=PARQUET_SCHEMA))
                    batch.clear()
                if progress_callback and frames_processed % 1000 == 0:
                    progress_callback(frames_processed, expected_frames)

        if frames_processed == 0:
            raise RuntimeError("No video frames could be decoded.")
        if batch:
            writer.write_table(pa.Table.from_pylist(batch, schema=PARQUET_SCHEMA))
        writer.close()
        writer = None
        temporary_path.replace(output_path)
    except Exception:
        if writer is not None:
            writer.close()
        temporary_path.unlink(missing_ok=True)
        raise
    finally:
        capture.release()

    if progress_callback:
        progress_callback(frames_processed, expected_frames)

    from behavioral_signal_analysis.analysis.run_retention import prune_previous_runs
    prune_previous_runs(destination_dir)

    coverage_by_second = [
        (second, detected / total)
        for second, (total, detected) in sorted(second_counts.items())
    ]
    return {
        "output_path": output_path,
        "subject_name": identity["subject_name"],
        "subject_slug": identity["subject_slug"],
        "subject_id": identity["subject_id"],
        "video_id": video_id,
        "run_id": run_id,
        "frames_processed": frames_processed,
        "expected_frames": expected_frames,
        "source_fps": fps,
        "video_width": width,
        "video_height": height,
        "frames_with_face": frames_with_face,
        "duration_seconds": frames_processed / fps,
        "detection_rate": frames_with_face / frames_processed,
        "median_face_width_px": median(face_widths) if face_widths else None,
        "median_face_height_px": median(face_heights) if face_heights else None,
        "coverage_by_second": coverage_by_second,
        "sample_frames": sample_frames,
    }
