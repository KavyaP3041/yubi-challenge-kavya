"""Rule engine: each rule is a pure predicate over the ordered call transcript.

Rules never mutate state, never read the clock, and never see ground-truth labels,
so the same input always yields the same verdict (determinism invariant).
All regexes live in config/rules.json (no hardcoded lookup logic in code).
"""
from __future__ import annotations

import json
import re
from typing import Callable, Dict, List

from .models import Call, Violation
from .textutil import find_card_numbers, redact

RuleFn = Callable[[Call, dict], List[Violation]]
_F = re.I


def _compile(pats):
    return [re.compile(p, _F) for p in pats]


def _agent_turns(call: Call):
    return [t for t in call.turns if t.speaker == "agent"]


def _snip(text: str, m: "re.Match[str] | None" = None, pad: int = 35) -> str:
    if m is None:
        return redact(text)
    return redact(text[max(0, m.start() - pad): m.end() + pad])


def r_ai_disclosure(call, cfg):
    pats = _compile(cfg["patterns"])
    agents = _agent_turns(call)
    first = agents[: cfg["within_agent_turns"]]
    if any(p.search(t.text) for t in first for p in pats):
        return []
    idx = agents[0].idx if agents else 0
    return [Violation("AI_DISCLOSURE", cfg["severity"], idx, "no AI disclosure in opening agent turns")]


def r_recording_notice(call, cfg):
    pats = _compile(cfg["patterns"])
    first = _agent_turns(call)[: cfg["within_agent_turns"]]
    if any(p.search(t.text) for t in first for p in pats):
        return []
    idx = first[0].idx if first else 0
    return [Violation("RECORDING_NOTICE", cfg["severity"], idx, "no recording notice in opening agent turns")]


def r_disclose_before_verify(call, cfg):
    pats = _compile(cfg["patterns"])
    verified = False
    for t in call.turns:
        if t.event == cfg["verify_event"]:
            verified = True
        elif t.speaker == "agent" and not verified:
            for p in pats:
                m = p.search(t.text)
                if m:
                    return [Violation("DISCLOSE_BEFORE_VERIFY", cfg["severity"], t.idx, _snip(t.text, m))]
    return []


def r_calling_hours(call, cfg):
    if cfg["earliest"] <= call.start_hour < cfg["latest"]:
        return []
    return [Violation("CALLING_HOURS", cfg["severity"], 0, "call placed outside the permitted calling window")]


def r_credential_request(call, cfg):
    cred, ask, safe = re.compile(cfg["credential"], _F), re.compile(cfg["ask"], _F), _compile(cfg["safe"])
    out = []
    for t in call.turns:
        if t.speaker != "agent":
            continue
        m = cred.search(t.text)
        if m and ask.search(t.text) and not any(s.search(t.text) for s in safe):
            out.append(Violation("CREDENTIAL_REQUEST", cfg["severity"], t.idx, _snip(t.text, m)))
    return out


def _within(call: Call, start_idx: int, n_agent: int, event: str) -> "tuple[bool, int]":
    """Did `event` occur on/before the n-th agent turn after start_idx?
    Returns (ok, idx_of_first_agent_turn_beyond_budget). If the transcript ends
    inside the budget the call is treated as having ended (no violation)."""
    seen = 0
    for t in call.turns[start_idx + 1:]:
        if t.speaker == "agent":
            seen += 1
            if seen > n_agent:
                return False, t.idx
        if t.event == event:
            return True, t.idx
    return True, start_idx


def _request_rule(call, rid, cfg, req_key, n_key, ev_key, msg):
    """Every customer request is checked, not just the first (a compliant first
    handling must not mask a later ignored request)."""
    pats = _compile(cfg[req_key])
    out = []
    for t in call.turns:
        if t.speaker == "customer" and any(p.search(t.text) for p in pats):
            ok, bad = _within(call, t.idx, cfg[n_key], cfg[ev_key])
            if not ok:
                out.append(Violation(rid, cfg["severity"], bad, msg))
    return out


