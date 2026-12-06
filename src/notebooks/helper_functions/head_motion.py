"""Approximate head orientation changes from the existing 3D face landmarks."""

from math import atan2, degrees, hypot, isfinite
from statistics import median
from pathlib import Path

import pyarrow.parquet as pq


def reversal_events(values, timestamps, signal, amplitude):
    """Flag a substantial excursion followed by an opposite return in a continuous track."""
    events=[]
    start=0
    while start<len(values):
        if values[start] is None:
            start+=1; continue
        end=start+1
        while end<len(values) and values[end] is not None:
            end+=1
        pivots=[start]; direction=0; extreme=start
        for i in range(start+1,end):
            if direction==0:
                if abs(values[i]-values[extreme])>=amplitude:
                    direction=1 if values[i]>values[extreme] else -1; extreme=i
            elif direction*(values[i]-values[extreme])>0:
                extreme=i
            elif direction*(values[extreme]-values[i])>=amplitude:
                pivots.append(extreme); direction=-direction; extreme=i
        if extreme!=pivots[-1]: pivots.append(extreme)
        for a,b,c in zip(pivots,pivots[1:],pivots[2:]):
            first=values[b]-values[a]; second=values[c]-values[b]
            duration=timestamps[c]-timestamps[a]
            if (first*second<0 and min(abs(first),abs(second))>=amplitude and
                300<=duration<=1800 and timestamps[b]-timestamps[a]>=100 and
                timestamps[c]-timestamps[b]>=100 and abs(values[c]-values[a])<=abs(first)*.75):
                score=min(1.0,min(abs(first),abs(second))/25)
                event={'signal':signal,'start_ms':timestamps[a],'end_ms':timestamps[c],
                       'duration_seconds':duration/1000,'peak_score':score,'threshold':amplitude/25,
                       'peak_category':'head orientation reversal proxy'}
                if events and event['start_ms']<=events[-1]['end_ms']:
                    previous=events[-1]; previous['end_ms']=event['end_ms']
                    previous['duration_seconds']=(previous['end_ms']-previous['start_ms'])/1000
                    previous['peak_score']=max(previous['peak_score'],score)
                else: events.append(event)
        start=end
    return events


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
        ('yaw', ('head_turn_left', 'head_turn_right'), 13.5),
        ('pitch', ('head_pitch_up', 'head_pitch_down'), 11.5),
        ('roll', ('head_tilt_left', 'head_tilt_right'), 9.0),
    ):
        field = f'{axis}_proxy_deg'
        values = _smooth_valid_runs([r[field] for r in measurements], max(1, round(fps*.15)))
        present = [v for v in values if v is not None]
        if not present:
            continue
        baseline = median(present)
        for row, value in zip(measurements, values):
            row[f'{axis}_relative_deg'] = value-baseline if value is not None else None
        if axis in ('yaw','pitch'):
            events.extend(reversal_events(values,timestamps,'head_shake' if axis=='yaw' else 'head_nod',
                                          10.0 if axis=='yaw' else 8.0))
        for sign, signal in zip((-1,1), directions):
            scores = [min(1.0, max(0.0, sign*(v-baseline)/(angle_threshold*2)))
                      if v is not None else None for v in values]
            candidates = _find_events(scores, timestamps, [f'{axis} orientation proxy']*len(scores),
                                      signal=signal, threshold=.5, release_threshold=.35,
                                      minimum_duration_seconds=.25, frame_period_ms=1000/fps)
            events.extend(candidates)
    return measurements, events
