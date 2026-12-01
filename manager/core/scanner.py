"""One blocking scan of a library against the cache. Runs in a worker thread; no ComfyUI imports."""
from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from .db import Database, save_model
from .items import item_row
from .library import Root, path_key, read_sidecar, walk
from .sidecar import Layout

BATCH_ROWS = 500
BATCH_SECONDS = 1.0
CHECK_EVERY = 200


@dataclass
class Scope:
    roots: frozenset[str] | None = None
    folder: str | None = None


@dataclass
class ScanResult:
    added: int = 0
    removed: int = 0
    updated: int = 0
    scanned_roots: list[str] = field(default_factory=list)
    skipped_roots: list[str] = field(default_factory=list)
    cancelled: bool = False


def _reachable(path: str) -> bool:
    try:
        with os.scandir(path):
            return True
    except OSError:
        return False


def scan_library(database: Database, library: str, roots: list[Root], scope: Scope, full: bool, cancel: threading.Event,
                 progress: Callable[[int], None], layout: Layout, hook: Callable[[], None] | None = None) -> ScanResult:
    """Reconcile the cached rows of one library with the disk. Never writes below a root."""
    if hook:
        hook()
    result = ScanResult()
    connection = database.connect()
    try:
        in_scope = [root for root in roots if scope.roots is None or path_key(root.path) in scope.roots]
        configured = [root.path for root in roots]
        # Rows of roots that are no longer configured go first.
        marks = ", ".join("?" * len(configured))
        connection.execute(f"DELETE FROM models WHERE library = ?{f' AND root NOT IN ({marks})' if configured else ''}", [library, *configured])
        visited: set[str] = set()
        started = time.monotonic()
        pending = 0
        seen_files = 0
        for root in in_scope:
            if cancel.is_set():
                break
            if not _reachable(root.path):
                result.skipped_roots.append(root.path)
                continue
            result.scanned_roots.append(root.path)
            walked: set[str] = set()
            failed: list[str] = []
            start = scope.folder or ""
            missing = bool(start) and not os.path.isdir(os.path.join(root.path, *start.split("/")))
            for listing in (() if missing else walk(root.path, start, root.holds, visited, layout, cancel.is_set)):
                if not listing.ok:
                    failed.append(listing.folder)
                    continue
                walked.add(listing.folder)
                cached = {row["file_path"]: row for row in connection.execute(
                    "SELECT file_path, size, mtime_ns, sc_size, sc_mtime_ns, preview_path, preview_mtime_ns FROM models WHERE library = ? AND root = ? AND folder = ?",
                    (library, root.path, listing.folder))}
                current = set()
                for info in listing.files:
                    current.add(info.path)
                    seen_files += 1
                    row = cached.get(info.path)
                    unchanged = (row is not None and not full and row["size"] == info.size and row["mtime_ns"] == info.mtime_ns
                                 and row["sc_size"] == info.sidecar_size and row["sc_mtime_ns"] == info.sidecar_mtime_ns
                                 and row["preview_path"] == (info.preview or "") and row["preview_mtime_ns"] == info.preview_mtime_ns)
                    if not unchanged:
                        hashed = connection.execute("SELECT sha256 FROM hashes WHERE path = ? AND size = ? AND mtime_ns = ?", (info.path, info.size, info.mtime_ns)).fetchone()
                        built = item_row(info, library, root.path, root.sub_type, read_sidecar(info.sidecar), hashed["sha256"] if hashed else "")
                        if built is None:
                            # A file the library cannot read as an item: no row, and a cached one goes.
                            current.discard(info.path)
                        else:
                            save_model(connection, built)
                            result.updated += row is not None
                            result.added += row is None
                            pending += 1
                    if seen_files % CHECK_EVERY == 0:
                        progress(seen_files)
                        if cancel.is_set():
                            break
                gone = [path for path in cached if path not in current]
                if gone and not cancel.is_set():
                    connection.executemany("DELETE FROM models WHERE library = ? AND file_path = ?", [(library, path) for path in gone])
                    result.removed += len(gone)
                    pending += len(gone)
                progress(seen_files)
                if pending >= BATCH_ROWS or time.monotonic() - started >= BATCH_SECONDS:
                    connection.commit()
                    pending, started = 0, time.monotonic()
                if cancel.is_set():
                    break
            if not cancel.is_set():
                result.removed += _drop_missing_folders(connection, library, root.path, start, walked, failed)
        result.cancelled = cancel.is_set()
        connection.commit()
        if result.added or result.removed or result.updated:
            # Statistics let SQLite choose the right index for the counting and ordering queries.
            connection.execute("ANALYZE")
            connection.commit()
        return result
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def _drop_missing_folders(connection, library: str, root: str, start: str, walked: set[str], failed: list[str]) -> int:
    """Delete the rows of folders below `start` that the walk did not reach, except below a folder it could not list."""
    query = "SELECT DISTINCT folder FROM models WHERE library = ? AND root = ?"
    params: list = [library, root]
    if start:
        query += " AND (folder = ? OR (folder >= ? AND folder < ?))"
        params += [start, start + "/", start + "0"]
    removed = 0
    for row in connection.execute(query, params).fetchall():
        folder = row["folder"]
        if folder in walked or any(folder == bad or folder.startswith(bad + "/") for bad in failed):
            continue
        removed += connection.execute("DELETE FROM models WHERE library = ? AND root = ? AND folder = ?", (library, root, folder)).rowcount
    return removed
