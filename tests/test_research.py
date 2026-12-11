from collections import Counter

import pytest

from behavioral_signal_analysis.experiments.question_runner import question_sets
from behavioral_signal_analysis.research import CONFIG, calibrate, evaluate, predict
from behavioral_signal_analysis.experiments.research_sync import Synchronization


def test_calibration_floor_threshold_and_missing_features():
    reference = {key: 0.0 for key in CONFIG["features"]}
    baseline = calibrate([reference] * 28)
    values = {key: reference.deviation * 1.5 for key, reference in baseline.items()}
    positive = predict(values, baseline)
    assert positive.score == pytest.approx(1.5)
    assert positive.classification == "deceptive"
    assert predict(dict(list(values.items())[:8]), baseline).score == pytest.approx(1.5)
    missing = predict(dict(list(values.items())[:7]), baseline)
    assert missing.classification is None
    results = evaluate([("deceptive", positive), ("truthful", predict(reference, baseline)),
                        ("truthful", missing)])
    assert results["accuracy"] == results["roc_auc"] == 1.0
    assert results["coverage"] == pytest.approx(2 / 3)
    assert evaluate([("deceptive", positive)])["roc_auc"] is None


def test_questions_are_reproducible_balanced_and_mostly_distinct():
    sessions = question_sets(912)
    assert sessions == question_sets(912)
    assert sessions != question_sets(913)
    for session in sessions:
        assert sorted(Counter(row["category"] for row in session).values()) == [7] * 5
        assert len({row["id"] for row in session}) == 35
    texts = [{row["text"] for row in session} for session in sessions]
    assert len(texts[0] & texts[1] & texts[2]) == 4


def test_two_marker_alignment_and_invalid_markers():
    sync = Synchronization.from_markers(1, 101, 3, 104)
    assert sync.clock_ratio == pytest.approx(1.01)
    assert sync.media_time(51) == pytest.approx(53.5)
    with pytest.raises(ValueError):
        Synchronization.from_markers(1, 1, 3, 104)
