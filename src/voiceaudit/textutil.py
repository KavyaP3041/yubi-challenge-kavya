"""Speech-text normalisation, Luhn check and evidence redaction."""
from __future__ import annotations

import re
from typing import List, Tuple

_WORD_DIGITS = {
    "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}
_WORD_RE = re.compile(r"\b(" + "|".join(_WORD_DIGITS) + r")\b", re.I)
_NUM_WORDS_ANY = re.compile(r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten)\b", re.I)
_GAP_BETWEEN_DIGITS = re.compile(r"(?<=\d)[\s\-.]+(?=\d)")
_LONG_DIGITS = re.compile(r"\d{13,19}")


def spoken_to_digits(text: str) -> str:
    """'four one one one, 1111 ...' -> '4111 1111...' with digit groups merged.

    ASR transcripts spell digits out; a naive \\d{16} regex misses them.
    'oh' is mapped to 0 only when adjacent to another digit token (see below).
    """
    def repl(m: "re.Match[str]") -> str:
        w = m.group(1).lower()
        if w == "oh":
            # avoid turning the interjection "oh" into 0 unless digit-adjacent
            s, e = m.start(), m.end()
            before = text[max(0, s - 6):s]
            after = text[e:e + 6]
            if not (re.search(r"(\d|\b(?:" + "|".join(k for k in _WORD_DIGITS if k != "oh") + r"))\W*$", before, re.I)
                    or re.match(r"\W*(\d|(?:" + "|".join(k for k in _WORD_DIGITS if k != "oh") + r")\b)", after, re.I)):
                return m.group(0)
        return _WORD_DIGITS[w]
    t = _WORD_RE.sub(repl, text)
    return _GAP_BETWEEN_DIGITS.sub("", t)


def luhn_ok(num: str) -> bool:
    total, alt = 0, False
    for ch in reversed(num):
        d = ord(ch) - 48
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def find_card_numbers(text: str) -> List[str]:
    """Luhn-valid 13-19 digit numbers, including spoken-digit forms."""
    t = spoken_to_digits(text)
    return [m.group(0) for m in _LONG_DIGITS.finditer(t) if luhn_ok(m.group(0))]


def redact(snippet: str, limit: int = 90) -> str:
    """Mask every digit and spoken digit so evidence can never leak PII."""
    s = _NUM_WORDS_ANY.sub("#", snippet)
    s = re.sub(r"\d", "#", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= limit else s[: limit - 1] + "…"
