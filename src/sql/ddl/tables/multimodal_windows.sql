-- Local combined timeline schema for eventual Delta ingestion.
CREATE TABLE IF NOT EXISTS IDENTIFIER(:catalog || '.' || :silver_schema || '.multimodal_windows') (
  subject_id STRING NOT NULL,
  video_id STRING NOT NULL,
  video_sha256 STRING NOT NULL,
  run_id STRING NOT NULL,
  start_ms BIGINT NOT NULL,
  end_ms BIGINT NOT NULL,
  candidate_event_count BIGINT,
  event_counts_json STRING,
  transcript_text STRING,
  pitch_hz DOUBLE,
  pitch_std_hz DOUBLE,
  rms_dbfs DOUBLE,
  words_per_second DOUBLE,
  shoulder_angle_deg DOUBLE,
  torso_lean_deg DOUBLE,
  left_wrist_speed DOUBLE,
  right_wrist_speed DOUBLE
)
USING DELTA
COMMENT 'Timestamp-aligned observable measurements; null means unavailable.';
