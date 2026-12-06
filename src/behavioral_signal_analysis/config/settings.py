"""Environment-based local settings."""

from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    """Paths and environment label used by local research workflows."""

    cache_db: Path
    staging_dir: Path
    environment: str = "dev"

    @classmethod
    def from_env(cls) -> "Settings":
        """Load settings from BSA_* environment variables with local defaults."""
        return cls(
            cache_db=Path(os.getenv("BSA_CACHE_DB", "data/cache/research.sqlite3")),
            staging_dir=Path(os.getenv("BSA_STAGING_DIR", "data/staging")),
            environment=os.getenv("BSA_ENV", "dev"),
        )
