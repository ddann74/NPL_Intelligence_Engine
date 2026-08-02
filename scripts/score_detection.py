#!/usr/bin/env python3
"""
Scores app/patterns.classify() against fixtures/labeled_moments.json and prints
per-event-type precision, recall, and F1. Writes the same data as JSON to
bench_results/detection.json.

IMPORTANT: fixtures/labeled_moments.json is currently synthetic (hand-written), not
extracted from real broadcasts. Numbers from this script describe fit-to-fixture, not
proven real-world accuracy. See PRD.md section 8 and fixtures/labeled_moments.json._meta.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.patterns import classify, PATTERNS  # noqa: E402

FIXTURE_PATH = os.path.join(os.path.dirname(__file__), "..", "fixtures", "labeled_moments.json")
OUTPUT_PATH = os.path.join(os.path.dirname(__file__), "..", "bench_results", "detection.json")

# PRD.md section 9 targets — deliberately conservative, NOT the source report's numbers.
F1_TARGETS = {
    "goal": 0.85,
    "yellow_card": 0.80,
    "red_card": 0.80,
    "substitution": 0.75,
    "penalty": 0.75,
    "own_goal": 0.65,
}


def score():
    with open(FIXTURE_PATH) as f:
        data = json.load(f)
    entries = data["entries"]

    event_types = list(PATTERNS.keys())
    results = {}

    for event_type in event_types:
        tp = fp = fn = 0
        for entry in entries:
            predicted = event_type in classify(entry["text"])
            actual = entry["true_label"] == event_type
            if predicted and actual:
                tp += 1
            elif predicted and not actual:
                fp += 1
            elif not predicted and actual:
                fn += 1
        precision = tp / (tp + fp) if (tp + fp) else None
        recall = tp / (tp + fn) if (tp + fn) else None
        f1 = (
            2 * precision * recall / (precision + recall)
            if precision is not None and recall is not None and (precision + recall) > 0
            else None
        )
        results[event_type] = {
            "tp": tp, "fp": fp, "fn": fn,
            "precision": round(precision, 3) if precision is not None else None,
            "recall": round(recall, 3) if recall is not None else None,
            "f1": round(f1, 3) if f1 is not None else None,
            "f1_target": F1_TARGETS[event_type],
            "meets_target": (f1 is not None and f1 >= F1_TARGETS[event_type]),
        }

    output = {
        "_meta": {
            "fixture_source": data["_meta"]["source"],
            "warning": "Scores are against a SYNTHETIC fixture set, not real broadcasts.",
        },
        "results": results,
    }

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    with open(OUTPUT_PATH, "w") as f:
        json.dump(output, f, indent=2)

    print(f"{'Event type':<15} {'TP':>4} {'FP':>4} {'FN':>4} {'Precision':>10} {'Recall':>8} {'F1':>6} {'Target':>7} {'Meets?':>7}")
    for event_type, r in results.items():
        print(f"{event_type:<15} {r['tp']:>4} {r['fp']:>4} {r['fn']:>4} "
              f"{str(r['precision']):>10} {str(r['recall']):>8} {str(r['f1']):>6} "
              f"{r['f1_target']:>7} {str(r['meets_target']):>7}")
    print(f"\nWritten to {OUTPUT_PATH}")
    return output


if __name__ == "__main__":
    score()
