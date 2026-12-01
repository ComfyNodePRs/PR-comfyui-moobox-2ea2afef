"""Pure functions: the name signature, candidates and their classification, the gates and the description text. Plain values only."""
from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass, field

DAY = 86400
SPLIT = re.compile(r"[\s_\-/\\()\[\]{},;:+|~'\"!?*=@#]+")
FIXED_BASES = ("sd", "sdxl", "xl", "pony", "pdxl", "illustrious", "il", "ilxl", "noob", "noobai", "nai", "flux", "anima", "wan", "qwen", "hunyuan", "chroma")
FORMATS = {"remap", "remapped", "int4", "int8", "nvfp4", "fp4", "fp8", "fp16", "fp32", "bf16", "gguf", "scaled", "pruned", "ema", "convrot", "lora", "locon", "dora", "extracted"}
FLAVOURS = {"plus", "bonus", "high", "low", "noise", "highnoise", "lownoise", "alt", "special", "default", "cute", "matte"}
PRERELEASE = {"beta", "alpha", "wip", "preview", "rc", "test", "early", "pre", "experimental", "draft"}
QUANT = re.compile(r"^q[2-8](k[sml]?|[01])?$")
ROMAN = re.compile(r"^x{0,3}(ix|iv|v?i{0,3})$")
GLUED = re.compile(r"^([a-z]{4,})v(\d+(\.\d+)*[a-z]*)$")
NUMBER = re.compile(r"^v?(\d+(\.\d+)*)([a-z]*)$")
PARAMS = re.compile(r"^\d+(\.\d+)?[bm]$")
ROMAN_VALUES = {"i": 1, "v": 5, "x": 10}


@dataclass
class Signature:
    number: tuple[int, ...] | None = None
    format: frozenset = frozenset()
    flavour: frozenset = frozenset()
    prerelease: frozenset = frozenset()
    words: frozenset = frozenset()


def tokens_of(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text or "").lower()
    return [token for token in (part.strip(".") for part in SPLIT.split(text)) if token]


