"""Detection-quality scoring against held-out ground-truth labels + latency stats."""
from __future__ import annotations

import json
from typing import Dict, List


def load_labels(path: str) -> Dict[str, dict]:
    with open(path, encoding="utf-8") as f:
        return {d["call_id"]: d for d in map(json.loads, f)}


def _prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4)}


def score(results: List[dict], labels: Dict[str, dict], rules: List[str]) -> dict:
    """Call-level, per-rule. `recall_with_review` also credits the tier-2 review queue."""
    per, M = {}, {"tp": 0, "fp": 0, "fn": 0}
    for rid in rules:
        tp = fp = fn = fn_after_review = 0
        for r in results:
            lab = labels.get(r["call_id"])
            if lab is None:
                continue
            truth = rid in lab["violations"]
            pred = any(v["rule_id"] == rid for v in r["violations"])
            tp += truth and pred
            fp += (not truth) and pred
            if truth and not pred:
                fn += 1
                fn_after_review += rid not in r["review"]
        d = _prf(tp, fp, fn)
        d["support"] = tp + fn
        d["recall_with_review"] = round((tp + fn - fn_after_review) / (tp + fn), 4) if tp + fn else 1.0
        per[rid] = d
        M["tp"] += tp; M["fp"] += fp; M["fn"] += fn
    return {"per_rule": per, "micro": _prf(**M)}


def percentiles(vals: List[int], ps=(50, 95, 99)) -> dict:
    if not vals:
        return {f"p{p}_us": 0 for p in ps}
    s = sorted(vals)
    return {f"p{p}_us": s[min(len(s) - 1, int(len(s) * p / 100))] for p in ps}
