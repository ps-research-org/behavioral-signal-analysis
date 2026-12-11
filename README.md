# Behavioral Signal Analysis

A Python research project for exploring observable behavioral measurements in local video, synchronized with audio, transcripts, and visible body movements.

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)

## Local setup

```bash
uv sync --group dev --group vision --group audio --group acoustic --group neural
uv run --group vision --group audio --group acoustic --group neural python src/notebooks/video_analysis.py --list
```

Add each video under a subject folder in `data/source_videos/`. The `--list` command prints the relative paths and zero-based indices. The entire processing pipeline is in `src/notebooks/video_analysis.py`, a regular Python file with no Jupyter requirement.

```bash
# Preview the first video without analyzing it
uv run --group vision python src/notebooks/video_analysis.py --video-index 0 --preview

# Analyze one video and open its review dashboard
uv run --group vision --group audio --group acoustic --group neural python src/notebooks/video_analysis.py --video-index 0 --review

# Analyze every video under the subject folders
uv run --group vision --group audio --group acoustic --group neural python src/notebooks/video_analysis.py --all
```

Use `--video 'Subject Name/video.mp4'` to select by path. Add `--skip-neural` to omit Wav2Vec2 and HuBERT; `--facial-only` to run landmark and movement extraction without new audio/body measurements; `--plots` to save diagnostic PNGs; and `--diarization-model /path/to/model` if the optional local speaker model is available. The standard MediaPipe models download automatically into `data/models/` when missing. Local processing does not upload media or write to Databricks.

## Deploy the review dashboard to Railway

Railway detects the root `Dockerfile` and `railway.json` when the repository's `main` branch is connected. The image installs the locked Python review dependencies; it does not run the local analysis models during startup. The service listens on Railway's injected `PORT`, binds to `0.0.0.0`, and responds to `/health` even if no research data has been attached.

In the Railway service:

