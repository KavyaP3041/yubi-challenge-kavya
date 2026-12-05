"""Call/Turn data model with strict validation (fail closed on malformed input)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional, Tuple

SPEAKERS = {"agent", "customer", "system"}


class CallFormatError(ValueError):
    """Raised when a call record cannot be audited reliably."""


@dataclass(frozen=True)
class Turn:
    idx: int
    speaker: str
    text: str
    event: Optional[str] = None  # e.g. identity_verified, transfer_to_human, end_call


@dataclass(frozen=True)
class Call:
    call_id: str
    start_hour: float  # customer-local hour of day, [0, 24)
    turns: Tuple[Turn, ...]

    @staticmethod
    def from_dict(d: Any) -> "Call":
        if not isinstance(d, dict):
            raise CallFormatError("record is not an object")
        cid = d.get("call_id")
        if not isinstance(cid, str) or not cid:
            raise CallFormatError("missing call_id")
        hour = d.get("start_hour")
        if isinstance(hour, bool) or not isinstance(hour, (int, float)) or not (0 <= hour < 24):
            raise CallFormatError("start_hour must be a number in [0, 24)")
        raw = d.get("turns")
        if not isinstance(raw, list) or not raw:
            raise CallFormatError("turns must be a non-empty list")
        turns = []
        for i, t in enumerate(raw):
            if not isinstance(t, dict):
                raise CallFormatError(f"turn {i} is not an object")
            sp, tx, ev = t.get("speaker"), t.get("text"), t.get("event")
            if sp not in SPEAKERS:
                raise CallFormatError(f"turn {i}: bad speaker")
            if not isinstance(tx, str):
                raise CallFormatError(f"turn {i}: text must be a string")
            if ev is not None and not isinstance(ev, str):
                raise CallFormatError(f"turn {i}: event must be a string")
            turns.append(Turn(i, sp, tx, ev))
        return Call(cid, float(hour), tuple(turns))


@dataclass(frozen=True)
class Violation:
    rule_id: str
    severity: str
    turn_idx: int
    evidence: str  # always PII-redacted

    def to_dict(self) -> dict:
        return {"rule_id": self.rule_id, "severity": self.severity,
                "turn_idx": self.turn_idx, "evidence": self.evidence}
