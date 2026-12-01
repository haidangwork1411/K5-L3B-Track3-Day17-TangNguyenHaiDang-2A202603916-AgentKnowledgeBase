"""Calculate paired bootstrap intervals and index-cost break-even from benchmark results."""
from __future__ import annotations

import argparse
import json
import math

import numpy as np

from . import config


def compare(baseline: str, system: str, seed: int = 17, index_cost: float | None = None) -> dict:
    path = config.OUT / "bench_results.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    latest = {(row["system"], row["id"]): row for row in rows}
    expected = {q["id"] for q in json.loads((config.DATA / "questions.json").read_text())}
    paired = []
    for qid in sorted(expected):
        a, b = latest.get((baseline, qid)), latest.get((system, qid))
        if not a or not b or a.get("error") or b.get("error"):
            raise ValueError(f"Missing or failed benchmark result for {qid}: {baseline}, {system}")
        paired.append((a, b))
    diffs = np.array([b["score"] - a["score"] for a, b in paired], dtype=float)
    draws = np.random.default_rng(seed).choice(diffs, size=(1000, len(diffs)), replace=True).mean(axis=1)
    result = {"baseline": baseline, "system": system, "questions": len(diffs),
              "accuracy_difference": float(diffs.mean()),
              "bootstrap_95": [float(x) for x in np.percentile(draws, [2.5, 97.5])], "seed": seed}
    if index_cost is not None:
        if not math.isfinite(index_cost) or index_cost < 0:
            raise ValueError("index cost must be finite and non-negative")
        saving = sum(a["cost_usd"] - b["cost_usd"] for a, b in paired) / len(paired)
        result.update(index_cost_usd=index_cost, saving_per_question_usd=saving,
                      break_even_questions=math.ceil(index_cost / saving) if saving > 0 else None)
    return result


def cost_summary(phase: str) -> dict:
    path = config.OUT / "cost_events.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    rows = [row for row in rows if row["phase"] == phase]
    misses = [row for row in rows if not row["cached"]]
    unique = {row["key"]: row for row in rows}
    return {"phase": phase, "events": len(rows), "cache_hits": len(rows) - len(misses),
            "paid_rate_equivalent_for_new_calls_usd": sum(row["estimated_usd"] for row in misses),
            "actual_provider_charge_usd": None,
            "unique_requests_uncached_equivalent_usd": sum(row["estimated_usd"] for row in unique.values())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("baseline", nargs="?")
    parser.add_argument("system", nargs="?")
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--index-cost", type=float)
    parser.add_argument("--cost-phase")
    args = parser.parse_args()
    if args.cost_phase:
        result = cost_summary(args.cost_phase)
    elif args.baseline and args.system:
        result = compare(args.baseline, args.system, args.seed, args.index_cost)
    else:
        parser.error("provide baseline and system, or --cost-phase")
    print(json.dumps(result, indent=2))
