# Behavioral Signal Analysis

A notebook-first research project for exploring behavioral signals in local video. The current phase checks source-video quality and extracts frame-level facial landmarks locally. Classification datasets and higher-level models will follow.

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)

## Local setup

```bash
uv sync --group dev --group notebook
uv run jupyter lab
```

## Deploy the review dashboard to Railway

Railway detects the root `Dockerfile` and `railway.json` when the repository's `main` branch is connected. The image installs the locked Python review dependencies; it does not run the local analysis models during startup. The service listens on Railway's injected `PORT`, binds to `0.0.0.0`, and responds to `/health` even if no research data has been attached.

In the Railway service:

1. Set `BSA_DASHBOARD_PASSWORD` to a strong password in **Variables**. Optionally set `BSA_DASHBOARD_USERNAME` (default: `research`). The browser will request these credentials before serving the catalog, video, or analysis data.
2. Ensure the service source is the repository root; clear any old custom start command so Railway uses the Dockerfile's command (`python -m behavioral_signal_analysis.hosted_dashboard`). Generate an HTTPS domain under **Settings → Networking**.
3. Attach a persistent volume at `/data` (the image's default `BSA_DATA_DIR`). The application also supports overriding `BSA_DATA_DIR` with another mount path.
4. Upload the desired source videos and the corresponding processed files to that volume using Railway's volume file tools. Preserve the existing relative paths, such as `source_videos/<subject>/<video>.mp4` and `processed/subjects/<subject_slug>/videos/<video_id>/...`. Raw media, model weights, and generated data are excluded from GitHub and the Docker build. Upload only data you have permission to store on the hosted service.

The hosted subject library discovers completed expression analysis files and opens the latest run for each video. A newly started service without files displays a setup message after authentication instead of crashing. The local development dashboard continues to support its existing per-video launch command.

See [Railway Dockerfiles](https://docs.railway.com/builds/dockerfiles), [healthchecks](https://docs.railway.com/deployments/healthchecks), and [volumes](https://docs.railway.com/volumes) for platform configuration.

Open `src/notebooks/01_source_video_exploration.ipynb`. Add each video under a subject-named folder such as `data/source_videos/john-wayne-gacy/`. The notebook lists supported local videos by relative path. If there is more than one, set `VIDEO_INDEX` in the playback cell to choose one (0 is the first listed video). The media directory is ignored by Git, so video files stay local and do not get pushed to GitHub.

The notebook embeds the selected video in its output for playback. Avoid saving a large embedded video output into the notebook file; clear the output before committing notebook changes.

## Notebook helpers

After playback works, use `src/notebooks/02_video_quality_and_face_landmarks.ipynb` to inspect video metadata and extract facial landmarks and blendshape scores from every readable frame. The notebook downloads the MediaPipe Face Landmarker model to the Git-ignored `data/models/` directory if it is not already present. Frame-level results are written in batches under `data/processed/subjects/<subject>/videos/<video_id>/face_landmarks/`; nothing is uploaded or written to the database.

Then use `src/notebooks/03_expression_signal_exploration.ipynb` to plot selected blendshape signals and flag configurable candidate intervals. Its frame-level scores and candidate intervals are saved in run folders under the matching video's `expression_signals/` directory for local review.

To open the first synchronized video-review prototype after running notebook 03, start it from the project root:

```bash
uv run python -m behavioral_signal_analysis.signal_dashboard
```

The local dashboard opens the latest analysis. Total detections and counts by type update as playback advances or the user seeks. Detections appear in a newest-first event stream. Clicking an event plays the preceding utterance. The dashboard runs on `127.0.0.1` and does not upload video or analysis data.

## Audio transcription

```bash
uv sync --group dev --group notebook --group audio
uv run --group audio --group notebook python -m behavioral_signal_analysis.audio_transcription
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

Install the acoustic libraries with `uv sync --group notebook --group audio --group acoustic`. Run the modules below with `uv run --group notebook --group audio --group acoustic python -m behavioral_signal_analysis.<module> --analysis <path-to-frame_signals.parquet>`:

- `acoustic_analysis`: openSMILE eGeMAPS low-level descriptors (pitch, jitter, shimmer, formants, spectral measures), Parselmouth pitch, Librosa MFCCs, RMS level, spectral entropy, and transcript timing/fillers. Reports one-second windows and clip medians; anonymous speaker baselines are included if diarized words are available. Pitch is missing when unvoiced; the audio level is recording-relative.
- `body_pose_analysis`: MediaPipe Pose Landmarker Lite; save the model from the [official documentation](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker) as `data/models/pose_landmarker_lite.task`. Stores visible body landmarks, shoulder/torso orientation proxies and wrist movement measures at approximately 10 samples per second.
- `multimodal_timeline`: joins facial candidate event counts, body measures, acoustic measurements and words on a shared one-second timeline. The SQL definition `multimodal_windows.sql` is ready for eventual ingestion, but no database upload is performed.

The review dashboard shows shoulder and torso angle above the video; four synchronized audio graphs appear below the subtitles, with a rolling eight-second window and a readable chronological word strip under each graph. The current word is highlighted and each word can seek to its timestamp. All new runs use `YYYY_MM_DD_HH_MM_SS` (UTC), with microseconds appended only if needed to avoid collisions.

Every detection and measurement card includes an information button. Torso lean is unavailable in cropped footage when both shoulder and hip landmarks are not visible; the card labels those samples as not visible and its information button reports clip coverage.

### Optional neural speech representations

Install with `uv sync --group notebook --group audio --group acoustic --group neural`, then run `uv run --group neural --group audio --group notebook python -m behavioral_signal_analysis.speech_embeddings --model wav2vec2 --analysis <path-to-frame_signals.parquet>` (or `--model hubert`). The [Wav2Vec2](https://huggingface.co/docs/transformers/model_doc/wav2vec2) and [HuBERT](https://huggingface.co/docs/transformers/model_doc/hubert) base models produce pooled raw speech vectors for two-second windows, without a classifier. They are not interpreted by the dashboard.

Acoustic and body measurements are descriptive signals. Their variation can reflect recording conditions, speech content, posture and other factors; they are not validated deception or mental-state labels.

The optional `behavioral_signal_analysis.openface_analysis` module provides a separate path for [OpenFace 3.0](https://github.com/CMU-MultiComp-Lab/OpenFace-3.0) action-unit measurements. Install the upstream `openface-test` package and obtain the official `Alignment_RetinaFace.pth` and `MTL_backbone.pth` weights in a compatible environment, then run the module with `--weights /path/to/weights`. It saves raw output vectors and frame timestamps to `openface/<run_id>/action_units.parquet`; the manifest records weights hashes. This experimental adapter requires validation against the upstream package before use. Compare model outputs with manually annotated observable movements before assigning named action units or reporting accuracy.

Reusable notebook helpers live in `src/notebooks/helper_functions/`. The landmark extraction helper writes local Parquet output only. The playback and analysis notebooks do not use the SQLite registry, upload video data, or write to Databricks.

## Data foundation for later phases

The SQLite video and analysis-run registry remains available in `src/behavioral_signal_analysis/cache/`. Databricks DDL in `src/sql/ddl/` defines subjects, subject-linked videos, analysis runs, and a subject/video summary view for browsing. Local notebooks and the dashboard still read ignored Parquet files directly; they do not write to the database. The Databricks bundle retains isolated development and production schemas that follow the `psychology-research-lab` layout.

## Layout

```text
configs/                         Environment-specific Databricks settings
src/behavioral_signal_analysis/  Python registry and configuration package
src/notebooks/                   Research notebooks and notebook helpers
src/notebooks/helper_functions/  Reusable notebook utilities
src/sql/ddl/tables/              Delta table definitions
src/sql/ddl/views/               Research-facing views
data/source_videos/<subject>/    Local source videos; ignored by Git
data/processed/subjects/         Subject- and video-scoped analysis outputs; ignored by Git
tests/                           Foundation tests
databricks.yml                   Databricks Asset Bundle targets
```