def normalise_number(text: str) -> tuple[int, ...]:
    parts = [int(part) for part in text.split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def roman_value(token: str) -> int | None:
    if len(token) < 2 or not ROMAN.match(token):
        return None
    total = 0
    for index, char in enumerate(token):
        value = ROMAN_VALUES[char]
        total += -value if index + 1 < len(token) and ROMAN_VALUES[token[index + 1]] > value else value
    return total if 2 <= total <= 39 else None


def signature(name: str | None, base: str, model_bases: list[str] = ()) -> Signature:
    text = unicodedata.normalize("NFKC", name or "").lower()
    text = re.sub(r"q(\d)_k_([sml])", r"q\1k\2", text)
    text = re.sub(r"q(\d)_k", r"q\1k", text)
    text = re.sub(r"q(\d)_(\d)", r"q\1\2", text)
    tokens = [token for token in (part.strip(".") for part in SPLIT.split(text)) if token]
    base_words = set(FIXED_BASES)
    for source in (base, *model_bases):
        base_words |= {token for token in tokens_of(source or "") if any(char.isalpha() for char in token) and len(token) >= 2}
    result = {"number": None, "format": set(), "flavour": set(), "prerelease": set(), "words": set()}

    def number(value: tuple[int, ...], literal: str) -> None:
        if result["number"] is None:
            result["number"] = value
        else:
            result["words"].add(literal)

    def word(token: str) -> None:
        if token in base_words and any(char.isalpha() for char in token) and len(token) >= 2:
            return
        if token in FORMATS or QUANT.match(token):
            result["format"].add(token)
        elif token in FLAVOURS:
            result["flavour"].add(token)
        elif token in PRERELEASE:
            result["prerelease"].add(token)
        else:
            result["words"].add(token)

    queue = list(tokens)
    while queue:
        token = queue.pop(0)
        if PARAMS.match(token):
            continue
        glued = GLUED.match(token)
        if glued:
            word(glued.group(1))
            queue.insert(0, "v" + glued.group(2))
            continue
        found = NUMBER.match(token)
        if found:
            suffix = found.group(3)
            if not suffix:
                number(normalise_number(found.group(1)), token)
            elif suffix in PRERELEASE:
                number(normalise_number(found.group(1)), token)
                result["prerelease"].add(suffix)
            elif token.startswith("v"):
                number(normalise_number(found.group(1)), token)
                result["words"].add(suffix)
            else:
                result["words"].add(token)
            continue
        value = roman_value(token)
        if value is not None:
            number((value,), token)
            continue
        word(token)
    return Signature(result["number"], frozenset(result["format"]), frozenset(result["flavour"]), frozenset(result["prerelease"]), frozenset(result["words"]))


# ---------------------------------------------------------------------------- candidates

def newer(candidate: dict, owned: dict) -> bool:
    """`candidate` is newer than `owned`; both are dicts with `id` and `released` (epoch seconds or None)."""
    if candidate["released"] is not None and owned["released"] is not None:
        return candidate["released"] > owned["released"] or (candidate["released"] == owned["released"] and candidate["id"] > owned["id"])
    return candidate["id"] > owned["id"]


def newest(versions: list[dict]) -> dict:
    return max(versions, key=lambda item: (item["released"] is not None, item["released"] or 0, item["id"]))


def within_day(first: dict, second: dict) -> bool:
    return first["released"] is not None and second["released"] is not None and abs(first["released"] - second["released"]) <= DAY


def classify(base: str, owned: list[dict], candidates: list[dict], model_bases: list[str] = ()) -> dict[int, tuple[str, str]]:
    """Confidence and reason of the candidates of one line (not other-base ones): {candidate id: (confidence, reason)}. Dicts: id, name, released, size."""
    reference = newest(owned)
    sigs = {item["id"]: signature(item["name"], base, model_bases) for item in [*owned, *candidates]}
    n = sigs[reference["id"]]
    answers: dict[int, tuple[str, str]] = {}
    reached: list[dict] = []

    def variants(sig: Signature) -> frozenset:
        return sig.format | sig.flavour
    for candidate in candidates:
        c = sigs[candidate["id"]]
        decided = None
        if not base:
            decided = ("possible", "unknown_base")
        elif candidate["released"] is None or reference["released"] is None:
            decided = ("possible", "unknown_release_date")
        if decided is None:
            decided = rules_before_release(candidate, c, owned, reference, n, sigs, variants)
        if decided is None:
            reached.append(candidate)
        else:
            answers[candidate["id"]] = decided
    releases = group_releases(reached, sigs)
    for group in releases:
        primary = min(group, key=lambda item: (sigs[item["id"]].format != n.format, len(sigs[item["id"]].format), item["released"] if item["released"] is not None else float("inf"), item["id"]))
        for candidate in group:
            c = sigs[candidate["id"]]
            if candidate is not primary:
                answers[candidate["id"]] = ("variant", "looks_like_format_variant")
            elif c.format - n.format:
                answers[candidate["id"]] = ("possible", "variant_tokens")
            elif not (c.words <= n.words or n.words <= c.words):
                answers[candidate["id"]] = ("possible", "parallel_line")
            else:
                answers[candidate["id"]] = ("likely", "next_version_same_base")
    return answers


def rules_before_release(candidate, c, owned, reference, n, sigs, variants):
    for w_item in owned:
        w = sigs[w_item["id"]]
        if w.number == c.number and w.words == c.words and w.prerelease == c.prerelease and variants(w) != variants(c):
            return ("variant", "looks_like_format_variant")

    def higher(w: Signature) -> bool:
        return c.number is not None and w.number is not None and c.number > w.number
    near = [(item, sigs[item["id"]]) for item in owned if within_day(candidate, item) and not higher(sigs[item["id"]])]
    if any(variants(c) - variants(w) for _, w in near):
        return ("variant", "looks_like_format_variant")
    for item, _ in near:
        size_c, size_w = candidate["size"], item["size"]
        if size_c is not None and size_w is not None and abs(size_c - size_w) <= 0.03 * size_w:
            return ("variant", "same_release_variant")
    if near:
        return ("possible", "same_day_as_owned")
    if c.number is not None and n.number is not None and pad(c.number, n.number) < pad(n.number, c.number):
        return ("possible", "lower_version_number")
    equal_numbers = (c.number is not None and n.number is not None and pad(c.number, n.number) == pad(n.number, c.number)) or (c.number is None and n.number is None and c == n)
    if equal_numbers:
        exception = c.words == n.words and c.format == n.format and c.flavour == n.flavour and c.prerelease < n.prerelease
        if not exception:
            return ("possible", "same_version_number")
    if n.number is not None and not (n.words or n.format or n.flavour or n.prerelease) and c.number is None and c.words:
        return ("possible", "new_label")
    if c.flavour and any(sigs[item["id"]].flavour for item in owned) and not any(sigs[item["id"]].flavour == c.flavour for item in owned):
        return ("possible", "sibling_variant")
    return None


def pad(a: tuple, b: tuple) -> tuple:
    size = max(len(a), len(b))
    return a + (0,) * (size - len(a))


def group_releases(reached: list[dict], sigs: dict) -> list[list[dict]]:
    groups: list[list[dict]] = []
    for candidate in sorted(reached, key=lambda item: (item["released"] if item["released"] is not None else float("inf"), item["id"])):
        c = sigs[candidate["id"]]
        for group in groups:
            first = group[0]
            f = sigs[first["id"]]
            if f.number == c.number and f.words == c.words and f.prerelease == c.prerelease and f.flavour == c.flavour and within_day(first, candidate):
                group.append(candidate)
                break
        else:
            groups.append([candidate])
    return groups


# ---------------------------------------------------------------------------- the description as text

BLOCK_END = re.compile(r"</(p|div|li|ul|ol|h[1-6]|tr|blockquote|pre)\s*>", re.I)


def description_text(source) -> str | None:
    if not isinstance(source, str) or not source:
        return None
    text = re.sub(r"<(script|style|iframe)\b[^>]*>.*?</\1\s*>", "", source, flags=re.I | re.S)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = BLOCK_END.sub("\n", text)
    text = re.sub(r"<li\b[^>]*>", "\n- ", text, flags=re.I)
    text = re.sub(r"<[^>]*>", "", text)
    text = html.unescape(text)
    text = text.replace("\t", " ").replace(" ", " ")
    text = "".join(char for char in text if char == "\n" or ord(char) >= 32 and ord(char) != 127)
    lines = [re.sub(r" {2,}", " ", line).strip() for line in text.split("\n")]
    text = "\n".join(line for line in lines if line).strip()
    if not text:
        return None
    return text[:1200] + "…" if len(text) > 1200 else text
