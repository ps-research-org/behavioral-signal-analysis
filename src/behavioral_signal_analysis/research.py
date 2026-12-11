"""Experiment registry, calibration, scoring, and evaluation for the pilot."""

from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from statistics import mean, stdev
from typing import Iterable, Mapping
import json

CONFIG_PATH = Path(__file__).with_name("deception_pilot.json")
CONFIG = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Calibration:
    mean: float
    deviation: float


@dataclass(frozen=True)
class Prediction:
    score: float | None
    classification: str | None
    deviations: dict[str, float]


def calibrate(rows: Iterable[Mapping[str, float]]) -> dict[str, Calibration]:
    """Accept only feature rows explicitly selected for truthful calibration."""
    rows = list(rows)
    baseline = {}
    for feature, definition in CONFIG["features"].items():
        values = [row[feature] for row in rows if feature in row and isfinite(row[feature])]
        if len(values) >= CONFIG["minimum_calibration_values"]:
            baseline[feature] = Calibration(mean(values), max(stdev(values), definition["floor"]))
    return baseline


def predict(features: Mapping[str, float], baseline: Mapping[str, Calibration]) -> Prediction:
    """Score one observation using only features and the fixed calibration."""
    deviations = {
        feature: (features[feature] - reference.mean) / reference.deviation
        for feature, reference in baseline.items()
        if feature in CONFIG["features"] and feature in features and isfinite(features[feature])
    }
    if len(deviations) < CONFIG["minimum_features"]:
        return Prediction(None, None, deviations)
    score = mean(map(abs, deviations.values()))
    return Prediction(
        score, "deceptive" if score >= CONFIG["threshold"] else "truthful", deviations
    )


def evaluate(rows: Iterable[tuple[str, Prediction]]) -> dict:
    """Evaluate joined binary labels and predictions after the blind analysis."""
    rows = list(rows)
    if any(label not in {"deceptive", "truthful"} for label, _ in rows):
        raise ValueError("Evaluation requires eligible binary ground-truth labels.")
    classified = [(label, pred) for label, pred in rows if pred.classification is not None]
    tp = sum(a == b.classification == "deceptive" for a, b in classified)
    tn = sum(a == b.classification == "truthful" for a, b in classified)
    fp = sum(a == "truthful" and b.classification == "deceptive" for a, b in classified)
    fn = sum(a == "deceptive" and b.classification == "truthful" for a, b in classified)

    def ratio(numerator, denominator):
        return numerator / denominator if denominator else None

    positive = [p.score for label, p in classified if label == "deceptive"]
    negative = [p.score for label, p in classified if label == "truthful"]
    recall = ratio(tp, tp + fn)
    specificity = ratio(tn, tn + fp)
    return {
        "observations": len(rows),
        "coverage": ratio(len(classified), len(rows)),
        "unclassified_rate": ratio(len(rows) - len(classified), len(rows)),
        "confusion_matrix": {"tp": tp, "tn": tn, "fp": fp, "fn": fn},
        "accuracy": ratio(tp + tn, len(classified)),
        "balanced_accuracy": mean((recall, specificity)) if positive and negative else None,
        "precision": ratio(tp, tp + fp),
        "recall": recall,
        "specificity": specificity,
        "f1": ratio(2 * tp, 2 * tp + fp + fn),
        "false_positive_rate": ratio(fp, fp + tn),
        "false_negative_rate": ratio(fn, fn + tp),
        "roc_auc": ratio(
            sum((p > n) + 0.5 * (p == n) for p in positive for n in negative),
            len(positive) * len(negative),
        ),
    }
