"""Optional window-level speech representations, without a classification head."""

import argparse
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from .run_retention import new_run_id, prune_previous_runs
from .signal_dashboard import PROCESSED_SUBJECTS_DIR, load_dashboard_data, _sha256_file

MODELS={'wav2vec2':'facebook/wav2vec2-base','hubert':'facebook/hubert-base-ls960'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--analysis',type=Path)
    parser.add_argument('--model',choices=MODELS,required=True)
    parser.add_argument('--window-seconds',type=int,default=2)
    args=parser.parse_args()
    if args.window_seconds<1: parser.error('window-seconds must be positive')
    import torch
    from transformers import AutoFeatureExtractor, AutoModel
    from faster_whisper.audio import decode_audio
    files=sorted(PROCESSED_SUBJECTS_DIR.rglob('frame_signals.parquet'),key=lambda p:p.stat().st_mtime,reverse=True)
    if not files and args.analysis is None: raise SystemExit('Run facial analysis first.')
    analysis=args.analysis or files[0]
    _,video=load_dashboard_data(analysis)
    sr=16000; signal=decode_audio(str(video),sampling_rate=sr)
    checkpoint=MODELS[args.model]
    extractor=AutoFeatureExtractor.from_pretrained(checkpoint)
    model=AutoModel.from_pretrained(checkpoint).eval()
    rows=[]
    with torch.inference_mode():
        for start in range(0,len(signal),sr*args.window_seconds):
            end=min(len(signal), start+sr*args.window_seconds)
            if end-start<sr//10: continue
            inputs=extractor(signal[start:end],sampling_rate=sr,return_tensors='pt')
            output=model(**inputs).last_hidden_state.mean(dim=1)[0].cpu().tolist()
            rows.append({'start_ms':round(start*1000/sr),'end_ms':round(end*1000/sr),'embedding':output})
    if not rows: raise ValueError('No complete audio windows')
    stage=analysis.parents[2]/args.model; output=stage/new_run_id(stage); output.mkdir(parents=True,exist_ok=False)
    schema=pa.schema([('start_ms',pa.int64()),('end_ms',pa.int64()),('embedding',pa.list_(pa.float32()))])
    pq.write_table(pa.Table.from_pylist(rows,schema=schema),output/'embeddings.parquet',compression='zstd')
    (output/'manifest.json').write_text(json.dumps({'video_sha256':_sha256_file(video),'model':checkpoint,
       'window_seconds':args.window_seconds,'pooling':'mean last hidden state'},indent=2))
    prune_previous_runs(output)
    print(f'Saved {len(rows)} embeddings to {output}')


if __name__=='__main__': main()
