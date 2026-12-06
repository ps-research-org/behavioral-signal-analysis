"""Extract timestamped, visibility-aware MediaPipe body pose measurements."""

import argparse
import json
from math import atan2, degrees, hypot
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from .run_retention import new_run_id, prune_previous_runs
from .signal_dashboard import PROJECT_ROOT, PROCESSED_SUBJECTS_DIR, load_dashboard_data, _sha256_file


def main():
    import cv2
    import mediapipe as mp
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--analysis',type=Path)
    parser.add_argument('--model',type=Path,default=PROJECT_ROOT/'data/models/pose_landmarker_lite.task')
    parser.add_argument('--sample-hz',type=float,default=10)
    args=parser.parse_args()
    if args.sample_hz<=0:
        parser.error('sample-hz must be positive')
    files=sorted(PROCESSED_SUBJECTS_DIR.rglob('frame_signals.parquet'),key=lambda p:p.stat().st_mtime,reverse=True)
    if not files and args.analysis is None:
        raise SystemExit('Run the facial analysis first.')
    analysis=args.analysis or files[0]
    _,video=load_dashboard_data(analysis)
    options=mp.tasks.vision.PoseLandmarkerOptions(base_options=mp.tasks.BaseOptions(model_asset_path=str(args.model)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,num_poses=1)
    capture=cv2.VideoCapture(str(video))
    fps=capture.get(cv2.CAP_PROP_FPS)
    if not capture.isOpened() or fps<=0:
        capture.release(); raise RuntimeError('Could not decode video')
    stride=max(1,round(fps/args.sample_hz)); rows=[]; previous=None
    try:
        with mp.tasks.vision.PoseLandmarker.create_from_options(options) as model:
            index=0
            while True:
                ok,frame=capture.read()
                if not ok: break
                if index%stride==0:
                    timestamp=round(index*1000/fps)
                    rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)
                    result=model.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB,data=rgb),timestamp)
                    points=result.pose_landmarks[0] if result.pose_landmarks else []
                    landmarks=[{'x':p.x,'y':p.y,'z':p.z,'visibility':p.visibility,'presence':p.presence} for p in points]
                    row={'frame_index':index,'timestamp_ms':timestamp,'pose_detected':bool(points),'landmarks':landmarks,
                         'shoulder_angle_deg':None,'torso_lean_deg':None,'left_wrist_speed':None,'right_wrist_speed':None}
                    if points:
                        def visible(*ids): return all(points[i].visibility>=.6 and 0<=points[i].x<=1 and 0<=points[i].y<=1 for i in ids)
                        a,b=points[11],points[12]
                        if visible(11,12):
                            left,right=sorted((a,b),key=lambda p:p.x)
                            row['shoulder_angle_deg']=degrees(atan2((right.y-left.y)*frame.shape[0],(right.x-left.x)*frame.shape[1]))
                        if visible(11,12,23,24):
                            shoulder=((a.x+b.x)/2,(a.y+b.y)/2)
                            hip=((points[23].x+points[24].x)/2,(points[23].y+points[24].y)/2)
                            row['torso_lean_deg']=degrees(atan2((shoulder[0]-hip[0])*frame.shape[1],(hip[1]-shoulder[1])*frame.shape[0]))
                        if previous:
                            dt=(timestamp-previous[0])/1000
                            for wrist,label in ((15,'left'),(16,'right')):
                                prior=previous[1][wrist]
                                if dt>0 and visible(wrist) and prior['visibility']>=.6:
                                    row[f'{label}_wrist_speed']=hypot(points[wrist].x-prior['x'],points[wrist].y-prior['y'])/dt
                        previous=(timestamp,landmarks)
                    else: previous=None
                    rows.append(row)
                index+=1
    finally: capture.release()
    if not rows: raise RuntimeError('No frames decoded')
    stage=analysis.parents[2]/'body_pose'; output=stage/new_run_id(stage); output.mkdir(parents=True,exist_ok=False)
    point_type=pa.struct([(name,pa.float32()) for name in ('x','y','z','visibility','presence')])
    schema=pa.schema([('frame_index',pa.int64()),('timestamp_ms',pa.int64()),('pose_detected',pa.bool_()),('landmarks',pa.list_(point_type)),
        *[(name,pa.float32()) for name in ('shoulder_angle_deg','torso_lean_deg','left_wrist_speed','right_wrist_speed')]])
    pq.write_table(pa.Table.from_pylist(rows,schema=schema),output/'pose_landmarks.parquet',compression='zstd')
    (output/'manifest.json').write_text(json.dumps({'video_sha256':_sha256_file(video),'model_sha256':_sha256_file(args.model),
        'sample_hz':fps/stride,'scope':'one visible pose; no identity assignment'},indent=2))
    prune_previous_runs(output)
    print(f'Saved {len(rows)} pose samples ({sum(r["pose_detected"] for r in rows)} detected) to {output}')


if __name__=='__main__': main()
