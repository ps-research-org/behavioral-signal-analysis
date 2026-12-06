from pathlib import Path

import pyarrow.parquet as pq

from behavioral_signal_analysis.storage.parquet import write_parquet


def test_write_parquet_stages_records(tmp_path: Path) -> None:
    output = write_parquet(
        [{"video_id": 1, "measure": "example", "value": 0.5}],
        tmp_path,
        dataset="sample_measurements",
    )

    assert output.is_file()
    assert pq.read_table(output).to_pylist() == [
        {"video_id": 1, "measure": "example", "value": 0.5}
    ]
