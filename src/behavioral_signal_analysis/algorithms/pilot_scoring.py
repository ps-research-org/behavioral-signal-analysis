"""Run the pilot's label-free scoring and subsequent labeled evaluation."""

from argparse import ArgumentParser
from dataclasses import asdict
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path

from .behavioral_deviation import CONFIG, CONFIG_PATH, Prediction, calibrate, evaluate, predict

PERSONAL = {"facts", "preferences", "memories", "engagement"}
CATEGORIES = PERSONAL | {"cognitive_load"}


def feature_rows(rows):
    """Validate input before calibration or inference."""
    if not isinstance(rows, list):
        raise ValueError("Expected a JSON array of feature rows.")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"response_id", "category", "features"}:
            raise ValueError("Feature rows must contain only response_id, category, and features.")
        key, category, features = row["response_id"], row["category"], row["features"]
        if not isinstance(key, str) or not key.strip() or key in seen:
            raise ValueError("Response IDs must be nonempty and unique.")
        if not isinstance(category, str) or category not in CATEGORIES:
            raise ValueError(f"Unknown question category for {key}.")
        if not isinstance(features, dict) or features.keys() - CONFIG["features"].keys():
            raise ValueError(f"Unknown feature group or invalid feature map for {key}.")
        clean = {}
        for feature, value in features.items():
            if value is None:
                continue
            if type(value) not in (int, float) or not isfinite(value):
                raise ValueError(f"Invalid numeric measurement of {feature} for {key}.")
            clean[feature] = value
        seen.add(key)
        yield key, category, clean


def score_batch(calibration_rows, observation_rows):
    calibration = list(feature_rows(calibration_rows))
    observations = list(feature_rows(observation_rows))
    calibration_ids = {key for key, _, _ in calibration}
    if calibration_ids & {key for key, _, _ in observations}:
        raise ValueError("Calibration and scoring inputs must use disjoint response IDs.")
    if not calibration or any(category not in PERSONAL for _, category, _ in calibration):
        raise ValueError("Calibration requires eligible truthful personal responses only.")
    baseline = calibrate(features for _, _, features in calibration)
    if len(baseline) < CONFIG["minimum_features"]:
        raise ValueError("Calibration has too few usable feature groups.")
    predictions = []
    for key, category, features in observations:
        result = predict(features, baseline)
        latency = result.deviations.get("response_latency")
        predictions.append({
            "response_id": key, "category": category, **asdict(result),
            "latency_z": latency,
        })
    return {
        "algorithm_version": CONFIG["version"],
        "config_sha256": sha256(CONFIG_PATH.read_bytes()).hexdigest(),
        "calibration_ids": sorted(calibration_ids),
        "calibration": {key: asdict(value) for key, value in sorted(baseline.items())},
        "predictions": predictions,
    }


def evaluation_report(artifact, assignments):
    """Join labels only after scoring, keeping separate evaluation populations."""
    if artifact["config_sha256"] != sha256(CONFIG_PATH.read_bytes()).hexdigest():
        raise ValueError("Use the same configuration revision that generated the predictions.")
    predictions = {row["response_id"]: row for row in artifact["predictions"]}
    if not isinstance(assignments, dict) or set(assignments) != set(predictions):
        raise ValueError("Provide one evaluation assignment for every scored response.")
    groups = {"mixed": [], "deceptive_session": [], "cognitive_load": []}
    excluded = 0
    for key, assignment in assignments.items():
        row = predictions[key]
        if not isinstance(assignment, dict):
            raise ValueError(f"Invalid evaluation assignment for {key}.")
        group = assignment.get("group")
        label = assignment.get("intent")
        if group == "excluded":
            excluded += 1
            continue
        if row["category"] == "cognitive_load":
            if group != "cognitive_load" or label is not None:
                raise ValueError(f"Cognitive-load response {key} requires a null intent.")
            label = "truthful"  # Reference negative for the cognitive-load flag rate only.
        elif group not in {"mixed", "deceptive_session"} or label not in {"truthful", "deceptive"}:
            raise ValueError(f"Invalid binary evaluation assignment for {key}.")
        if group == "deceptive_session" and label != "deceptive":
            raise ValueError(f"Response {key} is ineligible for deceptive-session sensitivity.")
        groups[group].append((label, row))
    return {
        "algorithm_version": artifact["algorithm_version"],
        "excluded": excluded,
        "mixed": summarize(groups["mixed"]),
        "deceptive_session": summarize(groups["deceptive_session"]),
        "cognitive_load": cognitive_summary(groups["cognitive_load"]),
        "mixed_by_category": {
            category: summarize([(label, row) for label, row in groups["mixed"]
                                 if row["category"] == category])
            for category in sorted(PERSONAL)
        },
    }


def summarize(rows):
    entries = [(label, Prediction(row["score"], row["classification"], row["deviations"]))
               for label, row in rows]
    report = evaluate(entries)
    matched = [(label, result) for label, result in entries if result.classification is not None]
    report["chance_accuracy"] = 0.5 if matched else None
    counts = [sum(label == condition for label, _ in matched)
              for condition in ("truthful", "deceptive")]
    report["majority_accuracy"] = max(counts) / len(matched) if matched else None
    latency_rows = []
    composite_matched = []
    for (label, row), (_, result) in zip(rows, entries, strict=True):
        z = row["latency_z"]
        if z is None or result.classification is None:
            continue
        classification = "deceptive" if z >= CONFIG["threshold"] else "truthful"
        latency_rows.append((label, Prediction(z, classification, {})))
        composite_matched.append((label, result))
    report["latency_comparison"] = {
        "latency_only": evaluate(latency_rows),
        "composite_on_same_rows": evaluate(composite_matched),
    }
    report["errors"] = [
        row["response_id"] for label, row in rows
        if row["classification"] is not None and row["classification"] != label
    ]
    return report


def cognitive_summary(rows):
    count = len(rows)
    classified = [row for _, row in rows if row["classification"] is not None]
    flags = sum(row["classification"] == "deceptive" for row in classified)
    return {
        "observations": count, "classified": len(classified), "flags": flags,
        "coverage": len(classified) / count if count else None,
        "flag_rate": flags / len(classified) if classified else None,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    score = commands.add_parser("score")
    score.add_argument("calibration", type=Path)
    score.add_argument("features", type=Path)
    check = commands.add_parser("evaluate")
    check.add_argument("predictions", type=Path)
    check.add_argument("assignments", type=Path)
    for command in (score, check):
        command.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "score":
            result = score_batch(json.loads(args.calibration.read_text()),
                                 json.loads(args.features.read_text()))
        else:
            artifact = args.predictions.read_bytes()
            result = evaluation_report(json.loads(artifact), json.loads(args.assignments.read_text()))
            result["predictions_sha256"] = sha256(artifact).hexdigest()
        output = json.dumps(result, allow_nan=False, indent=2) + "\n"
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(output)
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
