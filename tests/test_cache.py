from pathlib import Path

from behavioral_signal_analysis.cache.sqlite import CacheStore


def test_register_video_deduplicates_identical_content(tmp_path: Path) -> None:
    store = CacheStore(tmp_path / "cache" / "research.sqlite3")
    store.initialize()
    first = tmp_path / "first.mp4"
    duplicate = tmp_path / "copy.mp4"
    first.write_bytes(b"same sample bytes")
    duplicate.write_bytes(b"same sample bytes")

    first_id = store.register_video(first)
    duplicate_id = store.register_video(duplicate)

    assert first_id == duplicate_id


def test_analysis_run_lifecycle(tmp_path: Path) -> None:
    store = CacheStore(tmp_path / "cache.sqlite3")
    store.initialize()
    video = tmp_path / "sample.mp4"
    video.write_bytes(b"sample")
    video_id = store.register_video(video)

    run_id = store.start_analysis_run(
        video_id, "baseline", "0.1.0", metadata={"source": "test"}
    )
    store.finish_analysis_run(run_id, status="completed", output_path="data/result.parquet")

    with store.connect() as connection:
        row = connection.execute(
            "SELECT status, output_path, metadata_json FROM analysis_runs WHERE run_id = ?",
            (run_id,),
        ).fetchone()
    assert row["status"] == "completed"
    assert row["output_path"] == "data/result.parquet"
    assert row["metadata_json"] == '{"source": "test"}'
