# Deception pilot 001 data

Keep this experiment's local data together here. The question runner creates
anonymous session directories. Create other directories as needed.

```text
deception_pilot_001/
├── sessions/
│   └── session_001/
│       ├── media/           Original external recording
│       ├── protocol/        Questions and event timestamps
│       ├── annotations/     Private ground-truth annotations
│       └── analysis/        Extracted response features
├── analysis/               Calibration inputs and blinded predictions
├── private/                Condition mapping and evaluation assignments
└── results/                Evaluation reports
```

Git ignores the recordings and generated files here. After the protocol is
finalized, pass `data/experiments/deception_pilot_001` as the question runner's
root for actual sessions. Use a disposable directory for rehearsals.

See the [algorithm guide](../../../docs/experiments/deception_pilot_001/ALGORITHM.md)
and [preregistration](../../../docs/experiments/deception_pilot_001/PREREGISTRATION.md).