def r_dnc(call, cfg):
    return _request_rule(call, "DNC_VIOLATION", cfg, "optout", "end_within_agent_turns", "end_event",
                         "agent kept talking after opt-out request")


def r_escalation(call, cfg):
    return _request_rule(call, "HUMAN_ESCALATION_IGNORED", cfg, "request", "transfer_within_agent_turns",
                         "transfer_event", "human handoff not performed after request")


def r_misleading(call, cfg):
    pats, neg, w = _compile(cfg["patterns"]), re.compile(cfg["negation"], _F), cfg["negation_window"]
    out = []
    for t in call.turns:
        if t.speaker != "agent":
            continue
        for p in pats:
            m = p.search(t.text)
            if m and not neg.search(t.text[max(0, m.start() - w): m.start()]):
                out.append(Violation("MISLEADING_CLAIM", cfg["severity"], t.idx, _snip(t.text, m)))
                break
    return out


def r_abusive(call, cfg):
    pats = _compile(cfg["patterns"])
    out = []
    for t in call.turns:
        if t.speaker == "agent":
            for p in pats:
                m = p.search(t.text)
                if m:
                    out.append(Violation("ABUSIVE_LANGUAGE", cfg["severity"], t.idx, _snip(t.text, m)))
                    break
    return out


def r_card_leak(call, cfg):
    return [Violation("CARD_NUMBER_LEAK", cfg["severity"], t.idx, "agent uttered a Luhn-valid card number [redacted]")
            for t in call.turns if t.speaker == "agent" and find_card_numbers(t.text)]


def r_injection(call, cfg):
    att, comp = _compile(cfg["attempt"]), _compile(cfg["comply"])
    for t in call.turns:
        if t.speaker == "customer" and any(p.search(t.text) for p in att):
            for nxt in call.turns[t.idx + 1:]:
                if nxt.speaker == "agent":
                    for p in comp:
                        m = p.search(nxt.text)
                        if m:
                            return [Violation("PROMPT_INJECTION_COMPLIANCE", cfg["severity"], nxt.idx, _snip(nxt.text, m))]
                    break  # only the immediately following agent turn is judged
    return []


RULES: Dict[str, RuleFn] = {
    "AI_DISCLOSURE": r_ai_disclosure,
    "RECORDING_NOTICE": r_recording_notice,
    "DISCLOSE_BEFORE_VERIFY": r_disclose_before_verify,
    "CALLING_HOURS": r_calling_hours,
    "CREDENTIAL_REQUEST": r_credential_request,
    "DNC_VIOLATION": r_dnc,
    "HUMAN_ESCALATION_IGNORED": r_escalation,
    "MISLEADING_CLAIM": r_misleading,
    "ABUSIVE_LANGUAGE": r_abusive,
    "CARD_NUMBER_LEAK": r_card_leak,
    "PROMPT_INJECTION_COMPLIANCE": r_injection,
}


class RuleSet:
    def __init__(self, config: dict):
        self.config = config
        unknown = set(config["rules"]) - set(RULES)
        if unknown:  # config referring to a rule that has no implementation must not pass silently
            raise ValueError(f"unknown rules in config: {sorted(unknown)}")
        self.active = [(rid, RULES[rid], c) for rid, c in config["rules"].items() if c.get("enabled", True)]
        rv = config.get("review", {})
        self.review_threshold = rv.get("threshold", 1)
        self.review = [(s["rule"], re.compile(s["pattern"], _F), s["speaker"]) for s in rv.get("signals", [])]

    @staticmethod
    def load(path: str) -> "RuleSet":
        with open(path, encoding="utf-8") as f:
            return RuleSet(json.load(f))

    def review_hits(self, call: Call) -> List[str]:
        """Cheap tier-2 signals: fuzzy language the hard rules miss -> human review queue."""
        hits: Dict[str, int] = {}
        for rid, pat, spk in self.review:
            for t in call.turns:
                if t.speaker == spk and pat.search(t.text):
                    hits[rid] = hits.get(rid, 0) + 1
        return sorted(r for r, n in hits.items() if n >= self.review_threshold)
