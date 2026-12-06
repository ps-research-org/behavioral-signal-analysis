"""Build a one-second local research timeline from the latest available stages."""

import argparse
import json
from collections import Counter
from math import ceil
from pathlib import Path
from statistics import mean

import pyarrow as pa
import pyarrow.parquet as pq

from .run_retention import new_run_id, prune_previous_runs
from .signal_dashboard import PROCESSED_SUBJECTS_DIR, load_dashboard_data, _sha256_file


def make_timeline(payload, video_sha256):
    duration_ms = ceil(payload['frames'][-1]['t'] * 1000) + 1
    rows = []
    for start in range(0,duration_ms,1000):
        end=min(start+1000,duration_ms)
        events=Counter(e['signal'] for e in payload['events'] if start<=e['start_ms']<end)
        pose=[p for p in payload['body_pose'] if start<=p['timestamp_ms']<end]
        audio=next((a for a in payload['acoustic'] if a['start_ms']<=start<a['end_ms']),{})
        words=[w for w in payload['words'] if start<=w['end_ms']<end]
        def avg(key):
            vals=[p[key] for p in pose if p.get(key) is not None]
            return mean(vals) if vals else None
        rows.append({'subject_id':payload['subject_id'],'video_id':payload['video_id'],
                     'video_sha256':video_sha256,'start_ms':start,'end_ms':end,
                     'candidate_event_count':sum(events.values()),
                     'event_counts_json':json.dumps(dict(events),sort_keys=True),
                     'transcript_text':''.join(w['text'] for w in words).strip(),
                     **{k:audio.get(k) for k in ('pitch_hz','pitch_std_hz','rms_dbfs','words_per_second')},
                     **{k:avg(k) for k in ('shoulder_angle_deg','torso_lean_deg','left_wrist_speed','right_wrist_speed')}})
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--analysis',type=Path); args=parser.parse_args()
    files=sorted(PROCESSED_SUBJECTS_DIR.rglob('frame_signals.parquet'),key=lambda p:p.stat().st_mtime,reverse=True)
    if not files and args.analysis is None: raise SystemExit('Run facial analysis first.')
    analysis=args.analysis or files[0]; payload,video=load_dashboard_data(analysis)
    digest=_sha256_file(video); rows=make_timeline(payload,digest)
    stage=analysis.parents[2]/'combined'; output=stage/new_run_id(stage); output.mkdir(parents=True,exist_ok=False)
    for row in rows: row['run_id']=output.name
    schema=pa.schema([('subject_id',pa.string()),('video_id',pa.string()),('video_sha256',pa.string()),('run_id',pa.string()),('start_ms',pa.int64()),('end_ms',pa.int64()),
        ('candidate_event_count',pa.int64()),('event_counts_json',pa.string()),('transcript_text',pa.string()),
        *[(k,pa.float64()) for k in ('pitch_hz','pitch_std_hz','rms_dbfs','words_per_second','shoulder_angle_deg','torso_lean_deg','left_wrist_speed','right_wrist_speed')]])
    pq.write_table(pa.Table.from_pylist(rows,schema=schema),output/'timeline.parquet',compression='zstd')
    (output/'manifest.json').write_text(json.dumps({'video_sha256':digest,'facial_analysis':analysis.parent.name,'window_ms':1000},indent=2))
    prune_previous_runs(output); print(f'Saved {len(rows)} synchronized windows to {output}')


if __name__=='__main__': main()
