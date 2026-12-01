"""Folder and file name templates. No ComfyUI imports."""
from __future__ import annotations

import re

from .fsops import valid_segment

TYPE_WORDS = {"loras": "lora", "checkpoints": "checkpoint", "embeddings": "embedding"}
PLACEHOLDER = re.compile(r"\{([^{}]*)\}")
UNSAFE = re.compile(r'[/\\:*?"<>|\x00-\x1f]')


def clean(value) -> str:
    return UNSAFE.sub("_", str(value)).strip().rstrip(". ")


def first_tag(tags: list[str], priority_text: str, settings: dict) -> str:
    lowered = {tag.casefold(): tag for tag in tags}
    for entry in re.split(r"[,\n\r]+", priority_text or ""):
        entry = entry.strip()
        if not entry:
            continue
        name, _, aliases = entry.partition("(")
        for candidate in [name.strip(), *[alias.strip() for alias in aliases.rstrip(") ").split("|")]]:
            if candidate and candidate.casefold() in lowered:
                return name.strip()
    if settings.get("unsorted_fallback_enabled"):
        return settings.get("unsorted_fallback_folder", "unsorted")
    return tags[0] if tags else ""


def values(row, data: dict, settings: dict, library: str) -> dict[str, str]:
    civitai = data.get("civitai") if isinstance(data.get("civitai"), dict) else {}
    creator = civitai.get("creator") if isinstance(civitai.get("creator"), dict) else {}
    model = civitai.get("model") if isinstance(civitai.get("model"), dict) else {}
    word = TYPE_WORDS.get(library, "lora")
    base = row["base_model"]
    mapped = (settings.get("base_model_path_mappings") or {}).get(base, base)
    tags = [tag for tag in data.get("tags", []) if isinstance(tag, str)] if isinstance(data.get("tags"), list) else []
    return {
        "base_model": clean(mapped), "author": clean(creator.get("username") or ""), "first_tag": clean(first_tag(tags, (settings.get("priority_tags") or {}).get(word, ""), settings)),
        "model_name": clean(model.get("name") or row["model_name"]), "version_name": clean(civitai.get("name") or ""),
        "hash_short": (row["sha256"] or "")[:10], "original_name": clean(data.get("original_file_name") or row["stem"]),
    }


def fill(template: str, found: dict[str, str], names: bool = False) -> str | None:
    """The filled template, or None when a placeholder is unknown or yields nothing (unfillable)."""
    allowed = set(found) if names else set(found) - {"hash_short", "original_name"}
    failed = False

    def replace(match):
        nonlocal failed
        key = match.group(1)
        if key not in allowed or not found[key]:
            failed = True
            return ""
        return found[key]
    text = PLACEHOLDER.sub(replace, template)
    return None if failed else text


def folder_for(row, data: dict, settings: dict, library: str) -> str | None:
    """Relative folder of the download path template, "" for flat, None when unfillable or the library has no template."""
    word = TYPE_WORDS.get(library)
    if word is None:
        return None
    template = (settings.get("download_path_templates") or {}).get(word, "")
    if not template:
        return ""
    filled = fill(template, values(row, data, settings, library))
    if filled is None:
        return None
    parts = [part.strip().rstrip(". ") for part in filled.split("/")]
    return "/".join(parts) if parts and all(part and valid_segment(part) for part in parts) else None