1. Set `BSA_DASHBOARD_PASSWORD` to a strong password in **Variables**. Optionally set `BSA_DASHBOARD_USERNAME` (default: `research`). The browser will request these credentials before serving the catalog, video, or analysis data.
2. Ensure the service source is the repository root; clear any old custom start command so Railway uses the Dockerfile's command (`python -m behavioral_signal_analysis.web.hosted_dashboard`). Generate an HTTPS domain under **Settings → Networking**.
3. Attach a persistent volume at `/data` (the image's default `BSA_DATA_DIR`). The application also supports overriding `BSA_DATA_DIR` with another mount path.
4. Upload the desired source videos and the corresponding processed files to that volume using Railway's volume file tools. Preserve the existing relative paths, such as `source_videos/<subject>/<video>.mp4` and `processed/subjects/<subject_slug>/videos/<video_id>/...`. Raw media, model weights, and generated data are excluded from GitHub and the Docker build. Upload only data you have permission to store on the hosted service.

The hosted subject library discovers completed expression analysis files and opens the latest run for each video. A newly started service without files displays a setup message after authentication instead of crashing. The local development dashboard continues to support its existing per-video launch command.

See [Railway Dockerfiles](https://docs.railway.com/builds/dockerfiles), [healthchecks](https://docs.railway.com/deployments/healthchecks), and [volumes](https://docs.railway.com/volumes) for platform configuration.

## Open an existing analysis

To review previously generated results without running the pipeline again, start from the project root:

```bash
(cd frontend && npm ci && npm run build)
uv run python -m behavioral_signal_analysis.web.signal_dashboard
```

The local dashboard opens the latest analysis. Total detections and counts by type update as playback advances or the user seeks. Detections appear in a newest-first event stream. Clicking an event plays the preceding utterance. The dashboard runs on `127.0.0.1` and does not upload video or analysis data.

## Audio transcription

```bash
uv sync --group dev --group vision --group audio
uv run --group audio --group vision python -m behavioral_signal_analysis.analysis.audio_transcription
```

The first transcription downloads the Faster Whisper model (`small.en` by default). It processes the latest analyzed local video on CPU, storing `transcript.parquet`, `words.parquet`, and `manifest.json` under the video's `audio/<run_id>/` folder. The dashboard reads the latest matching transcript and displays subtitles and the five seconds of speech before each candidate event. Transcript text and word timings should be checked against playback.

The event stream uses the nearest preceding utterance (up to 20 seconds long, separated by punctuation, speech gaps, or speaker changes), and shows the elapsed time between that speech and the event. This is temporal context only. Click the event to replay from that utterance's start.

Optional speaker diarization uses the locally downloaded [pyannote Community-1 model](https://huggingface.co/pyannote/speaker-diarization-community-1) with `--diarization-model /path/to/model` in an environment with `pyannote.audio` installed. The model requires accepting its access conditions before downloading; speaker labels are anonymous until manually mapped to speakers.

The expanded movement analysis flags brow raising/lowering/asymmetry, squinting, lip movements, jaw movements and nose wrinkling. Non-blink thresholds use the clip median plus a configurable threshold floor; ordinary blink intervals remain in frame flags, while the event feed shows short closure clusters (at least three, separated by no more than 750 ms) and closures lasting at least 500 ms. These are exploratory settings, not validated microexpression classifications.

The middle-ground movement profile uses a 0.35 score floor for most movements, 150 ms minimum duration and a 0.14 deviation from the clip median. Lip compression uses a bilateral mean score of at least 0.48 and a continuous interval of at least 550 ms, excluding more open-jaw frames; lip pursing requires 0.60 and 400 ms. Eye-direction candidates have separate thresholds and frames with closed eyes are excluded. `head_motion.parquet` stores approximate yaw, pitch and roll proxies derived from the 3D landmarks, with changes referenced to the clip median. Head lowering is an orientation candidate only; these measurements cannot independently establish chin tucking or exact gaze targets. Review the remaining intervals against the footage before tuning further.

Head nod and shake candidates flag a measurable pitch or yaw excursion followed by an opposite return, respectively. Directional gaze intervals of at least 1.5 seconds are labeled sustained gaze. Camera-facing candidates require near-frontal head orientation and low directional eye scores for 650 ms or longer; the estimator cannot establish exact eye contact. The existing movement thresholds are independent of these additional event types.

New landmark runs use `face_landmarks/<run_id>/landmarks.parquet`. Existing landmark files remain readable. Expression results retain the short `frame_signals.parquet` and `candidate_events.parquet` names inside their run folders. Local development retains only the latest successful run per video and analysis stage; earlier recognized runs are deleted after replacement succeeds. Set `BSA_KEEP_RUN_HISTORY=1` before running an analysis to retain history. Raw videos and other stages are unaffected.

## Additional model evaluation

### Acoustic, body and combined analysis

Install the acoustic libraries with `uv sync --group vision --group audio --group acoustic`. Run the modules individually with `uv run --group vision --group audio --group acoustic python -m behavioral_signal_analysis.analysis.<module> --analysis <path-to-frame_signals.parquet>`:

- `acoustic_analysis`: openSMILE eGeMAPS low-level descriptors (pitch, jitter, shimmer, formants, spectral measures), Parselmouth pitch, Librosa MFCCs, RMS level, spectral entropy, and transcript timing/fillers. Reports one-second windows and clip medians; anonymous speaker baselines are included if diarized words are available. Pitch is missing when unvoiced; the audio level is recording-relative.
- `body_pose_analysis`: MediaPipe Pose Landmarker Lite; save the model from the [official documentation](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker) as `data/models/pose_landmarker_lite.task`. Stores visible body landmarks, shoulder/torso orientation proxies and wrist movement measures at approximately 10 samples per second.
- `multimodal_timeline`: joins facial candidate event counts, body measures, acoustic measurements and words on a shared one-second timeline. The SQL definition `multimodal_windows.sql` is ready for eventual ingestion, but no database upload is performed.

The review dashboard shows shoulder and torso angle above the video; four synchronized audio graphs appear below the subtitles, with a rolling eight-second window and a readable chronological word strip under each graph. The current word is highlighted and each word can seek to its timestamp. All new runs use `YYYY_MM_DD_HH_MM_SS` (UTC), with microseconds appended only if needed to avoid collisions.

Every detection and measurement card includes an information button. Torso lean is unavailable in cropped footage when both shoulder and hip landmarks are not visible; the card labels those samples as not visible and its information button reports clip coverage.

### Optional neural speech representations

Install with `uv sync --group vision --group audio --group acoustic --group neural`, then run `uv run --group neural --group audio --group vision python -m behavioral_signal_analysis.analysis.speech_embeddings --model wav2vec2 --analysis <path-to-frame_signals.parquet>` (or `--model hubert`). The [Wav2Vec2](https://huggingface.co/docs/transformers/model_doc/wav2vec2) and [HuBERT](https://huggingface.co/docs/transformers/model_doc/hubert) base models produce pooled raw speech vectors for two-second windows, without a classifier. They are not interpreted by the dashboard.

Acoustic and body measurements are descriptive signals. Their variation can reflect recording conditions, speech content, posture and other factors; they are not validated deception or mental-state labels.

The optional `behavioral_signal_analysis.analysis.openface_analysis` module provides a separate path for [OpenFace 3.0](https://github.com/CMU-MultiComp-Lab/OpenFace-3.0) action-unit measurements. Install the upstream `openface-test` package and obtain the official `Alignment_RetinaFace.pth` and `MTL_backbone.pth` weights in a compatible environment, then run the module with `--weights /path/to/weights`. It saves raw output vectors and frame timestamps to `openface/<run_id>/action_units.parquet`; the manifest records weights hashes. This experimental adapter requires validation against the upstream package before use. Compare model outputs with manually annotated observable movements before assigning named action units or reporting accuracy.

Reusable analysis helpers live in `src/notebooks/helper_functions/`. The landmark extraction helper writes local Parquet output only. The analysis script does not use the SQLite registry, upload video data, or write to Databricks.

## Data foundation for later phases

The SQLite video and analysis-run registry remains available in `src/behavioral_signal_analysis/cache/`. Databricks DDL in `src/sql/ddl/` defines subjects, subject-linked videos, analysis runs, and a subject/video summary view for browsing. The local analysis script and dashboard read ignored Parquet files directly; they do not write to the database. The Databricks bundle retains isolated development and production schemas that follow the `psychology-research-lab` layout.

## Layout

```text
configs/                         Environment-specific Databricks settings
src/behavioral_signal_analysis/  Python registry and configuration package
src/notebooks/video_analysis.py  Regular Python analysis entry point
src/notebooks/helper_functions/  Reusable analysis utilities
src/sql/ddl/tables/              Delta table definitions
src/sql/ddl/views/               Research-facing views
data/source_videos/<subject>/    Local source videos; ignored by Git
data/processed/subjects/         Subject- and video-scoped analysis outputs; ignored by Git
tests/                           Foundation tests
databricks.yml                   Databricks Asset Bundle targets
```

## Research branch local preview

Run the dashboard from the root of the research worktree. Point
`BSA_DATA_DIR` at your existing local data to review previously processed
videos. This preview uses a local password and listens on loopback.

```bash
uv sync --locked
(cd frontend && npm ci && npm run build)
BSA_DATA_DIR="$HOME/dev/behavioral-signal-analysis/data" \
  BSA_LISTEN_HOST=127.0.0.1 PORT=8090 BSA_DASHBOARD_PASSWORD=local-preview \
  uv run --no-sync python -m behavioral_signal_analysis.web.hosted_dashboard
```

Open http://127.0.0.1:8090/ and sign in as `research` with `local-preview`.
Run `uv run --no-sync pytest` from the same checkout. Rebuild with
`(cd frontend && npm run build)` after editing frontend files, then refresh.
The Dockerfile builds the same React frontend and serves it through Python.

## Record an interview and enter truthful answers

The standalone runner uses local Kokoro narration, macOS `afplay`, and
Tkinter. Install the optional narration dependency and download the [Kokoro
v1.0 model and voices](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.1)
into `data/models/kokoro/` as `kokoro-v1.0.onnx` and `voices-v1.0.bin`.

```bash
uv sync --group narration
.venv/bin/python -m behavioral_signal_analysis.experiments.question_runner --preview-voice
```

The default is `af_heart`. Try `--voice af_sarah` with the preview command
for another option. The runner renders the question audio before the session
starts, then records the narration settings in the session protocol. Use the
same voice and engine across comparable sessions. To use an installed macOS
voice, add `--macos-voice` and optionally `--voice Samantha`.

Start an
external recorder first. Make sure it captures your voice, the synthesized
questions, and the start and end tones. Do a three-question rehearsal in a
separate temporary directory before recording study sessions.

```bash
rehearsal=$(mktemp -d)
uv run --no-sync python -m behavioral_signal_analysis.experiments.question_runner \
  "$rehearsal" 1 --seed 12345 --rehearsal
uv run --no-sync python -m behavioral_signal_analysis.experiments.answer_review \
  "$rehearsal" 1
```

Press Space or Enter to begin. After the neutral baseline, listen to the
spoken question and answer aloud. By default the runner uses the Mac's default
microphone to advance after audible input followed by three seconds of quiet.
The five-second recovery period still follows. Space or Enter advances manually
if the room is noisy or you want to skip a question. Allow microphone access
if macOS prompts. The runner discards microphone samples and logs an advance
event separately from the actual speech end. For longer thinking pauses, use
`--silence-seconds 5`, or add `--manual-advance` to use the keys only. Use the
same advance settings for comparable sessions. Wait for
the end tone before stopping the recording. The runner saves question order
and event timestamps. It leaves recording to your external recorder.

For a full 35-question session, use the pilot data root and omit `--rehearsal`.
Use a different seed from the rehearsal, then reuse that full-session seed
and voice for all three numbered sessions. Randomize the order of conditions
privately before recording and use a neutral filename such as `recording.mov`.
The experiment protocol is still a draft. Treat recordings made before the
protocol is finalized as practice data.

```bash
pilot=data/experiments/deception_pilot_001
uv run --no-sync python -m behavioral_signal_analysis.experiments.question_runner \
  "$pilot" 1 --seed 84729
uv run --no-sync python -m behavioral_signal_analysis.experiments.answer_review "$pilot" 1
```

Place the video in `sessions/session_001/media/` under the pilot root. Repeat
with session numbers 2 and 3. In the answer editor, enter what is actually
true for each prompt, even if your recorded response was intentionally false.
Each entry saves immediately to that session's `annotations/response_labels.json`.
Press Enter to keep or skip an answer, or rerun the editor to correct it.
Truthful answers are stored separately from the response transcript and intent.

### Synthetic session review

The React build above includes the synthetic session review. Use FFmpeg to generate a short local test clip. It contains color patterns
and the response transcripts are synthetic fixture text.

```bash
mkdir -p data/synthetic_review
ffmpeg -f lavfi -i 'testsrc2=size=640x360:rate=24:duration=12' \
  -c:v libx264 -pix_fmt yuv420p -movflags +faststart data/synthetic_review/synthetic.mp4
export BSA_SYNTHETIC_REVIEW_DIR="$PWD/data/synthetic_review"
```

Start the local dashboard with the settings above, then open the synthetic
session review from the pilot page. Corrections persist in the fixture
directory's SQLite database. The preview endpoints are enabled only when
`BSA_SYNTHETIC_REVIEW_DIR` is set.

See [the pilot scoring algorithm](docs/experiments/deception_pilot_001/ALGORITHM.md)
for calibration, label-free inference, and evaluation commands.

Research recordings and outputs belong under
[`data/experiments/deception_pilot_001/`](data/experiments/deception_pilot_001/README.md).
The general video catalog uses `data/source_videos/` and
`data/processed/subjects/`. Algorithm modules and configuration live in
`src/behavioral_signal_analysis/algorithms/`.

### Prepare recorded pilot responses

With the cached faster-whisper `small.en` model installed locally, run:

```bash
pilot=data/experiments/deception_pilot_001
.venv/bin/python -m behavioral_signal_analysis.experiments.recorded_speech "$pilot"
.venv/bin/python -m behavioral_signal_analysis.experiments.align_responses "$pilot"
```

Each session gets word timestamps and draft response windows under `analysis/`.
The alignment uses recognized spoken questions as clock anchors and rejects
inconsistent matches. Review the proposed windows and transcripts against
the recordings before extracting features. A window without recognized words
needs manual review. Annotation and prediction files are kept separate.
