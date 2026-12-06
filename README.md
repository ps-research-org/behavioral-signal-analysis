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

Open `src/notebooks/01_source_video_exploration.ipynb`. Add each video under a subject-named folder such as `data/source_videos/john-wayne-gacy/`. The notebook lists supported local videos by relative path. If there is more than one, set `VIDEO_INDEX` in the playback cell to choose one (0 is the first listed video). The media directory is ignored by Git, so video files stay local and do not get pushed to GitHub.

The notebook embeds the selected video in its output for playback. Avoid saving a large embedded video output into the notebook file; clear the output before committing notebook changes.

## Notebook helpers

After playback works, use `src/notebooks/02_video_quality_and_face_landmarks.ipynb` to inspect video metadata and extract facial landmarks and blendshape scores from every readable frame. The notebook downloads the MediaPipe Face Landmarker model to the Git-ignored `data/models/` directory if it is not already present. Frame-level results are written in batches under `data/processed/subjects/<subject>/videos/<video_id>/face_landmarks/`; nothing is uploaded or written to the database.

Then use `src/notebooks/03_expression_signal_exploration.ipynb` to plot selected blendshape signals and flag configurable candidate intervals. Its frame-level scores and candidate intervals are saved in run folders under the matching video's `expression_signals/` directory for local review.

To open the first synchronized video-review prototype after running notebook 03, start it from the project root:

```bash
uv run python -m behavioral_signal_analysis.signal_dashboard
```

The local dashboard opens the latest analysis. The Signal Activity value is the one-second average of selected smoothed blendshape scores, scaled to 0–100. During playback, each new candidate detection briefly shades the approximate face region green and is added to a newest-first event stream. The dashboard runs on `127.0.0.1` and does not upload video or analysis data.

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
