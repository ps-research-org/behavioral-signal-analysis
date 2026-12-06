-- Analysis history is append-oriented: each algorithm or configuration gets its own run.
CREATE TABLE IF NOT EXISTS IDENTIFIER(:catalog || '.' || :bronze_schema || '.analysis_runs') (
  run_id STRING NOT NULL COMMENT 'Unique identifier for this analysis execution.',
  video_id STRING NOT NULL,
  model_name STRING,
  model_version STRING,
  pipeline_version STRING,
  configuration_hash STRING COMMENT 'Hash of normalized analysis configuration for cache matching.',
  status STRING COMMENT 'Lifecycle state such as running, completed, failed, or cancelled.',
  frames_processed BIGINT,
  started_at TIMESTAMP,
  completed_at TIMESTAMP,
  output_path STRING COMMENT 'Parquet or other derived output location.',
  error_message STRING,
  created_at TIMESTAMP COMMENT 'When this run record was created.'
)
USING DELTA
COMMENT 'Per-video analysis history. Keep prior runs when models or configurations change.';
