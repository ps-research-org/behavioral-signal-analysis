"""Extract timestamped acoustic measurements and transcript statistics locally."""

import argparse
import json
from importlib.metadata import version
from pathlib import Path
from statistics import median

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from .run_retention import new_run_id, prune_previous_runs
from .signal_dashboard import PROCESSED_SUBJECTS_DIR, load_dashboard_data, _sha256_file


def finite_mean(values):
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    return float(values.mean()) if values.size else None


def acoustic_windows(audio, sr, words, window_seconds=1):
    import librosa
    import opensmile
    import parselmouth

    extractor = opensmile.Smile(feature_set=opensmile.FeatureSet.eGeMAPSv02,
                                feature_level=opensmile.FeatureLevel.LowLevelDescriptors)
    lld = extractor.process_signal(audio, sr).reset_index()
    lld_times = lld['start'].dt.total_seconds().to_numpy()
    sound = parselmouth.Sound(audio.astype(float), sampling_frequency=sr)
    pitch = sound.to_pitch(time_step=.01, pitch_floor=60, pitch_ceiling=500)
    pitch_times = pitch.xs()
    pitch_values = pitch.selected_array['frequency']
    hop = 160
    mfcc = librosa.feature.mfcc(y=audio, sr=sr, n_mfcc=13, n_fft=512, hop_length=hop)
    mfcc_times = librosa.frames_to_time(np.arange(mfcc.shape[1]), sr=sr, hop_length=hop)
    rows = []
    for i in range(0, len(audio), sr * window_seconds):
        start, end = i / sr, min(len(audio), i + sr*window_seconds)/sr
        chunk = audio[i:i+sr*window_seconds]
        voiced = pitch_values[(pitch_times >= start) & (pitch_times < end) & (pitch_values > 0)]
        lld_slice = lld[(lld_times >= start) & (lld_times < end)]
        counts = [w for w in words if start*1000 <= w['end_ms'] < end*1000]
        speakers = {w.get('speaker') for w in counts if w.get('speaker')}
        power = np.abs(np.fft.rfft(chunk * np.hanning(len(chunk))))**2
        total = float(power.sum())
        entropy = None
        if total > 0 and power.size > 1:
            prob = power[power>0] / total
            entropy = float(-(prob*np.log(prob)).sum()/np.log(power.size))
        row = {'start_ms': round(start*1000), 'end_ms': round(end*1000),
               'pitch_hz': finite_mean(voiced), 'pitch_std_hz': float(voiced.std()) if voiced.size else None,
               'voiced_fraction': float(voiced.size/max(1, int(((pitch_times>=start)&(pitch_times<end)).sum()))),
               'rms_dbfs': float(20*np.log10(max(1e-8, np.sqrt(np.mean(chunk.astype(float)**2))))),
               'spectral_entropy': entropy, 'word_count': len(counts),
               'speaker': next(iter(speakers)) if len(speakers)==1 else None,
               'words_per_second': len(counts)/(end-start)}
        for name in extractor.feature_names:
            row[f'egemaps__{name}'] = finite_mean(lld_slice[name].to_numpy())
        mask = (mfcc_times>=start)&(mfcc_times<end)
        for index in range(13):
            row[f'mfcc_{index+1}'] = finite_mean(mfcc[index,mask])
        rows.append(row)
    # Whole-clip descriptive baselines. Unvoiced pitch stays null; no speaker identity is assumed.
    for name in ('pitch_hz','rms_dbfs','words_per_second'):
        values = np.array([r[name] for r in rows if r[name] is not None],dtype=float)
        if not len(values):
            continue
        center = float(np.median(values))
        mad = float(np.median(np.abs(values-center)))
        for row in rows:
            row[f'{name}_delta'] = row[name]-center if row[name] is not None else None
            row[f'{name}_robust_z'] = (row[name]-center)/(1.4826*mad) if row[name] is not None and mad>1e-8 else None
            row[f'{name}_speaker_delta'] = None
        for speaker in {r['speaker'] for r in rows if r['speaker']}:
            subset = [r for r in rows if r['speaker']==speaker and r[name] is not None]
            if len(subset)>=5:
                center=median([r[name] for r in subset])
                for row in subset:
                    row[f'{name}_speaker_delta']=row[name]-center
    return rows


def speech_metrics(segments, words):
    result = []
    previous_end = None
    previous_speaker = None
    previous_question = False
    fillers = {'um','uh','erm','er','hmm'}
    for segment in segments:
        selected = [w for w in words if w['segment_id']==segment['segment_id']]
        duration = (segment['end_ms']-segment['start_ms'])/1000
        tokens=[w['text'].strip(' ,.!?;:').casefold() for w in selected]
        speaker_ids={w.get('speaker') for w in selected if w.get('speaker')}
        speaker=next(iter(speaker_ids)) if len(speaker_ids)==1 else None
        gap=max(0, segment['start_ms']-previous_end) if previous_end is not None else None
        result.append({**segment, 'word_count': len(selected),
                       'words_per_second': len(selected)/duration if duration>0 else None,
                       'preceding_pause_ms': gap,
                       'filled_pause_count': sum(t in fillers for t in tokens),
                       'unique_word_count': len(set(filter(None,tokens))),
                       'repeated_adjacent_words': sum(a==b and bool(a) for a,b in zip(tokens,tokens[1:])),
                       'speaker':speaker,
                       'question_response_gap_ms': gap if previous_question and speaker and previous_speaker and speaker!=previous_speaker else None})
        previous_end = segment['end_ms']
        previous_speaker = speaker
        previous_question = segment['text'].rstrip().endswith('?')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--analysis', type=Path)
    args = parser.parse_args()
    from faster_whisper.audio import decode_audio
    files = sorted(PROCESSED_SUBJECTS_DIR.rglob('frame_signals.parquet'), key=lambda p:p.stat().st_mtime, reverse=True)
    if not files and args.analysis is None:
        raise SystemExit('Run the facial movement pipeline first.')
    analysis = args.analysis or files[0]
    payload, video = load_dashboard_data(analysis)
    audio = decode_audio(str(video), sampling_rate=16000)
    if not len(audio):
        raise ValueError('No audio samples decoded')
    rows = acoustic_windows(audio,16000,payload['words'])
    metrics = speech_metrics(payload['transcript'], payload['words'])
    stage = analysis.parents[2] / 'acoustic'
    output = stage / new_run_id(stage)
    output.mkdir(parents=True,exist_ok=False)
    pq.write_table(pa.Table.from_pylist(rows),output/'acoustic_features.parquet',compression='zstd')
    pq.write_table(pa.Table.from_pylist(metrics) if metrics else pa.table({'start_ms':pa.array([],type=pa.int64())}),output/'speech_metrics.parquet',compression='zstd')
    (output/'manifest.json').write_text(json.dumps({'video_sha256':_sha256_file(video), 'sample_rate':16000,
        'window_seconds':1,'baseline_scope':'whole clip; anonymous speaker deltas when available', 'versions':{p:version(p) for p in ('opensmile','praat-parselmouth','librosa')}}, indent=2))
    prune_previous_runs(output)
    print(f'Saved {len(rows)} acoustic windows and {len(metrics)} speech segments to {output}')


if __name__ == '__main__':
    main()
