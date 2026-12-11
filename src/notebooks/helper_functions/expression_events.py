"""Explore sustained changes in MediaPipe blendshape scores."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from statistics import median

import pyarrow as pa
import pyarrow.parquet as pq


DEFAULT_SIGNAL_GROUPS = {
    "jaw_open": ("jawOpen",),
    "mouth_smile": ("mouthSmileLeft", "mouthSmileRight"),
    "mouth_frown": ("mouthFrownLeft", "mouthFrownRight"),
    "brow_down": ("browDownLeft", "browDownRight"),
    "eye_blink": ("eyeBlinkLeft", "eyeBlinkRight"),
    "eye_squint": ("eyeSquintLeft", "eyeSquintRight"),
    "brow_raise": ("browInnerUp", "browOuterUpLeft", "browOuterUpRight"),
    "brow_asymmetry": ("browOuterUpLeft", "browOuterUpRight"),
    "lip_press": ("mouthPressLeft", "mouthPressRight"),
    "lip_pucker": ("mouthPucker",),
    "mouth_corner": ("mouthLeft", "mouthRight", "mouthDimpleLeft", "mouthDimpleRight"),
    "jaw_lateral": ("jawLeft", "jawRight"),
    "nose_wrinkle": ("noseSneerLeft", "noseSneerRight"),
    "gaze_left": ("eyeLookOutLeft", "eyeLookInRight"),
    "gaze_right": ("eyeLookInLeft", "eyeLookOutRight"),
    "gaze_up": ("eyeLookUpLeft", "eyeLookUpRight"),
    "gaze_down": ("eyeLookDownLeft", "eyeLookDownRight"),
}

DEFAULT_THRESHOLDS = {signal: .35 for signal in DEFAULT_SIGNAL_GROUPS}
DEFAULT_THRESHOLDS.update({"lip_press": .48, "lip_pucker": .60, "eye_blink": .55,
                           "gaze_left": .42, "gaze_right": .42,
                           "gaze_up": .42, "gaze_down": .42, "eye_squint": .45})
MINIMUM_DURATIONS = {"lip_press": .55, "lip_pucker": .40, "eye_blink": .06,
                     "gaze_left": .15, "gaze_right": .15,
                     "gaze_up": .15, "gaze_down": .15}


def summarize_eye_events(events, timestamps_ms, valid, *, slow_seconds=0.5,
                         cluster_gap_ms=750, minimum_blinks=3):
    """Group distinct short closures; preserve longer closures as separate candidates."""
    result, cluster = [], []
    def flush():
        if len(cluster) >= minimum_blinks:
            peak = max(cluster, key=lambda e: e['peak_score'])
            result.append({**peak, 'signal': 'rapid_blinks', 'start_ms': cluster[0]['start_ms'],
                           'end_ms': cluster[-1]['end_ms'], 'blink_count': len(cluster),
                           'duration_seconds': (cluster[-1]['end_ms']-cluster[0]['start_ms'])/1000})
        cluster.clear()
    for event in events:
        if event['duration_seconds'] >= slow_seconds:
            flush()
            result.append({**event, 'signal': 'prolonged_eye_closure', 'blink_count': 1})
            continue
        if cluster:
            previous = cluster[-1]['end_ms']
            gap = event['start_ms'] - previous
            missing = any(not v for t,v in zip(timestamps_ms,valid) if previous < t < event['start_ms'])
            if gap > cluster_gap_ms or missing:
                flush()
        cluster.append(event)
    flush()
    return result


def _smooth_valid_runs(values: list[float | None], window_frames: int) -> list[float | None]:
    """Apply a centered moving average without smoothing across missing-face gaps."""
    smoothed: list[float | None] = [None] * len(values)
    radius = max(0, window_frames // 2)
    index = 0
    while index < len(values):
        if values[index] is None:
            index += 1
            continue
        run_start = index
        while index < len(values) and values[index] is not None:
            index += 1
        run_end = index
        for current in range(run_start, run_end):
            left = max(run_start, current - radius)
            right = min(run_end, current + radius + 1)
            smoothed[current] = sum(values[left:right]) / (right - left)
    return smoothed


def _find_events(
    scores: list[float | None],
    timestamps_ms: list[int],
    categories: list[str | None],
    *,
    signal: str,
    threshold: float,
    release_threshold: float,
    minimum_duration_seconds: float,
    frame_period_ms: float,
) -> list[dict]:
    events = []
    start_index = None
    peak_index = None

    def finish(end_index: int) -> None:
        nonlocal start_index, peak_index
        if start_index is None or peak_index is None or end_index < start_index:
            start_index = None
            peak_index = None
            return
        duration_seconds = (
            timestamps_ms[end_index] - timestamps_ms[start_index] + frame_period_ms
        ) / 1000
        if duration_seconds >= minimum_duration_seconds:
            events.append(
                {
                    "signal": signal,
                    "start_ms": timestamps_ms[start_index],
                    "end_ms": timestamps_ms[end_index],
                    "duration_seconds": duration_seconds,
                    "peak_score": scores[peak_index],
                    "threshold": threshold,
                    "peak_category": categories[peak_index],
                }
            )
        start_index = None
        peak_index = None

    for index, score in enumerate(scores):
        if score is None:
            if start_index is not None:
                finish(index - 1)
            continue
        if start_index is None:
            if score >= threshold:
                start_index = index
                peak_index = index
            continue
        if score > scores[peak_index]:
            peak_index = index
        if score < release_threshold:
            finish(index - 1)

    if start_index is not None:
        finish(len(scores) - 1)
    return events


def explore_blendshape_events(
    input_path: Path | str,
    output_dir: Path | str | None = None,
    *,
    thresholds: dict[str, float] | None = None,
    signal_groups: dict[str, tuple[str, ...]] | None = None,
    smoothing_window_seconds: float = 0.1,
    minimum_event_duration_seconds: float = 0.15,
    release_ratio: float = 0.85,
) -> dict:
    """Smooth selected blendshape signals, flag candidate events, and save Parquet.

    These thresholded intervals are exploratory movement-signal candidates. They
    are not validated expression labels or emotion classifications.
    """
    source_path = Path(input_path).expanduser().resolve(strict=True)
    groups = signal_groups or DEFAULT_SIGNAL_GROUPS
    thresholds = thresholds if thresholds is not None else {s: DEFAULT_THRESHOLDS.get(s,.40) for s in groups}
    if smoothing_window_seconds < 0 or minimum_event_duration_seconds < 0:
        raise ValueError("Smoothing and minimum event duration must be non-negative.")
    if not 0 < release_ratio <= 1:
        raise ValueError("release_ratio must be greater than 0 and at most 1.")
    if set(thresholds) != set(groups):
        raise ValueError("Provide exactly one threshold for each configured signal group.")
    if any(not 0 <= threshold <= 1 for threshold in thresholds.values()):
        raise ValueError("Blendshape thresholds must be between 0 and 1.")

    required_columns = [
        "video_file",
        "video_sha256",
        "model_sha256",
        "frame_index",
        "timestamp_ms",
        "source_fps",
        "face_detected",
        "blendshapes",
    ]
    optional_columns = [
        "subject_id",
        "subject_name",
        "subject_slug",
        "video_id",
        "run_id",
        "source_video_relative_path",
    ]
    available_columns = set(pq.read_schema(source_path).names)
    table = pq.read_table(
        source_path,
        columns=required_columns + [
            column for column in optional_columns if column in available_columns
        ],
    )
    rows = table.to_pylist()
    if not rows:
        raise ValueError(f"No frame rows found in {source_path.name}.")

    available_categories = {
        item["category_name"]
        for row in rows
        for item in (row["blendshapes"] or [])
    }
    missing_categories = sorted(
        {category for members in groups.values() for category in members}
        - available_categories
    )
    if missing_categories:
        raise ValueError(
            "The selected Parquet file is missing expected blendshape categories: "
            + ", ".join(missing_categories)
        )

    timestamps_ms = [int(row["timestamp_ms"]) for row in rows]
    fps = float(rows[0]["source_fps"])
    if fps <= 0:
        raise ValueError("The Parquet file has an invalid source frame rate.")
    window_frames = max(1, round(fps * smoothing_window_seconds))
    frame_period_ms = 1000 / fps
    raw_categories = sorted({category for members in groups.values() for category in members})
    category_scores = {category: [] for category in raw_categories}
    raw_signals = {signal: [] for signal in groups}
    peak_categories = {signal: [] for signal in groups}

    for row in rows:
        scores = {
            item["category_name"]: float(item["score"])
            for item in (row["blendshapes"] or [])
        }
        detected = bool(row["face_detected"])
        for category in raw_categories:
            category_scores[category].append(scores.get(category) if detected else None)
        for signal, members in groups.items():
            present = [(category, scores[category]) for category in members if category in scores]
            if detected and present:
                category, value = max(present, key=lambda item: item[1])
                if signal.startswith('gaze_'):
                    if len(present) != len(members) or max(scores.get('eyeBlinkLeft', 0), scores.get('eyeBlinkRight', 0)) >= 0.5:
                        raw_signals[signal].append(None)
                        peak_categories[signal].append(None)
                        continue
                    value = sum(v for _, v in present) / len(present)
                if signal == 'brow_asymmetry' and len(present) == 2:
                    value = abs(present[0][1] - present[1][1])
                if signal == 'lip_press':
                    if len(present) != 2 or scores.get('jawOpen', 0) > .30:
                        raw_signals[signal].append(None)
                        peak_categories[signal].append(None)
                        continue
                    value = sum(v for _,v in present)/2
                raw_signals[signal].append(value)
                peak_categories[signal].append(category)
            else:
                raw_signals[signal].append(None)
                peak_categories[signal].append(None)

    smoothed_signals = {
        signal: _smooth_valid_runs(values, window_frames)
        for signal, values in raw_signals.items()
    }
    active_signals = {}
    events = []
    for signal, scores in smoothed_signals.items():
        baseline = median([v for v in scores if v is not None]) if any(v is not None for v in scores) else 0
        threshold = min(0.95, max(thresholds[signal], baseline + 0.14)) if signal != 'eye_blink' else thresholds[signal]
        release_threshold = threshold * (max(release_ratio,.88) if signal in ('lip_press','lip_pucker') else release_ratio)
        signal_events = _find_events(
            raw_signals[signal] if signal == 'eye_blink' else scores,
            timestamps_ms,
            peak_categories[signal],
            signal=signal,
            threshold=threshold,
            release_threshold=release_threshold,
            minimum_duration_seconds=MINIMUM_DURATIONS.get(signal, minimum_event_duration_seconds),
            frame_period_ms=frame_period_ms,
        )
        if signal == 'eye_blink':
            events.extend(summarize_eye_events(signal_events, timestamps_ms, [v is not None for v in scores]))
        else:
            events.extend(signal_events)
        active = [False] * len(rows)
        for event in signal_events:
            start = next(i for i, timestamp in enumerate(timestamps_ms) if timestamp == event["start_ms"])
            end = next(i for i, timestamp in enumerate(timestamps_ms) if timestamp == event["end_ms"])
            for index in range(start, end + 1):
                active[index] = True
        active_signals[signal] = active

    if all(name in raw_signals for name in ('gaze_left','gaze_right','gaze_up','gaze_down')):
        gaze = []
        for left,right,up,down in zip(*(raw_signals[name] for name in ('gaze_left','gaze_right','gaze_up','gaze_down'))):
            gaze.append((right-left, down-up) if None not in (left,right,up,down) else None)
        lag = max(1, round(fps * .15))
        shifts = [None] * len(gaze)
        for i in range(lag, len(gaze)):
            if all(v is not None for v in gaze[i-lag:i+1]):
                dx = gaze[i][0] - gaze[i-lag][0]
                dy = gaze[i][1] - gaze[i-lag][1]
                shifts[i] = min(1.0, (dx*dx+dy*dy)**.5)
        events.extend(_find_events(shifts, timestamps_ms, ['eye-direction score change']*len(shifts),
                                  signal='rapid_gaze_shift', threshold=.50, release_threshold=.33,
                                  minimum_duration_seconds=.09, frame_period_ms=frame_period_ms))

    video_file = rows[0]["video_file"]
    video_sha256 = rows[0]["video_sha256"]
    model_sha256 = rows[0]["model_sha256"]
    subject_slug = rows[0].get("subject_slug") or source_path.parents[3].name
    subject_id = rows[0].get("subject_id") or f"subject-{subject_slug}"
    subject_name = rows[0].get("subject_name") or subject_slug.replace("-", " ").title()
    video_id = rows[0].get("video_id") or source_path.parents[1].name
    face_landmark_run_id = rows[0].get("run_id") or source_path.stem
    source_video_relative_path = rows[0].get("source_video_relative_path") or (
        f"{subject_name}/{video_file}"
    )
    destination = (Path(output_dir).expanduser() if output_dir is not None else
                   next(p.parent for p in source_path.parents if p.name == 'face_landmarks') / 'expression_signals')
    from behavioral_signal_analysis.analysis.run_retention import new_run_id
    expression_run_id = new_run_id(destination)
    from .head_motion import measure_head_motion
    head_rows, head_events = measure_head_motion(source_path, fps)
    events.extend(head_events)
    directional_signals = ('gaze_left','gaze_right','gaze_up','gaze_down')
    # Count long directional intervals once, under a more specific label.
    for event in events:
        if event['signal'] in directional_signals and event['duration_seconds'] >= 1.5:
            direction = event['signal'].removeprefix('gaze_')
            event['peak_category'] = f'{direction} direction estimate · {event["peak_category"]}'
            event['signal'] = 'sustained_gaze'
    if all(s in smoothed_signals for s in directional_signals) and len(head_rows) == len(rows):
        yaws = _smooth_valid_runs([r['yaw_proxy_deg'] for r in head_rows],window_frames)
        pitches = _smooth_valid_runs([r['pitch_proxy_deg'] for r in head_rows],window_frames)
        scores = []
        for index,(yaw,pitch) in enumerate(zip(yaws,pitches)):
            eye = [smoothed_signals[s][index] for s in directional_signals]
            if yaw is None or pitch is None or any(v is None for v in eye):
                scores.append(None)
            elif abs(yaw) <= 16 and abs(pitch) <= 18:
                scores.append(1-max(eye))
            else:
                scores.append(0.0)
        events.extend(_find_events(scores,timestamps_ms,['near-frontal head and low eye-direction scores']*len(scores),
                                  signal='camera_facing_gaze',threshold=.75,release_threshold=.70,
                                  minimum_duration_seconds=.65,frame_period_ms=frame_period_ms))
    base_fields = [
        ("video_file", pa.string()),
        ("video_sha256", pa.string()),
        ("model_sha256", pa.string()),
        ("subject_id", pa.string()),
        ("subject_name", pa.string()),
        ("subject_slug", pa.string()),
        ("video_id", pa.string()),
        ("face_landmark_run_id", pa.string()),
        ("expression_run_id", pa.string()),
        ("source_video_relative_path", pa.string()),
        ("frame_index", pa.int64()),
        ("timestamp_ms", pa.int64()),
        ("face_detected", pa.bool_()),
    ]
    frame_fields = base_fields + [(f"raw__{name}", pa.float32()) for name in raw_categories]
    for signal in groups:
        frame_fields.extend(
            [
                (f"{signal}_score_raw", pa.float32()),
                (f"{signal}_score_smoothed", pa.float32()),
                (f"{signal}_candidate_event", pa.bool_()),
            ]
        )
    frame_schema = pa.schema(frame_fields)
    frame_rows = []
    for index, row in enumerate(rows):
        frame_row = {
            "video_file": row["video_file"],
            "video_sha256": row["video_sha256"],
            "model_sha256": row["model_sha256"],
            "subject_id": subject_id,
            "subject_name": subject_name,
            "subject_slug": subject_slug,
            "video_id": video_id,
            "face_landmark_run_id": face_landmark_run_id,
            "expression_run_id": expression_run_id,
            "source_video_relative_path": source_video_relative_path,
            "frame_index": row["frame_index"],
            "timestamp_ms": row["timestamp_ms"],
            "face_detected": row["face_detected"],
        }
        for category in raw_categories:
            frame_row[f"raw__{category}"] = category_scores[category][index]
        for signal in groups:
            frame_row[f"{signal}_score_raw"] = raw_signals[signal][index]
            frame_row[f"{signal}_score_smoothed"] = smoothed_signals[signal][index]
            frame_row[f"{signal}_candidate_event"] = active_signals[signal][index]
        frame_rows.append(frame_row)

    event_schema = pa.schema(
        base_fields
        + [
            ("signal", pa.string()),
            ("start_ms", pa.int64()),
            ("end_ms", pa.int64()),
            ("duration_seconds", pa.float32()),
            ("peak_score", pa.float32()),
            ("threshold", pa.float32()),
            ("peak_category", pa.string()),
            ("blink_count", pa.int32()),
        ]
    )
    event_rows = []
    for event in events:
        event_rows.append(
            {
                "video_file": video_file,
                "video_sha256": video_sha256,
                "model_sha256": model_sha256,
                "subject_id": subject_id,
                "subject_name": subject_name,
                "subject_slug": subject_slug,
                "video_id": video_id,
                "face_landmark_run_id": face_landmark_run_id,
                "expression_run_id": expression_run_id,
                "source_video_relative_path": source_video_relative_path,
                **event,
            }
        )
    destination = (
        Path(output_dir).expanduser()
        if output_dir is not None
        else next(p.parent for p in source_path.parents if p.name == "face_landmarks") / "expression_signals"
    )
    run_dir = destination / expression_run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    frame_output = run_dir / "frame_signals.parquet"
    event_output = run_dir / "candidate_events.parquet"
    pq.write_table(pa.Table.from_pylist(frame_rows, schema=frame_schema), frame_output, compression="zstd")
    pq.write_table(pa.Table.from_pylist(event_rows, schema=event_schema), event_output, compression="zstd")
    if head_rows:
        pq.write_table(pa.Table.from_pylist(head_rows), run_dir / 'head_motion.parquet', compression='zstd')
    from behavioral_signal_analysis.analysis.run_retention import prune_previous_runs
    prune_previous_runs(run_dir)

    return {
        "timestamps_seconds": [timestamp / 1000 for timestamp in timestamps_ms],
        "raw_signals": raw_signals,
        "smoothed_signals": smoothed_signals,
        "active_signals": active_signals,
        "events": event_rows,
        "frame_output": frame_output,
        "event_output": event_output,
        "video_file": video_file,
        "subject_name": subject_name,
        "subject_slug": subject_slug,
        "subject_id": subject_id,
        "video_id": video_id,
        "expression_run_id": expression_run_id,
        "frame_count": len(rows),
        "face_detection_rate": sum(bool(row["face_detected"]) for row in rows) / len(rows),
        "thresholds": thresholds.copy(),
    }
