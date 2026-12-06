"""Transcribe a registered local video into timestamped Parquet records."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import json

import pyarrow as pa
import pyarrow.parquet as pq

from .signal_dashboard import PROCESSED_SUBJECTS_DIR, load_dashboard_data, _sha256_file


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', default='small.en')
    parser.add_argument('--analysis', type=Path)
    parser.add_argument('--diarization-model', help='Optional local pyannote Community-1 model directory')
    args = parser.parse_args()
    from faster_whisper import WhisperModel

    files = sorted(PROCESSED_SUBJECTS_DIR.rglob('frame_signals.parquet'),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    if not files and args.analysis is None:
        raise SystemExit('Run src/notebooks/video_analysis.py first.')
    analysis = args.analysis or files[0]
    _, video = load_dashboard_data(analysis)
    from .run_retention import new_run_id
    run_id = new_run_id(analysis.parents[2] / 'audio')
    destination = analysis.parents[2] / 'audio' / run_id
    model = WhisperModel(args.model, device='cpu', compute_type='int8')
    segments, info = model.transcribe(str(video), word_timestamps=True, vad_filter=True)
    segment_rows, word_rows = [], []
    for n, segment in enumerate(segments):
        segment_rows.append({'segment_id': n, 'start_ms': round(segment.start * 1000),
                             'end_ms': round(segment.end * 1000), 'text': segment.text.strip()})
        for word in segment.words or []:
            word_rows.append({'segment_id': n, 'start_ms': round(word.start * 1000),
                              'end_ms': round(word.end * 1000), 'text': word.word,
                              'confidence': word.probability})
    if args.diarization_model:
        import torch
        from faster_whisper.audio import decode_audio
        from pyannote.audio import Pipeline
        pipeline = Pipeline.from_pretrained(args.diarization_model)
        waveform = torch.from_numpy(decode_audio(str(video), sampling_rate=16000)).unsqueeze(0)
        result = pipeline({'waveform': waveform, 'sample_rate': 16000})
        turns = [(round(turn.start*1000), round(turn.end*1000), str(speaker))
                 for turn, speaker in result.exclusive_speaker_diarization]
        for word in word_rows:
            overlaps = [(max(0, min(word['end_ms'], end)-max(word['start_ms'], start)), speaker)
                        for start, end, speaker in turns]
            overlap, speaker = max(overlaps, default=(0, None))
            word['speaker'] = speaker if overlap > 0 else None
    destination.mkdir(parents=True, exist_ok=False)
    schema = pa.schema([('segment_id', pa.int64()), ('start_ms', pa.int64()),
                        ('end_ms', pa.int64()), ('text', pa.string())])
    pq.write_table(pa.Table.from_pylist(segment_rows, schema=schema), destination / 'transcript.parquet')
    pq.write_table(pa.Table.from_pylist(word_rows, schema=schema.append(pa.field('confidence', pa.float64())).append(pa.field('speaker', pa.string()))),
                   destination / 'words.parquet')
    events = pq.read_table(analysis.parent / 'candidate_events.parquet').to_pylist()
    timeline = []
    from .speech_context import preceding_speech
    for event in events:
        start = event['start_ms']
        context = preceding_speech(word_rows, start)
        preceding = context['text'] if context else ''
        timeline.append({'start_ms': start, 'end_ms': event['end_ms'], 'kind': 'facial_signal',
                         'label': event['signal'], 'text': preceding})
    timeline.extend({'start_ms': s['start_ms'], 'end_ms': s['end_ms'], 'kind': 'speech',
                     'label': 'transcript', 'text': s['text']} for s in segment_rows)
    timeline.sort(key=lambda row: row['start_ms'])
    pq.write_table(pa.Table.from_pylist(timeline, schema=pa.schema([
        ('start_ms', pa.int64()), ('end_ms', pa.int64()), ('kind', pa.string()),
        ('label', pa.string()), ('text', pa.string())])), destination / 'timeline.parquet')
    (destination / 'manifest.json').write_text(json.dumps({'video_sha256': _sha256_file(video),
        'model': args.model, 'language': info.language, 'run_id': run_id}, indent=2))
    from .run_retention import prune_previous_runs
    prune_previous_runs(destination)
    print(f'Saved {len(segment_rows)} segments and {len(word_rows)} words to {destination}')


if __name__ == '__main__':
    main()
