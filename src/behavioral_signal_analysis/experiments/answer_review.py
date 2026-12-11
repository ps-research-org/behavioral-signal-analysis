"""Enter private truthful answers after completing an interview session."""

import argparse
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..algorithms.behavioral_deviation import CONFIG


def save_annotations(path: Path, annotations: dict) -> None:
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(annotations, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def review(session: Path) -> None:
    protocol = session / "protocol"
    events = [json.loads(line) for line in (protocol / "events.jsonl").read_text(
        encoding="utf-8").splitlines()]
    if not events or events[-1]["event"] != "session_complete":
        raise ValueError("Complete the recorded session before opening its questions.")
    questions = json.loads((protocol / "questions.json").read_text(encoding="utf-8"))["questions"]
    path = session / "annotations" / "response_labels.json"
    annotations = json.loads(path.read_text(encoding="utf-8"))
    by_id = {row["response_id"]: row for row in annotations["responses"]}
    ordered = [by_id[f"{session.name}:{question['id']}"] for question in questions]
    print("Enter the actual truthful answer. Press Enter to keep or skip. Ctrl-C exits.")
    for index, (question, row) in enumerate(zip(questions, ordered, strict=True), 1):
        print(f"\n{index}/{len(questions)} · {question['text']}")
        if row["truthful_answer"]:
            print(f"Saved: {row['truthful_answer']}")
        answer = input("Truthful answer: ").strip()
        if answer:
            row["truthful_answer"] = answer
            save_annotations(path, annotations)
    print(f"Saved answers: {sum(bool(row['truthful_answer']) for row in ordered)}/{len(ordered)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("session", type=int, choices=range(1, CONFIG["sessions"] + 1))
    args = parser.parse_args()
    try:
        review(args.root / "sessions" / f"session_{args.session:03d}")
    except (KeyboardInterrupt, EOFError):
        print("\nReview stopped. Previously entered answers are saved.")
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
