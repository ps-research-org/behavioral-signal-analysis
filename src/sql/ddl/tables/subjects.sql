-- Subject registry. Store identifying metadata once; videos reference subject_id.
CREATE TABLE IF NOT EXISTS IDENTIFIER(:catalog || '.' || :bronze_schema || '.subjects') (
  subject_id STRING NOT NULL COMMENT 'Stable identifier for one research subject.',
  subject_slug STRING NOT NULL COMMENT 'Filesystem-safe key matching local subject folders.',
  display_name STRING NOT NULL COMMENT 'Name shown in research-facing subject views.',
  created_at TIMESTAMP COMMENT 'When the subject record was created.'
)
USING DELTA
COMMENT 'One record per research subject. Use subject_id to link videos and analysis outputs.';
