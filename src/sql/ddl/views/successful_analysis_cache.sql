-- Successful outputs can be reused when the full analysis identity matches.
CREATE OR REPLACE VIEW IDENTIFIER(:catalog || '.' || :gold_schema || '.successful_analysis_cache')
AS
SELECT
  video_id,
  model_name,
  model_version,
  pipeline_version,
  configuration_hash,
  run_id,
  output_path,
  completed_at
FROM IDENTIFIER(:catalog || '.' || :bronze_schema || '.analysis_runs')
WHERE status = 'completed';
