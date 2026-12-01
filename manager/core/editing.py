"""Validation and application of metadata edits, quantization detection and the safetensors header. No ComfyUI imports."""
from __future__ import annotations

import json
import os
import re
import struct
from typing import Any

from .natural import natural_key
from .sidecar import DetailError

LEVELS = (0, 1, 2, 4, 8, 16, 32)
MAX_HEADER = 100 * 1024 * 1024
MAX_TRAINED = 1000
FP8_TYPES = ("F8_E4M3", "F8_E5M2")
GGUF_LEVEL = re.compile(r"(?:^|[^a-z0-9])(q\d(?:_[a-z0-9]+)*)$", re.I)
CONTROL = re.compile(r"[\x00-\x1f]")
CONTROL_NOTES = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def invalid(message: str) -> DetailError:
    return DetailError("invalid_parameter", message, 400)


def _text(name: str, value: Any, maximum: int, minimum: int = 0, strip: bool = True) -> str:
    if not isinstance(value, str):
        raise invalid(f"{name} must be text.")
    if CONTROL.search(value):
        raise invalid(f"{name} must not contain control characters.")
    text = value.strip() if strip else value
    if not minimum <= len(text) <= maximum:
        raise invalid(f"{name} must have {minimum} to {maximum} characters.")
    return text


