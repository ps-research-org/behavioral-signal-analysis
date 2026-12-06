"""Utilities for discovering and previewing local research videos."""

import re
from pathlib import Path

from IPython.display import Video

SUPPORTED_VIDEO_SUFFIXES = frozenset({".avi", ".m4v", ".mkv", ".mov", ".mp4", ".webm"})


def slugify(value: str) -> str:
    """Create a stable, filesystem-friendly slug from a subject or video name."""
    slug = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
    return slug or "unnamed"


def source_video_identity(path: Path | str, directory: Path | str) -> dict[str, str]:
    """Return subject and video identifiers from a subject-first source path."""
    source_path = Path(path).expanduser().resolve(strict=True)
    source_root = Path(directory).expanduser().resolve(strict=True)
    relative_path = source_path.relative_to(source_root)
    if len(relative_path.parts) < 2:
        raise ValueError(
            "Place each source video inside a subject-named subdirectory of data/source_videos/."
        )
    subject_name = relative_path.parts[0]
    subject_slug = slugify(subject_name)
    video_hash_placeholder = source_path.stem
    return {
        "subject_name": subject_name,
        "subject_slug": subject_slug,
        "subject_id": f"subject-{subject_slug}",
        "source_video_relative_path": relative_path.as_posix(),
        "video_slug": slugify(video_hash_placeholder),
    }


def list_source_videos(directory: Path | str) -> list[Path]:
    """Return supported video files recursively beneath a source-video directory."""
    source_dir = Path(directory).expanduser()
    if not source_dir.is_dir():
        return []
    return sorted(
        (path for path in source_dir.rglob("*")
         if path.is_file() and path.suffix.lower() in SUPPORTED_VIDEO_SUFFIXES),
        key=lambda path: path.relative_to(source_dir).as_posix().casefold(),
    )


def play_video(path: Path | str) -> Video:
    """Create a notebook player for one local video file."""
    video_path = Path(path).expanduser().resolve(strict=True)
    if not video_path.is_file():
        raise ValueError(f"Expected a video file: {video_path}")
    if video_path.suffix.lower() not in SUPPORTED_VIDEO_SUFFIXES:
        raise ValueError(f"Unsupported video format: {video_path.suffix}")
    return Video(filename=str(video_path), embed=True, html_attributes="controls")
