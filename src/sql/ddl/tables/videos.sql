-- Video registry. Store video bytes in a Unity Catalog Volume; this table stores metadata only.
CREATE TABLE IF NOT EXISTS IDENTIFIER(:catalog || '.' || :bronze_schema || '.videos') (
  video_id STRING NOT NULL COMMENT 'Stable identifier assigned by the registry.',
  subject_id STRING NOT NULL COMMENT 'Subject registry key; joins to subjects.subject_id.',
  content_hash STRING NOT NULL COMMENT 'SHA-256 of the original video bytes; used for deduplication.',
  source_url STRING,
  source_type STRING COMMENT 'Origin category such as URL, upload, or local import.',
  title STRING,
  storage_path STRING COMMENT 'Unity Catalog Volume path or other approved object-storage URI.',
  duration_ms BIGINT,
  frame_rate DOUBLE,
  total_frames BIGINT,
  width INT,
  height INT,
  file_size_bytes BIGINT,
  usage_rights STRING,
  created_at TIMESTAMP COMMENT 'When the video was first registered.'
)
USING DELTA
COMMENT 'Video metadata and content hashes. Video binaries are stored outside Delta tables.';