def _bool(name: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise invalid(f"{name} must be true or false.")
    return value


def _level(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value not in LEVELS:
        raise invalid(f"{name} must be one of {', '.join(map(str, LEVELS))}.")
    return value


def clean_tags(name: str, value: Any, maximum: int = 500, length: int = 100) -> list[str]:
    if not isinstance(value, list) or len(value) > maximum or not all(isinstance(item, str) for item in value):
        raise invalid(f"{name} must be a list of at most {maximum} text values.")
    cleaned: dict[str, None] = {}
    for item in value:
        if CONTROL.search(item):
            raise invalid(f"{name} must not contain control characters.")
        tag = item.strip().casefold()
        if len(tag) > length:
            raise invalid(f"{name} entries have at most {length} characters.")
        if tag:
            cleaned[tag] = None
    return list(cleaned)


def clean_words(value: Any) -> list[str]:
    if not isinstance(value, list) or len(value) > 500 or not all(isinstance(item, str) for item in value):
        raise invalid("trainedWords must be a list of at most 500 text values.")
    words: dict[str, None] = {}
    for item in value:
        if CONTROL.search(item) or len(item) > 1000:
            raise invalid("trainedWords entries must be text of at most 1,000 characters.")
        if item.strip():
            words[item.strip()] = None
    return list(words)


def validate_save(body: dict) -> dict:
    """The edits of a save-metadata body as {field: value to store}; raises invalid_parameter before anything is written."""
    fields = {key: value for key, value in body.items() if key not in ("file_path", "model_path")}
    if not fields:
        raise invalid("Nothing to update.")
    edits: dict[str, Any] = {}
    for key, value in fields.items():
        if key == "notes":
            if not isinstance(value, str) or len(value) > 100_000 or CONTROL_NOTES.search(value):
                raise invalid("notes must be text of at most 100,000 characters without control characters.")
            edits[key] = value
        elif key == "tags":
            edits[key] = clean_tags("tags", value)
        elif key in ("favorite", "skip_metadata_refresh"):
            edits[key] = _bool(key, value)
        elif key == "model_name":
            edits[key] = _text(key, value, 255, 1)
        elif key == "base_model":
            edits[key] = _text(key, value, 100)
        elif key == "usage_tips":
            if not isinstance(value, str) or len(value) > 10_000:
                raise invalid("usage_tips must be a JSON object as text of at most 10,000 characters.")
            try:
                parsed = json.loads(value)
            except ValueError:
                parsed = None
            if not isinstance(parsed, dict):
                raise invalid("usage_tips must hold a JSON object.")
            edits[key] = value
        elif key == "preview_nsfw_level":
            edits[key] = _level(key, value)
        elif key == "quantization":
            if value is not None and (not isinstance(value, str) or len(value.strip()) > 32 or CONTROL.search(value)):
                raise invalid("quantization must be text of at most 32 characters or null.")
            edits[key] = value.strip() if isinstance(value, str) else None
        elif key == "civitai":
            if not isinstance(value, dict) or set(value) != {"trainedWords"}:
                raise invalid("civitai may only hold trainedWords.")
            edits[key] = {"trainedWords": clean_words(value["trainedWords"])}
        else:
            raise invalid(f"{key} cannot be edited here.")
    return edits


def validate_bulk(body: dict) -> tuple[list[str], dict, list[str], bool]:
    paths = body.get("file_paths")
    if not isinstance(paths, list) or not paths or not all(isinstance(path, str) for path in paths):
        raise invalid("file_paths must be a non-empty list of text values.")
    if len(paths) > 2000:
        raise invalid("file_paths holds at most 2,000 paths.")
    updates = body.get("updates", {})
    if not isinstance(updates, dict):
        raise invalid("updates must be an object.")
    cleaned: dict[str, Any] = {}
    for key, value in updates.items():
        if key == "favorite" or key == "skip_metadata_refresh":
            cleaned[key] = _bool(key, value)
        elif key == "base_model":
            cleaned[key] = _text(key, value, 100)
        elif key == "preview_nsfw_level":
            cleaned[key] = _level(key, value)
        else:
            raise invalid(f"updates cannot hold {key}.")
    add = body.get("add_tags", [])
    tags = clean_tags("add_tags", add, maximum=500)
    dry = body.get("dry_run", False)
    if not isinstance(dry, bool):
        raise invalid("dry_run must be true or false.")
    if not cleaned and not tags:
        raise invalid("Nothing to update.")
    return paths, cleaned, tags, dry


def apply_edits(data: dict, edits: dict, detect=None) -> tuple[dict, dict]:
    """The new sidecar object and the extra answer fields. `detect()` returns (quantization, source) for a reset."""
    new = dict(data)
    answer: dict = {}
    for key, value in edits.items():
        if key == "civitai":
            civitai = dict(new["civitai"]) if isinstance(new.get("civitai"), dict) else {}
            civitai["trainedWords"] = value["trainedWords"]
            new["civitai"] = civitai
        elif key == "quantization":
            if value:
                new["quantization"], new["quantization_source"] = value.upper(), "manual"
            else:
                found, source = detect() if detect else (None, None)
                new["quantization"] = found
                if source:
                    new["quantization_source"] = source
                else:
                    new.pop("quantization_source", None)
            answer = {"quantization": new["quantization"], "quantization_source": new.get("quantization_source")}
        else:
            new[key] = value
    return new, answer


def apply_bulk(data: dict, updates: dict, add_tags: list[str]) -> dict:
    new = dict(data)
    new.update(updates)
    if add_tags:
        existing = [tag for tag in new.get("tags", []) if isinstance(tag, str)] if isinstance(new.get("tags"), list) else []
        known = {tag.casefold() for tag in existing}
        for tag in add_tags:
            if tag not in known:
                existing.append(tag)
                known.add(tag)
        new["tags"] = existing
    return new


# ---------------------------------------------------------------------------- safetensors

def read_header(path: str) -> dict:
    """The header object of a safetensors file; only 8 + N bytes are read. Raises invalid_file."""
    problem = DetailError("invalid_file", "The file has no readable safetensors header.", 400)
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as file:
            prefix = file.read(8)
            if len(prefix) < 8:
                raise problem
            (length,) = struct.unpack("<Q", prefix)
            if length == 0 or length > MAX_HEADER or length > size - 8:
                raise problem
            raw = file.read(length)
    except OSError:
        raise problem from None
    try:
        header = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise problem from None
    if not isinstance(header, dict):
        raise problem
    return header


def _json_text(value: Any) -> Any:
    if not isinstance(value, str):
        return None
    try:
        return json.loads(value)
    except ValueError:
        return None


def trained_words(header: dict) -> tuple[list[list], str | None]:
    metadata = header.get("__metadata__")
    metadata = metadata if isinstance(metadata, dict) else {}
    counts: dict[str, int] = {}
    frequency = _json_text(metadata.get("ss_tag_frequency"))
    if isinstance(frequency, dict):
        for folder in frequency.values():
            if not isinstance(folder, dict):
                continue
            for tag, count in folder.items():
                word = str(tag).replace("﻿", "").strip()
                if word and isinstance(count, (int, float)) and not isinstance(count, bool):
                    counts[word] = counts.get(word, 0) + int(count)
    ordered = sorted(counts.items(), key=lambda pair: (-pair[1], natural_key(pair[0]), pair[0]))[:MAX_TRAINED]
    tokens: dict[str, None] = {}
    datasets = _json_text(metadata.get("ss_datasets"))
    if isinstance(datasets, list):
        for dataset in datasets:
            for subset in (dataset.get("subsets") if isinstance(dataset, dict) and isinstance(dataset.get("subsets"), list) else []):
                token = subset.get("class_tokens") if isinstance(subset, dict) else None
                if isinstance(token, str) and token.strip():
                    tokens[token.strip()] = None
    return [[word, count] for word, count in ordered], (", ".join(tokens) or None)


# ---------------------------------------------------------------------------- quantization

def detect_quantization(path: str, civitai: Any) -> tuple[str | None, str | None]:
    """Content first (GGUF level in the name, FP8 tensors), then the Civitai file's precision."""
    name = os.path.basename(path)
    stem, extension = os.path.splitext(name)
    extension = extension.lower()
    if extension == ".gguf":
        found = GGUF_LEVEL.search(stem)
        if found:
            return found.group(1).upper(), "content"
    elif extension in (".safetensors", ".sft"):
        try:
            header = read_header(path)
        except DetailError:
            header = {}
        if any(isinstance(value, dict) and value.get("dtype") in FP8_TYPES for key, value in header.items() if key != "__metadata__"):
            return "FP8", "content"
    files = civitai.get("files") if isinstance(civitai, dict) else None
    if isinstance(files, list):
        entries = [entry for entry in files if isinstance(entry, dict)]
        chosen = next((entry for entry in entries if str(entry.get("name", "")).casefold() == name.casefold()), None) or next((entry for entry in entries if entry.get("primary") is True), None)
        metadata = chosen.get("metadata") if chosen else None
        precision = str(metadata.get("fp") or "").strip().lower() if isinstance(metadata, dict) else ""
        if precision and precision not in ("fp16", "bf16", "fp32"):
            return precision.upper(), "civitai"
    return None, None
