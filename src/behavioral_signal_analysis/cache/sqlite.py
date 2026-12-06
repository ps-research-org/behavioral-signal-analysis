"""SQLite-backed local registry for video assets and analysis runs."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import uuid
from typing import Any, Mapping


_SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    video_id INTEGER PRIMARY KEY,
    sha256 TEXT NOT NULL UNIQUE,
    source_path TEXT NOT NULL,
    byte_size INTEGER NOT NULL,
    registered_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS analysis_runs (
    run_id TEXT PRIMARY KEY,
    video_id INTEGER NOT NULL,
    analysis_name TEXT NOT NULL,
    analysis_version TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    output_path TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY(video_id) REFERENCES videos(video_id)
);
CREATE INDEX IF NOT EXISTS idx_analysis_runs_video_id ON analysis_runs(video_id);
"""


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Return a streaming SHA-256 digest for a file."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


class CacheStore:
    """Small local SQLite registry; use Databricks for shared analytical data."""

    def __init__(self, path: Path | str):
        self.path = Path(path)

    def connect(self) -> sqlite3.Connection:
        """Open a connection and enable foreign-key enforcement."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def initialize(self) -> None:
        """Create the local registry schema if it does not exist."""
        with self.connect() as connection:
            connection.executescript(_SCHEMA)

    def register_video(self, path: Path | str) -> int:
        """Register a video by content hash and return its stable local ID."""
        source = Path(path).expanduser().resolve(strict=True)
        if not source.is_file():
            raise ValueError(f"Expected a file: {source}")
        digest = sha256_file(source)
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO videos (sha256, source_path, byte_size, registered_at)
                   VALUES (?, ?, ?, ?) ON CONFLICT(sha256) DO NOTHING""",
                (digest, str(source), source.stat().st_size, now),
            )
            row = connection.execute(
                "SELECT video_id FROM videos WHERE sha256 = ?", (digest,)
            ).fetchone()
            return int(row["video_id"])

    def start_analysis_run(
        self,
        video_id: int,
        analysis_name: str,
        analysis_version: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> str:
        """Record a running analysis and return its unique run ID."""
        run_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO analysis_runs
                   (run_id, video_id, analysis_name, analysis_version, status, started_at, metadata_json)
                   VALUES (?, ?, ?, ?, 'running', ?, ?)""",
                (
                    run_id,
                    video_id,
                    analysis_name,
                    analysis_version,
                    now,
                    json.dumps(metadata or {}, sort_keys=True),
                ),
            )
        return run_id

    def finish_analysis_run(
        self, run_id: str, *, status: str, output_path: Path | str | None = None
    ) -> None:
        """Mark a run complete or failed and optionally record its output path."""
        if status not in {"completed", "failed", "cancelled"}:
            raise ValueError("status must be completed, failed, or cancelled")
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as connection:
            cursor = connection.execute(
                """UPDATE analysis_runs SET status = ?, completed_at = ?, output_path = ?
                   WHERE run_id = ? AND status = 'running'""",
                (status, now, str(output_path) if output_path is not None else None, run_id),
            )
            if cursor.rowcount != 1:
                raise ValueError(f"No running analysis found for run_id: {run_id}")
