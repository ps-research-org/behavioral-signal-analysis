import pytest

from behavioral_signal_analysis.experiments.align_responses import fit_alignment


def test_fit_rejects_an_outlier_and_preserves_offset():
    matches = [
        {"runner_start": time, "media_start": 2 + time * 1.001}
        for time in (20, 60, 100, 140, 180, 220, 260)
    ]
    matches[3]["media_start"] += 4
    alignment, anchors = fit_alignment(matches)
    assert len(anchors) == 6
    assert alignment.offset_seconds == pytest.approx(2)
    assert alignment.clock_ratio == pytest.approx(1.001)


def test_fit_rejects_insufficient_anchors():
    assert fit_alignment([{"runner_start": 20, "media_start": 22}]) == (None, [])
