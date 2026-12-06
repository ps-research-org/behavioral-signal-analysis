-- One row per subject and associated video for subject-level browsing.
CREATE OR REPLACE VIEW IDENTIFIER(:catalog || '.' || :gold_schema || '.subject_video_summaries')
AS
SELECT
  s.subject_id,
  s.subject_slug,
  s.display_name AS subject_name,
  v.video_id,
  v.title AS video_title,
  v.content_hash,
  v.storage_path,
  v.duration_ms,
  v.frame_rate,
  v.total_frames,
  v.width,
  v.height,
  v.file_size_bytes,
  v.usage_rights,
  COUNT(r.run_id) AS analysis_run_count,
  SUM(CASE WHEN r.status = 'completed' THEN 1 ELSE 0 END) AS completed_run_count,
  MAX(r.completed_at) AS latest_completed_at
FROM IDENTIFIER(:catalog || '.' || :bronze_schema || '.subjects') AS s
LEFT JOIN IDENTIFIER(:catalog || '.' || :bronze_schema || '.videos') AS v
  ON v.subject_id = s.subject_id
LEFT JOIN IDENTIFIER(:catalog || '.' || :bronze_schema || '.analysis_runs') AS r
  ON r.video_id = v.video_id
GROUP BY
  s.subject_id,
  s.subject_slug,
  s.display_name,
  v.video_id,
  v.title,
  v.content_hash,
  v.storage_path,
  v.duration_ms,
  v.frame_rate,
  v.total_frames,
  v.width,
  v.height,
  v.file_size_bytes,
  v.usage_rights;
