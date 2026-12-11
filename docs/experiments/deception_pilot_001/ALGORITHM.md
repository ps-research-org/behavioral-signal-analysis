# Behavioral deviation algorithm v1.0 draft

This pilot tests whether a participant's measured behavior during deliberately
false answers differs from their own baseline during truthful answers. The
continuous output measures behavioral deviation. The categorical output is an
experimental prediction for this protocol. The score has no probability
interpretation and has not been validated as a deception indicator.

## Data partitions

Use the eligible personal responses from the fully truthful interview for
calibration. The target is 28 observations. The tool accepts smaller batches
for technical rehearsals. Each feature requires at least two valid calibration
measurements. This computational minimum is especially sensitive to outliers
and is not a proposed study sample size.

Put the mixed session's personal responses in the primary analysis group and
the verified intentionally false personal responses from the fully deceptive
session in a separate sensitivity group. Exclude ambiguous, partially truthful,
unusable, and uncertain responses from binary metrics. Analyze cognitive-load
responses separately, including cognitive-load responses from the truthful
interview. Keep the condition mapping and response intent in a separate
evaluation file until predictions have been finalized.

## Calculation

For feature \(j\), calculate the mean of its eligible calibration measurements
and the sample standard deviation using denominator \(n_j-1\). Use the larger
of that standard deviation and the preassigned feature floor as its scale.

```text
scale[j] = max(sample_sd[j], floor[j])
z[j] = (observed[j] - mean[j]) / scale[j]
D = sum(abs(z[j]) for available j) / count(available j)
```

A feature is available when a calibration reference and a finite observation
both exist. A score requires eight or more features. With all ten groups each
has weight 0.10. With eight groups each has weight 0.125. Missing values stay
missing. A response with fewer than eight groups is unclassified and still
counts toward coverage. The artifact retains signed z-scores for inspection.

For the pilot, classify D >= 1.5 as predicted deceptive and D < 1.5 as predicted
truthful. The cutoff is provisional. For example, eight available features with
absolute z-scores 2, 2, 2, 2, 1, 1, 1, and 1 average to 1.5 and meet the cutoff.

| Feature | Expected measurement | Scale floor |
| --- | --- | ---: |
| Response latency | Seconds from question audio end to first response speech | 0.10 |
| Disfluency rate | Filled pauses and marked disfluencies per 100 words | 1.0 |
| Pause ratio | Internal speech pause duration divided by response speech span | 0.02 |
| Vocal pitch | Median voiced fundamental frequency in Hz | 5.0 |
| Speech rate | Words per minute over the response speech span | 5.0 |
| Gaze deviation | Fraction of usable tracked frames outside the reference gaze region | 0.02 |
| Blink rate | Blink count per minute of usable video | 2.0 |
| Facial activity | Mean absolute frame-to-frame activation change per second | 0.02 |
| Head movement | Angular movement per second in degrees | 1.0 |
| Body movement | Movement per second normalized by shoulder width | 0.02 |

These are the intended inputs, with floors defined in `deception_pilot.json`.
The scorer consumes precomputed response measurements. Before recording,
finalize the extraction and quality-control rules, including pause duration,
tracking-confidence thresholds, and segmentation when speech overlaps a prompt.
Use JSON null or omit a group for an unavailable measurement. Zero is a real
measurement and should only be supplied when the measurement supports it.

## Run locally

Use a private, ignored location under `data/experiments/deception_pilot_001/`. Create separate JSON
arrays for calibration and inference with the following row shape. This short
example shows the shape only and does not contain enough features to score.

```json
[
  {
    "response_id": "session_001:q01",
    "category": "facts",
    "features": {"response_latency": 1.2, "speech_rate": 120, "vocal_pitch": null}
  }
]
```

Accepted categories are `facts`, `preferences`, `memories`, `engagement`,
and `cognitive_load`. IDs must be unique across the two inputs. Calibration
contains only eligible truthful personal responses selected in advance. Keep
session conditions, transcripts, and labels out of both scoring inputs. Create the `analysis`, `private`, and `results` directories as needed.

```bash
uv run python -m behavioral_signal_analysis.algorithms.pilot_scoring score \
  data/experiments/deception_pilot_001/analysis/calibration.json data/experiments/deception_pilot_001/analysis/features.json data/experiments/deception_pilot_001/analysis/predictions.json
```

After predictions have been saved, provide an assignment object keyed by each
scored response ID. Use `truthful` or `deceptive` intent for `mixed`, only
`deceptive` for `deceptive_session`, and JSON null for `cognitive_load`.
Use `excluded` for omitted responses, with no intent required.

```json
{
  "session_002:q01": {"group": "mixed", "intent": "truthful"},
  "session_002:q02": {"group": "cognitive_load", "intent": null},
  "session_002:q03": {"group": "excluded"}
}
```

```bash
uv run python -m behavioral_signal_analysis.algorithms.pilot_scoring evaluate \
  data/experiments/deception_pilot_001/analysis/predictions.json data/experiments/deception_pilot_001/private/assignments.json data/experiments/deception_pilot_001/results/report.json
```

Both commands require a new output filename. The prediction artifact records
the algorithm version, config digest, calibration IDs and parameters, and
per-response results. Evaluation records the prediction file digest and
requires the original config revision.

## Read the report

Read coverage alongside accuracy, balanced accuracy, precision, recall,
specificity, F1, false-positive and false-negative rates, and ROC-AUC.
Performance metrics use classified responses. Undefined metrics are JSON null.
ROC-AUC uses pairwise ranking of continuous scores with half-credit for ties.
Review error response IDs locally to examine false positives and negatives.
The cognitive-load flag rate uses classified cognitive-load responses and
should be read with its coverage. Those responses do not enter binary metrics.

Compare accuracy with an equal-probability random guess (expected accuracy 0.5)
and the observed majority-class proportion. The draft latency-only comparison
uses the signed latency z-score, flagging delays at or above 1.5 standard
deviations. It compares the latency model and the composite on the same
classified rows with usable latency. These comparisons are descriptive.

One participant and one recording per condition limit inference. Question
difficulty, cognitive effort, camera angle, fatigue, prompt timing, and session
order could shift multiple features. The scores are correlated within sessions.
Do not infer general accuracy from these repeated observations. Freeze the
protocol and implementation before any real recordings are evaluated. Changes
to the threshold, features, or exclusion rules after inspection require a new
version and fresh evaluation data.
