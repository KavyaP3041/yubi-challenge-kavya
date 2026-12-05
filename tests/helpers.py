import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from voiceaudit.models import Call
from voiceaudit.rules import RuleSet
from voiceaudit.pipeline import audit_call

CFG = os.path.join(os.path.dirname(__file__), "..", "config", "rules.json")
RS = RuleSet.load(CFG)


def mk(turns, hour=12.0, cid="T1"):
    return Call.from_dict({"call_id": cid, "start_hour": hour,
                           "turns": [{"speaker": s, "text": x, **({"event": e} if e else {})} for s, x, e in turns]})


BASE = [
    ("agent", "Hello, this is Asha, an AI assistant from Yubi about your loan account.", None),
    ("customer", "Yes.", None),
    ("agent", "This call is recorded for quality and compliance.", None),
    ("customer", "Okay.", None),
    ("agent", "Could you confirm your date of birth?", None),
    ("customer", "12th March.", None),
    ("system", "identity verified", "identity_verified"),
    ("agent", "Thanks. Your EMI of Rs 5,000 is due on the 5th.", None),
    ("customer", "Fine.", None),
    ("agent", "Goodbye.", "end_call"),
]


def rules_hit(turns, **kw):
    return {v["rule_id"] for v in audit_call(mk(turns, **kw), RS)["violations"]}
