"""Optional OpenFace 3 action-unit extraction using locally supplied model weights."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import json

import pyarrow as pa
import pyarrow.parquet as pq

from .signal_dashboard import PROCESSED_SUBJECTS_DIR, load_dashboard_data, _sha256_file


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--weights', type=Path, required=True)
    parser.add_argument('--analysis', type=Path)
    parser.add_argument('--stride', type=int, default=1)
    args = parser.parse_args()
    if args.stride < 1:
        parser.error('--stride must be positive')
    import cv2
    from openface.face_detection import FaceDetector
    from openface.multitask_model import MultitaskPredictor

    files = sorted(PROCESSED_SUBJECTS_DIR.rglob('frame_signals.parquet'),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    if not files and args.analysis is None:
        raise SystemExit('Run src/notebooks/video_analysis.py first.')
    analysis = args.analysis or files[0]
    _, video = load_dashboard_data(analysis)
    detection_weights = args.weights / 'Alignment_RetinaFace.pth'
    au_weights = args.weights / 'MTL_backbone.pth'
    detector = FaceDetector(str(detection_weights), device='cpu')
    predictor = MultitaskPredictor(str(au_weights), device='cpu')
    capture = cv2.VideoCapture(str(video))
    fps = capture.get(cv2.CAP_PROP_FPS)
    if not capture.isOpened() or fps <= 0:
        capture.release()
        raise RuntimeError('Could not open source video')
    rows = []
    try:
        with TemporaryDirectory() as temporary:
            image = Path(temporary) / 'frame.jpg'
            index = 0
            while True:
                ok, frame = capture.read()
                if not ok:
                    break
                if index % args.stride == 0:
                    cv2.imwrite(str(image), frame)
                    face, _ = detector.get_face(str(image))
                    values = None
                    if face is not None:
                        _, _, au = predictor.predict(face)
                        values = au.detach().cpu().flatten().tolist()
                    rows.append({'frame_index': index, 'timestamp_ms': round(index*1000/fps),
                                 'face_detected': face is not None, 'action_unit_outputs': values})
                index += 1
    finally:
        capture.release()
    from .run_retention import new_run_id
    run_id = new_run_id(analysis.parents[2] / 'openface')
    output = analysis.parents[2] / 'openface' / run_id
    output.mkdir(parents=True, exist_ok=False)
    schema = pa.schema([('frame_index',pa.int64()),('timestamp_ms',pa.int64()),
                        ('face_detected',pa.bool_()),('action_unit_outputs',pa.list_(pa.float32()))])
    pq.write_table(pa.Table.from_pylist(rows,schema=schema), output/'action_units.parquet')
    (output/'manifest.json').write_text(json.dumps({'model':'OpenFace 3','video_sha256':_sha256_file(video),
        'detector_sha256':_sha256_file(detection_weights),'predictor_sha256':_sha256_file(au_weights),
        'stride':args.stride,'run_id':run_id},indent=2))
    from .run_retention import prune_previous_runs
    prune_previous_runs(output)
    print(f'Saved {len(rows)} action-unit output vectors under {output}')


if __name__ == '__main__':
    main()
