import pytest

from behavioral_signal_analysis.algorithms.pilot_scoring import evaluation_report, score_batch
from behavioral_signal_analysis.research import CONFIG


def row(key, magnitude, category="facts"):
    features = {name: params["floor"] * magnitude for name, params in CONFIG["features"].items()}
    return {"response_id": key, "category": category, "features": features}


def test_prediction_and_evaluation_are_separate():
    missing = row("mixed-3", 0)
    missing["features"] = {"response_latency": None}
    artifact = score_batch(
        [row("cal-1", 0), row("cal-2", 0)],
        [row("mixed-1", 2), row("mixed-2", 0), missing, row("effort", 2, "cognitive_load")],
    )
    report = evaluation_report(artifact, {
        "mixed-1": {"group": "mixed", "intent": "deceptive"},
        "mixed-2": {"group": "mixed", "intent": "truthful"},
        "mixed-3": {"group": "mixed", "intent": "truthful"},
        "effort": {"group": "cognitive_load", "intent": None},
    })
    assert report["mixed"]["accuracy"] == 1
    assert report["mixed"]["coverage"] == pytest.approx(2 / 3)
    assert report["mixed"]["latency_comparison"]["latency_only"]["accuracy"] == 1
    assert report["cognitive_load"]["flag_rate"] == 1


def test_scoring_rejects_leakage_and_duplicate_ids():
    baseline = [row("cal-1", 0), row("cal-2", 0)]
    with pytest.raises(ValueError, match="disjoint"):
        score_batch(baseline, [row("cal-1", 2)])
    with pytest.raises(ValueError, match="must contain only"):
        score_batch(baseline, [{**row("response", 2), "intent": "truthful"}])
