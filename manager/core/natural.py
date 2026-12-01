"""Natural sort keys and alphabet buckets. No ComfyUI imports."""
from __future__ import annotations

import re

RUNS = re.compile(r"\d+|\D+", re.ASCII)
# Ranges of the 漢 bucket.
CJK = ((0x3040, 0x30FF), (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xAC00, 0xD7AF), (0xF900, 0xFAFF), (0x20000, 0x2FA1F))
LETTERS = ["#", *"ABCDEFGHIJKLMNOPQRSTUVWXYZ", "@", "漢"]


def natural_key(text: str) -> str:
    """A string whose plain code point order is the natural order of `text`.

    Digit runs sort before text runs and by number (a four digit length prefix, then the digits without leading zeros);
    a text that is a prefix of another sorts first because the shorter key ends first.
    """
    parts = []
    for run in RUNS.findall(text.casefold()):
        if run[0] in "0123456789":
            digits = run.lstrip("0") or "0"
            parts.append(f"\x02{len(digits):04d}{digits}")
        else:
            parts.append(f"\x03{run}")
    return "".join(parts)


def letter_bucket(name: str) -> str:
    name = name.strip()
    if not name:
        return "@"
    first = name[0]
    if first.isascii() and first.isalpha():
        return first.upper()
    if first.isascii() and first.isdigit():
        return "#"
    code = ord(first)
    if any(low <= code <= high for low, high in CJK):
        return "漢"
    return "@"
