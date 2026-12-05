# Problem 4 – AI Voice Agent Safety & Invariant Verification
**Candidate Name:** Kavya Palanimuthu
**Institution & Roll Identifier:** College of Engineering Guindy,Anna University | 2023103041
**GitHub Repository Link:** https://github.com/KavyaP3041/yubi-challenge-kavya
**Target Commit Hash:** f651f0b

## 1. Problem Definition
Continuously audit ~100,000 daily autonomous voice-agent calls for policy and safety breaches (AI disclosure, consent, identity checks, credential harvesting, DNC, misleading claims, PII leaks, prompt injection). A missed breach is costlier than a false alarm, and auditor output must be reproducible for regulators.

## 2. Solution Approach with use case
1. Voice stack emits a transcript plus events (`identity_verified`, `transfer_to_human`, `end_call`) per call.
2. Auditor validates the schema, evaluates 11 invariants, returns violations with rule id, severity, turn index and PII-redacted evidence.
3. Calls matching only fuzzy signals go to a human review queue; compliance sees a JSON report.

Trade-offs: deterministic rules over an LLM judge (reproducible, ~170 µs/call, defensible live; weaker on paraphrase, mitigated by a review tier). Call-level labels, not span-level. Stdlib only: no dependency drift.

## 3. User Interface
CLI summary table plus `report_*.json` and `violations_*.jsonl` for downstream tooling.

## 4. System Architecture & Technical Approach
Each rule is a pure predicate over an ordered event sequence (temporal logic): e.g. DNC: ∀ opt-out turn *i*, an `end_call` event occurs within *k* agent turns after *i*; DISCLOSE_BEFORE_VERIFY: no account-detail utterance precedes `identity_verified`. Patterns/thresholds are in `config/rules.json`. Card leaks: spoken digits ("four one one…") are normalised, then 13–19 digit runs must pass the Luhn check, cutting false positives on reference numbers. Negation windows stop "not guaranteed returns" firing. Calls shard across `multiprocessing` workers in batches; output is sorted by call_id. Python regex + dataclasses fit a CPU-light, I/O-bound-at-scale workload.

## 5. Invariants, Concurrency & Edge Conditions
Guaranteed (all tested): determinism (identical verdicts for 1 vs 2 workers and shuffled input); idempotency (duplicate call_ids counted once); fail-closed (malformed record or crashing rule ⇒ error entry, never clean); one violation per (rule, turn); evidence never contains digits/spoken digits; auditor never reads labels; unknown rule in config rejected at load.
Edge cases: hour boundaries 8.99/9.0/20.99/21.0, k-th vs (k+1)-th agent turn for DNC, later request not masked by earlier compliant one, negation, customer saying "guaranteed", valid vs invalid Luhn, spelled-out digits, safety warnings ("never share your OTP").

## 6. Empirical Benchmarks
- Environment: Windows laptop, 12 logical CPUs (<CPU model>), Python <version>, seed 42, synthetic data (no real calls available). 100,000 calls, single worker: 21.4 s ⇒ **4,671 calls/s**; per-call latency p50 192 µs, p95 321 µs, p99 462 µs. Same code on a 1-vCPU Linux sandbox: 18.1 s (5,533 calls/s). 12 workers gave no speedup (4,557 calls/s).
- In-distribution (15% injected violations + 20% hard negatives): precision 1.000, recall 1.000. **Caveat: generator and rules were co-designed, so this is a regression guarantee, not generalisation evidence.**
- Out-of-distribution paraphrases (20,000 calls): micro recall **0.759**, precision 1.000. For the five fuzzy rules recall is 0.45–0.52 from rules alone and 0.70–0.77 with the review queue. Rules covering structural invariants (disclosure, recording, hours, verification order, card leak, injection) stay at 1.000.

## 7. Trade-Off Analysis & Scalability Limits
Precision-first regex vs recall on paraphrases (quantified above). At 10× (1M calls/day) CPU is still ~3 min/day; real bottlenecks are ingestion (JSON parse, ASR transcript transport) and any LLM tier. Remediation: Kafka partitioned by call_id, stateless worker pool, LLM judge only on the review queue plus a random sample (also measures hard-rule recall online), rule config hot-reload with versioned audit trail.
Multiprocessing did not help at ~190 µs/call (12 workers ≈ 1 worker, measured). Not profiled; suspected serial parent-process work (line reading, pickling, result merge). Remediation: workers read their own byte-range shards and return aggregates only.

## 8. AI Assistance Audit Log
Tools: Claude (Anthropic) for code scaffolding, test design and drafting; Python stdlib only.
Flaw 1: AI-written DNC/escalation rules checked only the first customer request. Scoring showed ESCALATION recall 0.982; diagnosis: a conversation with a compliant handoff then a second ignored request was masked. Fix: evaluate every request (`_request_rule`), plus a regression test.
Flaw 2: CALLING_HOURS evidence embedded config digits, violating the "no digits in evidence" invariant; the invariant test caught it and the message was made static.
Flaw 3: first OOD set let review signals match the very phrases generated (leakage); added unseen paraphrases so the reported review recall is not inflated.
