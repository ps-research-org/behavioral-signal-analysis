import json

import pytest

from behavioral_signal_analysis.experiments.answer_review import review


def make_session(tmp_path, complete=True):
    session = tmp_path / "session_001"
    (session / "protocol").mkdir(parents=True)
    (session / "annotations").mkdir()
    (session / "protocol" / "events.jsonl").write_text(
        json.dumps({"event": "session_complete" if complete else "session_start"}) + "\n"
    )
    (session / "protocol" / "questions.json").write_text(json.dumps(
        {"questions": [{"id": "q01", "text": "Question one?"}, {"id": "q02", "text": "Question two?"}]}
    ))
    (session / "annotations" / "response_labels.json").write_text(json.dumps({
        "responses": [
            {"response_id": "session_001:q01", "truthful_answer": None, "intent": "deceptive"},
            {"response_id": "session_001:q02", "truthful_answer": "Previous", "intent": "truthful"},
        ],
    }))
    return session


def test_answer_review_saves_first_entry_and_keeps_existing_answer(tmp_path, monkeypatch):
    session = make_session(tmp_path)
    answers = iter(["Actual answer", ""])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    review(session)
    rows = json.loads((session / "annotations" / "response_labels.json").read_text())["responses"]
    assert rows[0]["truthful_answer"] == "Actual answer"
    assert rows[0]["intent"] == "deceptive"
    assert rows[1]["truthful_answer"] == "Previous"


def test_answer_review_requires_completed_session(tmp_path):
    with pytest.raises(ValueError, match="Complete the recorded session"):
        review(make_session(tmp_path, complete=False))
