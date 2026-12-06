"""Write structured records to local Parquet staging."""

from pathlib import Path
from typing import Any, Iterable, Mapping
import uuid

import pyarrow as pa
import pyarrow.parquet as pq


def write_parquet(
    records: Iterable[Mapping[str, Any]],
    staging_dir: Path | str,
    *,
    dataset: str,
) -> Path:
    """Write records to a uniquely named Parquet file beneath staging_dir."""
    if not dataset or any(part in dataset for part in ("/", "\\", "..")):
        raise ValueError("dataset must be a simple non-empty name")
    table = pa.Table.from_pylist(list(records))
    destination = Path(staging_dir) / dataset
    destination.mkdir(parents=True, exist_ok=True)
    output = destination / f"{uuid.uuid4().hex}.parquet"
    pq.write_table(table, output, compression="zstd")
    return output
