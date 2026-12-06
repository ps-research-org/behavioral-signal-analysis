"""Approximate head orientation changes from the existing 3D face landmarks."""

from math import atan2, degrees, hypot, isfinite
from statistics import median
from pathlib import Path

import pyarrow.parquet as pq


def measure_head_motion(path: Path, fps: float) -> tuple[list[dict], list[dict]]:
    """Estimate relative orientation, not calibrated camera-space head pose."""
    from .expression_events import _find_events, _smooth_valid_runs

    rows = pq.read_table(path, columns=['frame_index', 'timestamp_ms', 'face_landmarks',
                                      'video_width', 'video_height']).to_pylist()
    measurements = []
    for row in rows:
        points = row['face_landmarks'] or []
        angles = None
        if len(points) > 263 and row['video_width'] > 0:
            ratio = row['video_height'] / row['video_width']
            def point(index):
                p = points[index]
                return (p['x'], p['y']*ratio, p['z'])
            def vector(a, b):
                return tuple(y-x for x,y in zip(point(a), point(b)))
            x = vector(33, 263)
            y = vector(10, 152)
            normal = (x[1]*y[2]-x[2]*y[1], x[2]*y[0]-x[0]*y[2], x[0]*y[1]-x[1]*y[0])
            if normal[2] > 1e-7 and x[0] > 0:
                angles = (degrees(atan2(-normal[0], normal[2])),
                          degrees(atan2(-normal[1], hypot(normal[0], normal[2]))),
                          degrees(atan2(x[1], x[0])))
                if not all(isfinite(a) for a in angles):
                    angles = None
        measurements.append({'frame_index': row['frame_index'], 'timestamp_ms': row['timestamp_ms'],
                             'yaw_proxy_deg': angles[0] if angles else None,
                             'pitch_proxy_deg': angles[1] if angles else None,
                             'roll_proxy_deg': angles[2] if angles else None})

    timestamps = [r['timestamp_ms'] for r in measurements]
    events = []
    for axis, directions, angle_threshold in (
        ('yaw', ('head_turn_left', 'head_turn_right'), 15.0),
        ('pitch', ('head_pitch_up', 'head_pitch_down'), 13.0),
        ('roll', ('head_tilt_left', 'head_tilt_right'), 10.0),
    ):
        field = f'{axis}_proxy_deg'
        values = _smooth_valid_runs([r[field] for r in measurements], max(1, round(fps*.15)))
        present = [v for v in values if v is not None]
        if not present:
            continue
        baseline = median(present)
        for row, value in zip(measurements, values):
            row[f'{axis}_relative_deg'] = value-baseline if value is not None else None
        for sign, signal in zip((-1,1), directions):
            scores = [min(1.0, max(0.0, sign*(v-baseline)/(angle_threshold*2)))
                      if v is not None else None for v in values]
            candidates = _find_events(scores, timestamps, [f'{axis} orientation proxy']*len(scores),
                                      signal=signal, threshold=.5, release_threshold=.35,
                                      minimum_duration_seconds=.35, frame_period_ms=1000/fps)
            events.extend(candidates)
    return measurements, events
