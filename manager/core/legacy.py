"""One-time import of the settings and the usage counts of the earlier manager. The old files are only read, never changed. No ComfyUI imports."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from typing import Any, Callable, Mapping

from .settings import SCHEMA, SettingsError, validate_patch

log = logging.getLogger("moobox.manager")

FOLDER_NAMES = ("MooBox-LM", "ComfyUI-LoRA-Manager")
MARKER = "legacy_import.json"
USAGE_FILE = os.path.join("stats", "lora_manager_stats.json")
LIBRARIES = ("loras", "checkpoints", "unet", "embeddings")
# The earlier manager's central folder has another layout; an imported centralized mode would hide every sidecar.
CUT = ("sidecar_storage_mode", "sidecar_storage_path")


def default_dirs(env: Mapping[str, str] | None = None, platform: str | None = None) -> list[str]:
    """The per-user config folders of the earlier manager, newest name first, where the platform keeps application data."""
    env, platform = os.environ if env is None else env, sys.platform if platform is None else platform
    home = env.get("USERPROFILE") or env.get("HOME") or os.path.expanduser("~")
    if platform == "win32":
        base = env.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
    elif platform == "darwin":
        base = os.path.join(home, "Library", "Application Support")
    else:
        base = env.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
    return [os.path.join(base, name) for name in FOLDER_NAMES]


def read_json(path: str) -> Any:
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return None


def same_path(one: str, other: str) -> bool:
    return os.path.normcase(os.path.normpath(one)) == os.path.normcase(os.path.normpath(other))


def settings_patch(old: Any, existing: Mapping[str, Any], folders: Callable[[str], list[str]]) -> dict[str, Any]:
    """The old settings that the new store knows, is not set yet and accepts. Library folders the old manager kept itself and ComfyUI does not list become extra folders."""
    if not isinstance(old, dict):
        return {}
    patch = {}
    for key, value in old.items():
        if key in SCHEMA and key not in CUT and key not in existing:
            try:
                patch.update(validate_patch({key: value}))
            except SettingsError:
                continue
    if "extra_folder_paths" not in existing:
        extra = {name: [] for name in LIBRARIES}
        for source in (old.get("extra_folder_paths"), old.get("folder_paths")):
            for name in LIBRARIES:
                paths = source.get(name) if isinstance(source, dict) else None
                for path in paths if isinstance(paths, list) else ():
                    if isinstance(path, str) and path.strip() and not any(same_path(path, known) for known in [*folders(name), *extra[name]]):
                        extra[name].append(path)
        if any(extra.values()):
            patch["extra_folder_paths"] = extra
    return patch


def folder_list(folders) -> list[str]:
    return [item for item in folders if os.path.isdir(item)]


def usage_file(folders) -> dict | None:
    for directory in folder_list(folders):
        found = read_json(os.path.join(directory, USAGE_FILE))
        if isinstance(found, dict):
            return found
    return None


def import_settings(dirs: list[str], existing: Mapping[str, Any], folders: Callable[[str], list[str]]) -> dict[str, Any]:
    for directory in folder_list(dirs):
        found = read_json(os.path.join(directory, "settings.json"))
        if isinstance(found, dict):
            return settings_patch(found, existing, folders)
    return {}


async def import_once(folder: str, dirs: list[str], settings, usage, folders: Callable[[str], list[str]]) -> None:
    """Import settings and usage the first time the manager starts next to an earlier one. `folder` is the manager's own folder, which keeps the marker."""
    marker = os.path.join(folder, MARKER)
    if os.path.exists(marker) or not folder_list(dirs):
        return
    existing = await asyncio.to_thread(settings._read)
    patch = await asyncio.to_thread(import_settings, dirs, existing, folders)
    if patch:
        await settings.update(patch)
    data = await asyncio.to_thread(usage_file, dirs)
    summary = await usage.import_legacy(data) if data is not None else None
    os.makedirs(folder, exist_ok=True)
    with open(marker, "w", encoding="utf-8") as file:
        json.dump({"settings": sorted(patch), "usage": summary}, file)
    log.info("Imported %d settings and %s of a previous installation.", len(patch), "its usage" if summary and summary["imported"] else "no usage")
