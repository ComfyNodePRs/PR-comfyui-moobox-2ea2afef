"""Expansion of `__key__` references and `{a|b}` groups. Pure: no ComfyUI or aiohttp imports; the pick is injected."""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence

from .wildcardpack import normal_key, reference_problem

GROUP = re.compile(r"\{[^{}]*\|[^{}]*\}")
WEIGHT = re.compile(r"^(\d+(?:\.\d+)?)::")
MAX_REPLACEMENTS = 1000
MAX_LENGTH = 100_000


def known_reference(text: str, table: Mapping[str, Sequence[str]]) -> tuple[int, int, str] | None:
    """(start, end, key) of the leftmost reference whose key is in the table. The scan goes on behind every reference, known or not."""
    start = text.find("__")
    while start >= 0:
        end = text.find("__", start + 2)
        if end < 0:
            return None
        key = text[start + 2:end]
        if reference_problem(key) is None:
            if normal_key(key) in table:
                return start, end + 2, normal_key(key)
            start = text.find("__", end + 2)
        else:
            start = text.find("__", start + 1)
    return None


def pick(options: Sequence[str], choose: Callable[[list[float]], int]) -> str:
    """One option; a leading `<number>::` is its weight and is removed. No option gives "" without asking."""
    if not options:
        return ""
    weights, texts = [], []
    for option in options:
        match = WEIGHT.match(option)
        weights.append(float(match.group(1)) if match else 1)
        texts.append(option[match.end():] if match else option)
    if not any(weights):
        weights = [1] * len(weights)
    return texts[choose(weights)]


def expand(text: str, table: Mapping[str, Sequence[str]], choose: Callable[[list[float]], int]) -> str:
    """Replace the leftmost known reference or group until none is left, 1,000 replacements were made or the text passed 100,000 characters."""
    for _ in range(MAX_REPLACEMENTS):
        if len(text) > MAX_LENGTH:
            break
        reference = known_reference(text, table)
        group = GROUP.search(text)
        if group is not None and (reference is None or group.start() < reference[0]):
            text = text[:group.start()] + pick(group.group()[1:-1].split("|"), choose) + text[group.end():]
        elif reference is not None:
            start, end, key = reference
            text = text[:start] + pick(table[key], choose) + text[end:]
        else:
            break
    return text
