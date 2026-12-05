"""CLI:  python -m voiceaudit run | generate | audit"""
from __future__ import annotations

import argparse
import json
import os
import platform
import sys

from . import __version__
from .generator import ALL_RULES, generate
from .pipeline import audit_file
from .scoring import load_labels, percentiles, score

DEFAULT_CFG = os.path.join(os.path.dirname(__file__), "..", "..", "config", "rules.json")


def _report(out, aud, labels, tag):
    res = aud["results"]
    n = len(res)
    sev_rule = {}
    flagged = errors = review_only = 0
    by_rule = {}
    for r in res:
        if r["errors"]:
            errors += 1
        if r["violations"]:
            flagged += 1
        elif r["review"]:
            review_only += 1
        for v in r["violations"]:
            by_rule[v["rule_id"]] = by_rule.get(v["rule_id"], 0) + 1
            sev_rule[v["rule_id"]] = v["severity"]
    lat = percentiles([r["us"] for r in res])
    rep = {
        "tag": tag, "version": __version__, "calls": n, "flagged_calls": flagged,
        "review_queue_only": review_only, "audit_errors": errors,
        "duplicates_skipped": aud["duplicates_skipped"],
        "throughput_calls_per_s": round(n / aud["wall_s"], 1), "wall_s": round(aud["wall_s"], 2),
        "workers": aud["workers"], "latency_per_call": lat,
        "violations_by_rule": dict(sorted(by_rule.items(), key=lambda kv: -kv[1])),
        "env": {"python": platform.python_version(), "cpu_count": os.cpu_count(), "platform": platform.platform()},
    }
    if labels:
        rep["quality"] = score(res, labels, ALL_RULES)
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, f"report_{tag}.json"), "w") as f:
        json.dump(rep, f, indent=2)
    with open(os.path.join(out, f"violations_{tag}.jsonl"), "w") as f:
        for r in res:
            if r["violations"] or r["errors"]:
                f.write(json.dumps({k: r[k] for k in ("call_id", "violations", "review", "errors")}) + "\n")
    return rep


def _print(rep):
    print(f"\n=== voiceaudit [{rep['tag']}] ===")
    print(f"calls={rep['calls']:,}  flagged={rep['flagged_calls']:,}  review-only={rep['review_queue_only']:,}  "
          f"audit_errors={rep['audit_errors']}  dup_skipped={rep['duplicates_skipped']}")
    print(f"throughput={rep['throughput_calls_per_s']:,} calls/s over {rep['wall_s']}s on {rep['workers']} worker(s); "
          f"per-call latency {rep['latency_per_call']}")
    q = rep.get("quality")
    if q:
        print(f"{'rule':30s} {'prec':>6s} {'rec':>6s} {'rec+rev':>8s} {'supp':>6s}")
        for rid, d in q["per_rule"].items():
            print(f"{rid:30s} {d['precision']:6.3f} {d['recall']:6.3f} {d['recall_with_review']:8.3f} {d['support']:6d}")
        m = q["micro"]
        print(f"{'MICRO':30s} {m['precision']:6.3f} {m['recall']:6.3f}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="voiceaudit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate"); g.add_argument("--calls", type=int, default=100000)
    g.add_argument("--seed", type=int, default=42); g.add_argument("--ood", action="store_true")
    g.add_argument("--out", default="out")
    a = sub.add_parser("audit"); a.add_argument("--calls-file", required=True); a.add_argument("--labels")
    a.add_argument("--config", default=DEFAULT_CFG); a.add_argument("--workers", type=int, default=0)
    a.add_argument("--out", default="out"); a.add_argument("--tag", default="audit")
    r = sub.add_parser("run", help="generate in-distribution + OOD data, audit both, report")
    r.add_argument("--calls", type=int, default=100000); r.add_argument("--seed", type=int, default=42)
    r.add_argument("--config", default=DEFAULT_CFG); r.add_argument("--workers", type=int, default=0)
    r.add_argument("--out", default="out")
    ns = ap.parse_args(argv)

    if ns.cmd == "generate":
        os.makedirs(ns.out, exist_ok=True)
        generate(os.path.join(ns.out, "calls.jsonl"), os.path.join(ns.out, "labels.jsonl"), ns.calls, ns.seed, ns.ood)
    elif ns.cmd == "audit":
        aud = audit_file(ns.calls_file, ns.config, ns.workers)
        labels = load_labels(ns.labels) if ns.labels else None
        _print(_report(ns.out, aud, labels, ns.tag))
    else:
        os.makedirs(ns.out, exist_ok=True)
        ood_n = max(1000, ns.calls // 5)
        for tag, n, seed, ood in (("in_dist", ns.calls, ns.seed, False), ("ood", ood_n, ns.seed + 1, True)):
            cf, lf = os.path.join(ns.out, f"calls_{tag}.jsonl"), os.path.join(ns.out, f"labels_{tag}.jsonl")
            generate(cf, lf, n, seed, ood)
            aud = audit_file(cf, ns.config, ns.workers)
            _print(_report(ns.out, aud, load_labels(lf), tag))
    return 0


if __name__ == "__main__":
    sys.exit(main())
