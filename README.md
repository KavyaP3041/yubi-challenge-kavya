# voiceaudit — Problem 4: AI Voice Agent Safety & Invariant Verification

Deterministic, **fail-closed** auditor that checks every call of an autonomous voice agent
(100,000 calls/day) against 11 policy/safety invariants, with a cheap tier-2 review queue for
fuzzy language the hard rules cannot catch. Python 3.12 **standard library only** (nothing to pin).

## One command
```bash
make run          # or:  docker build -t voiceaudit . && docker run --rm voiceaudit
```
Generates 100,000 labelled synthetic calls (+20,000 out-of-distribution calls), audits them,
prints per-rule precision/recall, throughput, latency percentiles, and writes
`out/report_*.json` and `out/violations_*.jsonl`. Takes ~30 s on one core (limit: 3 min).

```bash
make test         # 29 unit / edge-case / invariant tests
```

## Execution flow
```
transcript events (JSONL) ─▶ strict schema validation ─▶ 11 rule predicates (config/rules.json)
                                   │ malformed ⇒ UNAUDITABLE        │ crash ⇒ AUDIT_ERROR   (never "pass")
                                   ▼                                ▼
                         tier-2 review signals ─▶ per-call verdict ─▶ sorted, de-duplicated report
```
Ground-truth labels live in a separate file and are used only by `scoring.py`.

## Layout
- `src/voiceaudit/models.py` strict call schema · `rules.py` rule engine · `textutil.py` spoken-digit
  normalisation, Luhn, PII redaction · `pipeline.py` sharded multiprocessing · `generator.py` synthetic
  data · `scoring.py` metrics · `cli.py`
- `config/rules.json` all patterns, thresholds and severities (add/disable rules without code edits)
- `tests/` rules, invariants, performance floor

## Plug into production
`audit_call()` is a pure function of one call, so it drops into a Kafka/SQS consumer unchanged.
