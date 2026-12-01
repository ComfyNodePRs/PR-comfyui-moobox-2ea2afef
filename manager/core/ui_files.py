"""Where the web app and the user themes live and how URL paths into them are resolved. No ComfyUI imports."""
from __future__ import annotations

import json
import os
import re

THEME_FILE = re.compile(r"^[\w.-]+\.css$")
THEME_HEADER = re.compile(r"/\*\s*@lm-theme\s*(\{.*?\})\s*\*/", re.S)
BUILD_HINT = "The MooBox LM web app is not built. Run `bun install` and `bun run build` in the ui folder of the MooBox pack."


def base_href(tail: str) -> str:
    """Relative base for a page below /lm-ui/: ./ for none or one segment, ../ for two, and so on."""
    depth = len([part for part in tail.split("/") if part])
    return "../" * max(depth - 1, 0) or "./"


def inject_base(html: str, tail: str) -> str:
    tag = f'<base href="{base_href(tail)}">'
    if re.search(r"<base\b", html, re.I):
        return re.sub(r"<base\b[^>]*>", tag, html, count=1, flags=re.I)
    return re.sub(r"<head([^>]*)>", lambda match: f"<head{match.group(1)}>{tag}", html, count=1, flags=re.I)


def inside(root: str, relative: str) -> str | None:
    """The file below root named by a URL path, or None when it escapes root or does not exist."""
    root = os.path.realpath(root)
    path = os.path.realpath(os.path.join(root, *[part for part in relative.replace("\\", "/").split("/") if part]))
    if os.path.commonpath([root, path]) != root or not os.path.isfile(path):
        return None
    return path


def list_themes(folder: str) -> list[dict]:
    if not os.path.isdir(folder):
        return []
    themes = []
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if not THEME_FILE.match(name) or not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8", errors="replace") as file:
            found = THEME_HEADER.search(file.read(4096))
        try:
            meta = json.loads(found.group(1)) if found else {}
        except ValueError:
            meta = {}
        stem = name[:-4]
        themes.append({
            "id": str(meta.get("id") or stem),
            "label": str(meta.get("label") or meta.get("id") or stem),
            "scheme": "dark" if meta.get("scheme") == "dark" else "light",
            "description": str(meta.get("description") or ""),
            "href": f"user-themes/{name}",
        })
    return themes
