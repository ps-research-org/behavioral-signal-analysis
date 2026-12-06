-- One row per registered video with an overview of its analysis history.
CREATE OR REPLACE VIEW IDENTIFIER(:catalog || '.' || :gold_schema || '.video_summaries')
AS
SELECT
  v.video_id,
  v.subject_id,
  s.subject_slug,
  s.display_name AS subject_name,
  v.content_hash,
  v.source_type,
  v.title,
  v.storage_path,
  v.duration_ms,
  v.frame_rate,
  v.total_frames,
  v.width,
  v.height,
  v.file_size_bytes,
  v.usage_rights,
  v.created_at AS video_registered_at,
  COUNT(r.run_id) AS analysis_run_count,
  SUM(CASE WHEN r.status = 'completed' THEN 1 ELSE 0 END) AS completed_run_count,
  MAX(r.completed_at) AS latest_completed_at
FROM IDENTIFIER(:catalog || '.' || :bronze_schema || '.videos') AS v
INNER JOIN IDENTIFIER(:catalog || '.' || :bronze_schema || '.subjects') AS s
  ON s.subject_id = v.subject_id
LEFT JOIN IDENTIFIER(:catalog || '.' || :bronze_schema || '.analysis_runs') AS r
  ON r.video_id = v.video_id
GROUP BY
  v.video_id,
  v.subject_id,
  s.subject_slug,
  s.display_name,
  v.content_hash,
  v.source_type,
  v.title,
  v.storage_path,
  v.duration_ms,
  v.frame_rate,
  v.total_frames,
  v.width,
  v.height,
  v.file_size_bytes,
  v.usage_rights,
  v.created_at;
