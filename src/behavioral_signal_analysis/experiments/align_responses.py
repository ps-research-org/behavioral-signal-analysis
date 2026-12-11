"""Align pilot response windows using audible, timestamped interview prompts."""

import argparse
from bisect import bisect_left, bisect_right
from dataclasses import asdict
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
from statistics import median

from .research_sync import Synchronization


def tokens(text):
    return re.findall(r"\w+", text.casefold())


def prompt_matches(questions, starts, words):
    timeline = [(token, word["start"], word["end"]) for word in words
                for token in tokens(word["text"])]
    times = [entry[1] for entry in timeline]
    matches = []
    for question in questions:
        question_id = question["id"]
        prompt = tokens(question["text"])
        start = starts[question_id]
        best = None
        for i in range(bisect_left(times, start - 2), bisect_right(times, start + 15)):
            for length in range(max(4, len(prompt) - 2), len(prompt) + 3):
                snippet = timeline[i:i + length]
                if len(snippet) != length or snippet[-1][2] - snippet[0][1] > 12:
                    continue
                similarity = SequenceMatcher(
                    None, prompt, [entry[0] for entry in snippet], autojunk=False
                ).ratio()
                if similarity < 0.86:
                    continue
                candidate = (similarity, -abs(snippet[0][1] - start),
                             snippet[0][1], snippet[-1][2])
                if best is None or candidate > best:
                    best = candidate
        if best is not None:
            matches.append({"id": question_id, "runner_start": start, "media_start": best[2],
                            "media_end": best[3], "similarity": best[0]})
    return matches


def fit_alignment(matches):
    """Fit a median-slope clock mapping and reject inconsistent anchors."""
    slopes = [
        (second["media_start"] - first["media_start"])
        / (second["runner_start"] - first["runner_start"])
        for index, first in enumerate(matches)
        for second in matches[index + 1:]
        if second["runner_start"] - first["runner_start"] >= 30
    ]
    if len(matches) < 4 or not slopes:
        return None, []
    ratio = median(slopes)
    offset = median(match["media_start"] - ratio * match["runner_start"] for match in matches)
    alignment = Synchronization(offset, ratio)
    inliers = [match for match in matches if abs(
        match["media_start"] - alignment.media_time(match["runner_start"])) <= 0.75]
    if len(inliers) < 4 or not 0.99 <= ratio <= 1.01:
        return None, []
    if inliers[-1]["runner_start"] - inliers[0]["runner_start"] < 60:
        return None, []
    return alignment, inliers


def align_session(session):
    protocol = session / "protocol"
    questions = json.loads((protocol / "questions.json").read_text(encoding="utf-8"))["questions"]
    events = [json.loads(line) for line in (protocol / "events.jsonl").read_text(
        encoding="utf-8").splitlines()]
    speech = json.loads((session / "analysis/recorded_speech.json").read_text(encoding="utf-8"))
    words = speech["words"]
    starts = {e["question_id"]: e["elapsed"] for e in events if e["event"] == "question_audio_start"}
    ends = {e["question_id"]: e["elapsed"] for e in events if e["event"] == "question_audio_end"}
    advances = {e["question_id"]: e["elapsed"] for e in events
                if e["event"] in {"advance_key", "advance_silence"}}
    matches = prompt_matches(questions, starts, words)
    alignment, anchors = fit_alignment(matches)
    report = {"source": speech["source"], "method": "recorded_prompt_text",
              "status": "review_required" if alignment else "unresolved",
              "alignment": asdict(alignment) if alignment else None,
              "anchors": anchors, "responses": []}
    if alignment:
        direct = {anchor["id"]: anchor for anchor in anchors}
        for question in questions:
            key = question["id"]
            start = alignment.media_time(ends[key])
            if key in direct:
                start = max(start, direct[key]["media_end"])
            end = alignment.media_time(advances[key])
            response = [word for word in words
                        if start <= (word["start"] + word["end"]) / 2 < end]
            report["responses"].append({
                "response_id": f"{session.name}:{key}", "category": question["category"],
                "window_start": start, "window_end": end,
                "first_word_start": response[0]["start"] if response else None,
                "last_word_end": response[-1]["end"] if response else None,
                "draft_transcript": " ".join(word["text"] for word in response),
                "status": "review_required" if response else "no_words_in_window",
            })
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    for session in sorted((args.root / "sessions").glob("session_*")):
        report = align_session(session)
        path = session / "analysis/response_windows.json"
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        with_words = sum(row["first_word_start"] is not None for row in report["responses"])
        print(f"{session.name}: {len(report['anchors'])} prompt anchors, "
              f"{with_words}/{len(report['responses'])} candidate responses with words "
              f"({report['status']}).")


if __name__ == "__main__":
    main()
