"""ComfyUI workflow files: the two formats, the facts of a list item, the content
comparison of a write-back and the shapes of a download. No ComfyUI imports."""
from __future__ import annotations

import io
import json
import posixpath
import zipfile

from .library import GGUF, MODEL_EXTENSIONS
from .natural import natural_key

MAX_BYTES = 32 * 1024 * 1024
MAX_FACTS = 500
MODEL_SUFFIXES = (*MODEL_EXTENSIONS, GGUF)
# Keys of `extra` that say nothing about the graph: the editor's view and the canvas marker.
VIEW_KEYS = ("ds", "moobox_lm")


def workflow_format(document) -> str | None:
    """`ui` (the editor's graph), `api` (the prompt object) or None for anything else."""
    if not isinstance(document, dict):
        return None
    if isinstance(document.get("nodes"), list) and "links" in document:
        return "ui"
    if document and all(isinstance(node, dict) and isinstance(node.get("class_type"), str) and isinstance(node.get("inputs"), dict) for node in document.values()):
        return "api"
    return None


def parse(data: bytes) -> tuple[dict, str] | None:
    """(document, format) of the bytes of a file, or None when they are no workflow."""
    if len(data) > MAX_BYTES:
        return None
    try:
        document = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    kind = workflow_format(document)
    return (document, kind) if kind else None


def _sorted(values) -> list[str]:
    return sorted(set(values), key=lambda text: (natural_key(text), text))[:MAX_FACTS]


def _loader_names(text: str) -> list[str]:
    """The names of a MooBox loader list (the JSON text of its `loras` widget), else []."""
    if not text.startswith("["):
        return []
    try:
        entries = json.loads(text)
    except ValueError:
        return []
    if not isinstance(entries, list):
        return []
    return [entry["name"] for entry in entries if isinstance(entry, dict) and isinstance(entry.get("name"), str) and entry["name"]]


def facts(document: dict, kind: str) -> dict:
    """workflow_format, node_count, node_classes and model_refs of a list item."""
    if kind == "api":
        nodes = list(document.values())
        classes = [node["class_type"] for node in nodes]
        values = [value for node in nodes for value in node["inputs"].values()]
    else:
        definitions = document.get("definitions") if isinstance(document.get("definitions"), dict) else {}
        subgraphs = [graph for graph in definitions.get("subgraphs") or [] if isinstance(graph, dict)] if isinstance(definitions.get("subgraphs"), list) else []
        holders = {graph.get("id") for graph in subgraphs}
        nodes = [node for graph in (document, *subgraphs) if isinstance(graph.get("nodes"), list) for node in graph["nodes"] if isinstance(node, dict)]
        classes = [node["type"] for node in nodes if isinstance(node.get("type"), str) and node["type"] not in holders]
        values = []
        for node in nodes:
            widgets = node.get("widgets_values")
            values += list(widgets.values()) if isinstance(widgets, dict) else widgets if isinstance(widgets, list) else []
    refs = []
    for value in values:
        if isinstance(value, str):
            if value.lower().endswith(MODEL_SUFFIXES):
                refs.append(value)
            refs += _loader_names(value)
    return {"workflow_format": kind, "node_count": len(nodes), "node_classes": _sorted(classes), "model_refs": _sorted(refs)}


def content_key(document: dict) -> dict:
    """The document without the view state and the marker of `extra`; an `extra` left empty counts as absent."""
    key = dict(document)
    extra = key.pop("extra", None)
    if isinstance(extra, dict):
        extra = {name: value for name, value in extra.items() if name not in VIEW_KEYS}
    if extra not in (None, {}):
        key["extra"] = extra
    return key


def without_marker(document: dict) -> dict:
    """The document as it is written to a file: `extra.moobox_lm` never is."""
    extra = document.get("extra")
    if not isinstance(extra, dict) or "moobox_lm" not in extra:
        return document
    return {**document, "extra": {name: value for name, value in extra.items() if name != "moobox_lm"}}


def from_download(data: bytes, stem: str) -> bytes | None:
    """The bytes of the workflow a download holds: the file itself, or the one workflow member of a ZIP, or among
    several the one whose stem equals the library file's (case-insensitive). Members are read in memory; None when nothing fits."""
    if parse(data):
        return data
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return None
    found = []
    with archive:
        for member in archive.infolist():
            if member.is_dir() or member.flag_bits & 1 or member.file_size > MAX_BYTES:
                continue
            try:
                content = archive.read(member)
            except (zipfile.BadZipFile, NotImplementedError, OSError, RuntimeError):
                continue
            if parse(content):
                found.append((posixpath.splitext(posixpath.basename(member.filename))[0], content))
    if len(found) == 1:
        return found[0][1]
    named = [content for name, content in found if name.casefold() == stem.casefold()]
    return named[0] if len(named) == 1 else None
