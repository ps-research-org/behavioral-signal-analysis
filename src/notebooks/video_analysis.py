"""Behavioral signal analysis — local video research pipeline.

One entry point coordinates the analysis of a subject's recorded interview:

1. Discover source videos and optionally preview them in a browser.
2. Extract timestamped facial landmarks and blendshape measurements at native frame rate.
3. Flag observable facial movement, estimated gaze, and head gestures.
4. Transcribe speech and optionally distinguish anonymous speakers, then measure acoustics.
5. Extract visible body pose and optional neural speech representations.
6. Align measurements and speech on a shared timeline for the review dashboard.

The original media is kept untouched. Each stage writes its own subject/video run to
the ignored local data directory, and replaces older development runs only after
successful completion. Candidate events are model observations, not emotion labels
or determinations of deception. Use the dashboard and optional plots for review.

Run from the repository root with uv; this file needs no Jupyter kernel.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request

from helper_functions.video import list_source_videos, play_video


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = PROJECT_ROOT / 'data'
SOURCE_DIR = DATA_ROOT / 'source_videos'
PROCESSED_DIR = DATA_ROOT / 'processed' / 'subjects'
MODEL_DIR = DATA_ROOT / 'models'
FACE_MODEL_URL = 'https://huggingface.co/litert-community/MediaPipe-FaceLandmarker/resolve/main/face_landmarker.task'
POSE_MODEL_URL = 'https://huggingface.co/litert-community/MediaPipe-PoseLandmarker-Lite/resolve/main/pose_landmarker_lite.task'


# Model artifacts and video selection

def load_model(filename: str, url: str) -> Path:
    path = MODEL_DIR / filename
    if not path.is_file():
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        print(f'Downloading {filename} ...', flush=True)
        with tempfile.NamedTemporaryFile(dir=MODEL_DIR, suffix='.download', delete=False) as download:
            temporary = Path(download.name)
        try:
            urllib.request.urlretrieve(url, temporary)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return path


def choose_videos(args, videos: list[Path], parser) -> list[Path]:
    if args.all:
        return videos
    if args.video_index is not None:
        if not 0 <= args.video_index < len(videos):
            parser.error('video index is out of range; use --list')
        return [videos[args.video_index]]
    if args.video is not None:
        requested = Path(args.video).expanduser()
        candidate = requested if requested.is_absolute() else SOURCE_DIR / requested
        if candidate.resolve() not in [v.resolve() for v in videos]:
            parser.error('choose an existing source video under its subject folder; use --list')
        return [candidate.resolve()]
    if len(videos) == 1:
        return videos
    parser.error('choose --video-index, --video, or --all; use --list to see available videos')


# Pipeline orchestration and optional diagnostic plots

def run_module(module: str, analysis: Path, options: list[str] | None = None) -> None:
    env = os.environ.copy()
    env['BSA_DATA_DIR'] = str(DATA_ROOT)
    print(f'Running {module} ...', flush=True)
    subprocess.run([sys.executable, '-m', f'behavioral_signal_analysis.{module}',
                    '--analysis', str(analysis), *(options or [])], cwd=PROJECT_ROOT,
                   env=env, check=True)


def save_plots(landmarks: dict, signals: dict) -> None:
    import cv2
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    destination = signals['frame_output'].parent
    coverage = landmarks['coverage_by_second']
    if coverage:
        fig, axis = plt.subplots(figsize=(12, 3))
        axis.plot([t for t, _ in coverage], [v*100 for _, v in coverage])
        axis.set(xlabel='Seconds', ylabel='Frames with detected face (%)', ylim=(0, 105),
                 title='Face detection coverage')
        fig.tight_layout(); fig.savefig(destination/'coverage.png', dpi=140); plt.close(fig)
    specimens = landmarks['sample_frames']
    if specimens:
        fig, axes = plt.subplots(1, len(specimens), figsize=(4*len(specimens), 4), squeeze=False)
        for axis, (timestamp, frame, detected) in zip(axes[0], specimens):
            axis.imshow(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            axis.set_title(f'{timestamp/1000:.1f}s · {"face" if detected else "no face"}'); axis.axis('off')
        fig.tight_layout(); fig.savefig(destination/'landmark_preview.png', dpi=140); plt.close(fig)
    groups = list(signals['raw_signals'])
    fig, axes = plt.subplots(len(groups), 1, figsize=(14, 2*len(groups)), sharex=True, squeeze=False)
    for axis, group in zip(axes[:,0], groups):
        axis.plot(signals['timestamps_seconds'], signals['raw_signals'][group], alpha=.4)
        axis.plot(signals['timestamps_seconds'], signals['smoothed_signals'][group], linewidth=1)
        axis.axhline(signals['thresholds'][group], color='grey', linestyle='--', linewidth=.8)
        axis.fill_between(signals['timestamps_seconds'], 0, 1, where=signals['active_signals'][group],
                          color='orange', alpha=.12)
        axis.set_ylabel(group.replace('_', ' ')); axis.set_ylim(0,1)
    axes[-1,0].set_xlabel('Seconds')
    fig.tight_layout(); fig.savefig(destination/'blendshape_signals.png', dpi=140); plt.close(fig)
    print(f'Diagnostic plots saved to {destination}', flush=True)


def analyze_video(video: Path, *, facial_only: bool, skip_neural: bool,
                  plots: bool, diarization_model: str | None) -> Path:
    from helper_functions.face_landmarks import extract_video_landmarks, sha256_file
    from helper_functions.expression_events import explore_blendshape_events

    print(f'\nAnalyzing {video.relative_to(SOURCE_DIR)}', flush=True)
    face_model = load_model('face_landmarker.task', FACE_MODEL_URL)
    landmarks = extract_video_landmarks(video, face_model, PROCESSED_DIR,
        sha256_file(video), sha256_file(face_model), source_video_dir=SOURCE_DIR,
        progress_callback=lambda n,total: print(f'{n:,}/{total:,} frames', flush=True))
    print(f"Video: {landmarks['video_width']}×{landmarks['video_height']} at {landmarks['source_fps']:.2f} fps; "
          f"duration: {landmarks['duration_seconds']:.2f}s; frames: {landmarks['frames_processed']:,}; "
          f"face coverage: {landmarks['detection_rate']:.1%}", flush=True)
    signals = explore_blendshape_events(landmarks['output_path'])
    analysis = signals['frame_output']
    print(f"Candidate intervals: {len(signals['events'])}; output: {analysis}", flush=True)
    if plots:
        save_plots(landmarks, signals)
    if not facial_only:
        pose_model = load_model('pose_landmarker_lite.task', POSE_MODEL_URL)
        audio_options = ['--diarization-model', diarization_model] if diarization_model else []
        run_module('analysis.audio_transcription', analysis, audio_options)
        run_module('analysis.acoustic_analysis', analysis)
        run_module('analysis.body_pose_analysis', analysis, ['--model', str(pose_model)])
        if not skip_neural:
            for model in ('wav2vec2', 'hubert'):
                run_module('analysis.speech_embeddings', analysis, ['--model', model])
    run_module('analysis.multimodal_timeline', analysis)
    return analysis


# Command-line options

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--list', action='store_true', help='List available source videos and exit.')
    selection.add_argument('--video-index', type=int, help='Select a zero-based index from --list.')
    selection.add_argument('--video', help='Select by subject-relative path, including extension.')
    selection.add_argument('--all', action='store_true', help='Analyze all discovered subject videos.')
    parser.add_argument('--preview', action='store_true', help='Open the selected raw video and exit.')
    parser.add_argument('--review', action='store_true', help='Open the dashboard after analyzing one selected video.')
    parser.add_argument('--port', type=int, default=8765, help='Dashboard port when using --review.')
    parser.add_argument('--facial-only', action='store_true', help='Skip audio, body and neural stages.')
    parser.add_argument('--skip-neural', action='store_true', help='Skip Wav2Vec2 and HuBERT.')
    parser.add_argument('--plots', action='store_true', help='Save local diagnostic plots without Jupyter.')
    parser.add_argument('--diarization-model', help='Optional local Pyannote model directory.')
    args = parser.parse_args()
    videos = [v for v in list_source_videos(SOURCE_DIR) if len(v.relative_to(SOURCE_DIR).parts)>1]
    if args.list or not videos:
        for index, video in enumerate(videos):
            print(f'{index}: {video.relative_to(SOURCE_DIR)}')
        if not videos:
            print(f'Add videos under subject folders in {SOURCE_DIR}')
        return
    selected = choose_videos(args, videos, parser)
    if (args.preview or args.review) and len(selected)!=1:
        parser.error('--preview and --review require one selected video')
    if args.preview:
        play_video(selected[0]); return
    for video in selected:
        analysis = analyze_video(video, facial_only=args.facial_only, skip_neural=args.skip_neural,
                                 plots=args.plots, diarization_model=args.diarization_model)
        print(f'Review output: {analysis}', flush=True)
    if args.review:
        run_module('web.signal_dashboard', analysis, ['--port', str(args.port)])


if __name__ == '__main__':
    main()
