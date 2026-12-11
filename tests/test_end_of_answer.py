from behavioral_signal_analysis.experiments.end_of_answer import EndOfAnswer


def test_waits_for_answer_before_counting_silence():
    detector = EndOfAnswer()
    assert not detector.observe(0, 20)
    assert not detector.observe(0.05, 0.1)
    assert not detector.observe(0, 5)
    assert not detector.observe(0.05, 0.5)
    assert not detector.observe(0, 2)
    assert detector.observe(0, 1)


def test_continuing_answer_resets_pause_and_next_question_resets_detector():
    detector = EndOfAnswer()
    detector.observe(0.05, 0.5)
    detector.observe(0, 2.5)
    detector.observe(0.05, 0.5)
    assert not detector.observe(0, 1)
    detector.reset()
    assert not detector.observe(0, 5)
