"""Transcribe external pilot recordings locally for response alignment."""

import argparse
import json
from pathlib import Path

from ..analysis.dashboard_data import _sha256_file

VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v"}


def recordings(session):
    return sorted(
        path for path in (session / "media").iterdir()
        if path.is_file() and path.suffix.lower() in VIDEO_SUFFIXES
    )


def transcribe_sessions(root, model_name):
    from faster_whisper import WhisperModel

    model = WhisperModel(model_name, device="cpu", compute_type="int8", local_files_only=True)
    for session in sorted((root / "sessions").glob("session_*")):
        videos = recordings(session)
        if len(videos) != 1:
            raise ValueError(f"{session.name} requires exactly one recording.")
        video = videos[0]
        path = session / "analysis" / "recorded_speech.json"
        source = {"video": video.name, "sha256": _sha256_file(video), "model": model_name}
        if path.exists():
            if json.loads(path.read_text(encoding="utf-8"))["source"] != source:
                raise ValueError(f"{path} refers to a different video or model.")
            print(f"{session.name}: using existing transcript.", flush=True)
            continue
        print(f"{session.name}: transcribing locally…", flush=True)
        segments, _ = model.transcribe(str(video), language="en", word_timestamps=True,
                                       vad_filter=True)
        words = [
            {"start": word.start, "end": word.end, "text": word.word.strip(),
             "confidence": word.probability}
            for segment in segments for word in segment.words or []
        ]
        with path.open("x", encoding="utf-8") as stream:
            json.dump({"source": source, "words": words}, stream, indent=2)
        print(f"{session.name}: saved {len(words)} timestamped words.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--model", default="small.en")
    args = parser.parse_args()
    transcribe_sessions(args.root, args.model)


if __name__ == "__main__":
    main()
