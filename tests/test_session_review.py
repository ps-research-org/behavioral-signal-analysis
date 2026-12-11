import pytest

from behavioral_signal_analysis.web.session_review import save_correction, session_data


def test_synthetic_review_saves_correction_for_one_response(tmp_path):
    initial = session_data(tmp_path)
    assert initial["responses"][0]["correction"] is None
    save_correction(tmp_path, {"id": "q01", "transcript": "Edited transcript."})
    updated = session_data(tmp_path)
    assert updated["responses"][0]["correction"] == "Edited transcript."
    assert updated["responses"][1:] == initial["responses"][1:]
    assert updated["responses"][0]["transcript"] == initial["responses"][0]["transcript"]
    save_correction(tmp_path, {"id": "q01", "transcript": ""})
    assert session_data(tmp_path)["responses"][0]["correction"] == ""


@pytest.mark.parametrize("payload", [{"id": "other", "transcript": ""}, {"id": "q01"}, []])
def test_invalid_correction_is_rejected(tmp_path, payload):
    with pytest.raises(ValueError):
        save_correction(tmp_path, payload)
    assert not (tmp_path / "corrections.sqlite3").exists()
