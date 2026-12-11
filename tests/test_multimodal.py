from datetime import datetime

from behavioral_signal_analysis.analysis import run_retention
from behavioral_signal_analysis.analysis.acoustic_analysis import speech_metrics
from behavioral_signal_analysis.analysis.multimodal_timeline import make_timeline


def test_run_retention_recognizes_legacy_and_readable_names(tmp_path, monkeypatch):
    root=tmp_path/'subjects'; monkeypatch.setattr(run_retention,'SUBJECTS_ROOT',root)
    monkeypatch.delenv('BSA_KEEP_RUN_HISTORY', raising=False)
    stage=root/'person'/'videos'/'clip'/'face_landmarks'
    old=stage/'20261206T123456123456Z'; current=stage/'2026_12_06_12_35_00'
    for run in (old,current):
        run.mkdir(parents=True); (run/'landmarks.parquet').touch()
    assert run_retention.run_time(current.name)==datetime(2026,12,6,12,35)
    assert run_retention.prune_previous_runs(current)==1
    assert current.exists() and not old.exists()


def test_speech_metrics():
    segments=[{'segment_id':0,'start_ms':0,'end_ms':1000,'text':'Um, okay.'},
              {'segment_id':1,'start_ms':1500,'end_ms':2000,'text':'Yes.'}]
    words=[{'segment_id':0,'text':' Um,'},{'segment_id':0,'text':' okay.'},{'segment_id':1,'text':' Yes.'}]
    results=speech_metrics(segments,words)
    assert results[0]['filled_pause_count']==1
    assert results[0]['words_per_second']==2
    assert results[1]['preceding_pause_ms']==500


def test_timeline_joins_by_one_second_windows():
    payload={'frames':[{'t':0},{'t':1.5}], 'subject_id':'s','video_id':'v',
             'events':[{'signal':'brow_raise','start_ms':1000}],
             'body_pose':[{'timestamp_ms':1001,'shoulder_angle_deg':8}],
             'acoustic':[{'start_ms':0,'end_ms':1000,'pitch_hz':120}],
             'words':[{'end_ms':1200,'text':' hello'}]}
    rows=make_timeline(payload,'hash')
    assert rows[0]['pitch_hz']==120 and rows[0]['candidate_event_count']==0
    assert rows[1]['candidate_event_count']==1 and rows[1]['transcript_text']=='hello'
    assert rows[1]['shoulder_angle_deg']==8 and rows[1]['pitch_hz'] is None
