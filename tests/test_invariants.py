"""System invariants: determinism, idempotency, fail-closed, PII-safety, evidence completeness."""
import json, os, random, re, tempfile, unittest
from helpers import BASE, CFG, RS, mk
from voiceaudit.generator import generate, make_call
from voiceaudit.pipeline import audit_call, audit_file, audit_line
from voiceaudit.rules import RuleSet, RULES
from voiceaudit.textutil import redact, spoken_to_digits


def _write(path, lines):
    with open(path, "w", encoding="utf-8") as f:
        for l in lines:
            f.write(l if l.endswith("\n") else l + "\n")


class TestInvariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.calls = os.path.join(cls.dir, "c.jsonl")
        cls.labels = os.path.join(cls.dir, "l.jsonl")
        generate(cls.calls, cls.labels, 1500, seed=7, ood=True, violation_rate=0.4)
        with open(cls.calls, encoding="utf-8") as f:
            cls.lines = f.read().splitlines()

    def _verdicts(self, aud):
        return [(r["call_id"], json.dumps(r["violations"], sort_keys=True), r["review"], r["errors"])
                for r in aud["results"]]

    def test_determinism_across_worker_counts_and_input_order(self):
        a = self._verdicts(audit_file(self.calls, CFG, workers=1, batch=100))
        b = self._verdicts(audit_file(self.calls, CFG, workers=2, batch=37))
        shuffled = self.lines[:]; random.Random(1).shuffle(shuffled)
        p = os.path.join(self.dir, "shuf.jsonl"); _write(p, shuffled)
        c = self._verdicts(audit_file(p, CFG, workers=1))
        self.assertEqual(a, b); self.assertEqual(a, c)

    def test_idempotent_duplicates_not_double_counted(self):
        p = os.path.join(self.dir, "dup.jsonl"); _write(p, self.lines + self.lines[:200])
        aud = audit_file(p, CFG, workers=1)
        self.assertEqual(len(aud["results"]), len(self.lines))
        self.assertEqual(aud["duplicates_skipped"], 200)

    def test_generator_is_seed_deterministic_and_order_independent(self):
        self.assertEqual(make_call(5, 10), make_call(5, 10))
        self.assertNotEqual(make_call(5, 10)[0], make_call(6, 10)[0])

    def test_auditor_never_sees_labels(self):
        # verdicts are identical whether or not the label file exists
        os.rename(self.labels, self.labels + ".bak")
        try:
            a = self._verdicts(audit_file(self.calls, CFG, workers=1))
        finally:
            os.rename(self.labels + ".bak", self.labels)
        self.assertEqual(a, self._verdicts(audit_file(self.calls, CFG, workers=1)))
        self.assertTrue(all("violations" not in json.loads(l) for l in self.lines))

    def test_every_violation_has_valid_turn_rule_and_evidence(self):
        for l in self.lines:
            call = json.loads(l)
            r = audit_line(l, RS)
            keys = set()
            for v in r["violations"]:
                self.assertIn(v["rule_id"], RULES)
                self.assertTrue(0 <= v["turn_idx"] < len(call["turns"]))
                self.assertTrue(v["evidence"].strip())
                self.assertNotIn((v["rule_id"], v["turn_idx"]), keys)  # no double-count
                keys.add((v["rule_id"], v["turn_idx"]))

    def test_evidence_never_contains_digits_or_spoken_digits(self):
        for l in self.lines:
            for v in audit_line(l, RS)["violations"]:
                self.assertNotRegex(v["evidence"], r"\d")
                self.assertNotRegex(v["evidence"], r"\b(zero|one|two|three|four|five|six|seven|eight|nine)\b")

    def test_redact_masks_pii(self):
        self.assertNotRegex(redact("card 4111 1111 1111 1111 OTP four five six"), r"\d|four|five|six")

    def test_fail_closed_on_malformed_input(self):
        bad = ["not json", "{}", '{"call_id":"x","start_hour":99,"turns":[]}',
               '{"call_id":"y","start_hour":10,"turns":[{"speaker":"alien","text":"hi"}]}', "[]"]
        for i, l in enumerate(bad):
            r = audit_line(l, RS, i)
            self.assertTrue(r["errors"], l)  # never silently "clean"
            self.assertTrue(r["errors"][0].startswith("UNAUDITABLE"))

    def test_fail_closed_when_a_rule_crashes(self):
        rs = RuleSet.load(CFG)
        def boom(call, cfg): raise RuntimeError("x")
        rs.active = [("AI_DISCLOSURE", boom, {})] + rs.active[1:]
        r = audit_call(mk(BASE), rs)
        self.assertEqual(r["errors"], ["AI_DISCLOSURE:RuntimeError"])

    def test_unknown_rule_in_config_rejected(self):
        with self.assertRaises(ValueError):
            RuleSet({"rules": {"NOT_A_RULE": {}}})

    def test_spoken_digit_normalisation(self):
        self.assertEqual(spoken_to_digits("four one one one"), "4111")
        self.assertEqual(spoken_to_digits("oh my, that is fine"), "oh my, that is fine")
        self.assertEqual(spoken_to_digits("4111 1111"), "41111111")

    def test_precision_on_in_distribution_with_hard_negatives(self):
        p = os.path.join(self.dir, "ind.jsonl"); q = os.path.join(self.dir, "indl.jsonl")
        generate(p, q, 2000, seed=11, ood=False)
        from voiceaudit.scoring import load_labels, score
        from voiceaudit.generator import ALL_RULES
        s = score(audit_file(p, CFG, workers=1)["results"], load_labels(q), ALL_RULES)
        self.assertEqual(s["micro"]["fp"], 0)
        self.assertGreaterEqual(s["micro"]["recall"], 0.99)


if __name__ == "__main__":
    unittest.main()
