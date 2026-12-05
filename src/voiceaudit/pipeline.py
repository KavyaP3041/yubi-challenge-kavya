"""Audit pipeline: sharded multiprocessing, fail-closed, deterministic, idempotent."""
from __future__ import annotations

import json
import multiprocessing as mp
import os
import time
from typing import Dict, Iterable, Iterator, List, Optional

from .models import Call, CallFormatError, Violation
from .rules import RuleSet

_RS: Optional[RuleSet] = None


def _init(config_path: str) -> None:
    global _RS
    _RS = RuleSet.load(config_path)


def audit_call(call: Call, rs: RuleSet) -> dict:
    """Run every rule; a crashing rule yields AUDIT_ERROR (never a silent pass)."""
    violations: List[Violation] = []
    errors: List[str] = []
    for rid, fn, cfg in rs.active:
        try:
            violations.extend(fn(call, cfg))
        except Exception as e:  # noqa: BLE001 - fail closed on any rule failure
            errors.append(f"{rid}:{type(e).__name__}")
    # invariant: at most one violation per (rule, turn)
    uniq = {(v.rule_id, v.turn_idx): v for v in violations}
    ordered = sorted(uniq.values(), key=lambda v: (v.turn_idx, v.rule_id))
    return {"call_id": call.call_id, "violations": [v.to_dict() for v in ordered],
            "review": rs.review_hits(call), "errors": errors}


def audit_line(line: str, rs: RuleSet, lineno: int = 0) -> dict:
    t0 = time.perf_counter_ns()
    try:
        call = Call.from_dict(json.loads(line))
        res = audit_call(call, rs)
    except (json.JSONDecodeError, CallFormatError) as e:
        res = {"call_id": f"line:{lineno}", "violations": [], "review": [], "errors": [f"UNAUDITABLE:{e}"]}
    res["us"] = (time.perf_counter_ns() - t0) // 1000
    return res


def _worker(batch):
    start, lines = batch
    return [audit_line(l, _RS, start + k) for k, l in enumerate(lines) if l.strip()]


def _batches(path: str, size: int) -> Iterator[tuple]:
    with open(path, encoding="utf-8") as f:
        buf, start = [], 0
        for n, line in enumerate(f):
            buf.append(line)
            if len(buf) == size:
                yield (start, buf)
                buf, start = [], n + 1
        if buf:
            yield (start, buf)


def audit_file(path: str, config_path: str, workers: int = 0, batch: int = 500) -> Dict:
    workers = workers or os.cpu_count() or 1
    results: Dict[str, dict] = {}
    dup = 0
    t0 = time.perf_counter()

    def absorb(rs_list):
        nonlocal dup
        for r in rs_list:
            key = r["call_id"]
            if key in results and not key.startswith("line:"):
                dup += 1  # idempotent: first verdict wins, duplicates are counted not double-counted
            else:
                results[key] = r

    if workers == 1:
        _init(config_path)
        for b in _batches(path, batch):
            absorb(_worker(b))
    else:
        with mp.Pool(workers, initializer=_init, initargs=(config_path,)) as pool:
            for out in pool.imap(_worker, _batches(path, batch)):
                absorb(out)
    wall = time.perf_counter() - t0
    ordered = [results[k] for k in sorted(results)]  # deterministic output order
    return {"results": ordered, "duplicates_skipped": dup, "wall_s": wall, "workers": workers}
