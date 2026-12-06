"""Replace earlier local development runs after a successful stage completes."""

import os
import re
from pathlib import Path


SUBJECTS_ROOT = Path(__file__).resolve().parents[2] / 'data' / 'processed' / 'subjects'
RUN_ID = re.compile(r'\d{8}T\d{12}Z')
STAGE_FILES = {
    'face_landmarks': {'landmarks.parquet', 'landmarks.parquet.tmp'},
    'expression_signals': {'frame_signals.parquet', 'candidate_events.parquet', 'head_motion.parquet'},
    'audio': {'transcript.parquet', 'words.parquet', 'timeline.parquet', 'manifest.json'},
    'openface': {'action_units.parquet', 'manifest.json'},
}
REQUIRED_FILES = {
    'face_landmarks': {'landmarks.parquet'},
    'expression_signals': {'frame_signals.parquet', 'candidate_events.parquet'},
    'audio': {'transcript.parquet', 'words.parquet', 'timeline.parquet', 'manifest.json'},
    'openface': {'action_units.parquet', 'manifest.json'},
}


def prune_previous_runs(keep: Path) -> int:
    """Remove only recognized earlier run directories in the same local video stage."""
    if os.environ.get('BSA_KEEP_RUN_HISTORY') == '1':
        return 0
    keep = keep.resolve(strict=True)
    try:
        parts = keep.relative_to(SUBJECTS_ROOT.resolve()).parts
    except ValueError:
        return 0
    if len(parts) != 5 or parts[1] != 'videos' or parts[3] not in STAGE_FILES:
        return 0
    stage = parts[3]
    if not RUN_ID.fullmatch(keep.name) or not all((keep / f).is_file() for f in REQUIRED_FILES[stage]):
        return 0
    removed = 0
    for candidate in sorted(keep.parent.iterdir()):
        if (candidate == keep or candidate.name >= keep.name or
                candidate.is_symlink() or not candidate.is_dir() or not RUN_ID.fullmatch(candidate.name)):
            continue
        files = list(candidate.iterdir())
        if any(f.is_symlink() or not f.is_file() or f.name not in STAGE_FILES[stage] for f in files):
            continue
        for file in files:
            file.unlink()
        candidate.rmdir()
        removed += 1
    return removed
