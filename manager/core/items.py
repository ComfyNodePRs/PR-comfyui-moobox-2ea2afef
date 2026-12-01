"""The cache row of a library file: `build_row` plus what the workflow and wildcard libraries read from the file itself. Runs in worker threads; no ComfyUI imports."""
from __future__ import annotations

import hashlib
import json
import os

from . import workflowfile
from .library import FileInfo, build_row
from .wildcardpack import MAX_PACK, parse_pack


def _read(path: str, limit: int) -> bytes | None:
    try:
        if os.path.getsize(path) > limit:
            return None
        with open(path, "rb") as file:
            return file.read()
    except OSError:
        return None


def _file_row(info: FileInfo, library: str, root: str, sub_type: str, sidecar: dict | None, data: bytes, fields: dict) -> dict:
    """A row whose hash is the one of the bytes just read and whose item carries the library's own fields; no base model."""
    sha = hashlib.sha256(data).hexdigest()
    row = build_row(info, library, root, sub_type, sidecar, sha)
    item = {**json.loads(row["item"]), **fields, "sha256": sha, "base_model": ""}
    row.update(sha256=sha, hash_status="completed", base_model="", base_lower="", key_base="", item=json.dumps(item, ensure_ascii=False))
    return row


def item_row(info: FileInfo, library: str, root: str, sub_type: str, sidecar: dict | None, hashed: str = "") -> dict | None:
    """The row of a file as a scan builds it; None for a file of the workflow or wildcard library that is no item."""
    if library == "workflows":
        data = _read(info.path, workflowfile.MAX_BYTES)
        found = workflowfile.parse(data) if data is not None else None
        return _file_row(info, library, root, sub_type, sidecar, data, workflowfile.facts(*found)) if found else None
    if library == "wildcards":
        data = _read(info.path, MAX_PACK)
        if data is None:
            return None
        pack = parse_pack(os.path.basename(info.path), data)
        fields = {"wildcard_format": pack.format, "entry_count": len(pack.sources), "value_count": sum(len(source.values) for source in pack.sources),
                  "errors": pack.errors, "unsupported_files": pack.unsupported, "entries": pack.entries()}
        row = _file_row(info, library, root, sub_type, sidecar, data, fields)
        row["pack"] = pack.sources
        return row
    return build_row(info, library, root, sub_type, sidecar, hashed)
