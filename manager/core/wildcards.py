"""The wildcards library: activation (C1-C4), entries (C5), the active set (C6), import (C7) and the active
table of the Wildcards node. No ComfyUI imports."""
from __future__ import annotations

import asyncio
import hashlib
import os
import re
import sqlite3
from pathlib import Path

from . import packstore
from .fileops import FileOps
from .fsops import exists_fold, listing, move_file, validate_name
from .library import enabled_libraries
from .listing import Query, build_item
from .packstore import PATH_COLUMN, activation_key
from .service import LibraryService
from .sidecar import DetailError, atomic_write
from .wildcardpack import FORMATS, MAX_PACK, MAX_SOURCE, PACK_EXTENSIONS, effective_key, normal_key, parse_pack

LIBRARY = "wildcards"
UNSUPPORTED = "Supported formats are ZIP, TXT, YAML and JSON"
MAX_NAMESPACE = 200
MAX_ALIASES = 1000
MAX_BULK = 1000
ITEM = ("SELECT m.*, u.count AS usage_count, u.last_used AS last_used, u.last_sent AS last_sent, 0 AS flagged "
        "FROM models m LEFT JOIN usage u ON u.library = m.library AND u.sha256 = m.sha256 AND m.sha256 != ''")


def invalid(message: str) -> DetailError:
    return DetailError("invalid_parameter", message, 400)


def unknown() -> DetailError:
    return DetailError("not_found", "This pack is not in the wildcard library.", 404)


class KeyConflict(DetailError):
    def __init__(self, conflicts: list[dict]):
        super().__init__("key_conflict", f"{len(conflicts)} key{'s' if len(conflicts) != 1 else ''} would clash; choose a key prefix or aliases.", 409)
        self.extra = {"conflicts": conflicts}


def resource(connection: sqlite3.Connection, row: sqlite3.Row) -> dict:
    return packstore.decorate(connection, [build_item(row, set(), None)])[0]


def find(connection: sqlite3.Connection, scope: str, path) -> sqlite3.Row | None:
    wanted = activation_key(path.strip().replace("\\", "/").rstrip("/"))
    return connection.execute(f"{ITEM} WHERE m.library = ? AND m.{PATH_COLUMN} = ?", (scope, wanted)).fetchone()


def activate_sync(connection: sqlite3.Connection, row: sqlite3.Row, namespace: str, aliases: dict) -> None:
    """C1 steps 2-3 for one pack; raises KeyConflict and changes nothing on a clash."""
    keys = [found[0] for found in connection.execute("SELECT source_key FROM wc_keys WHERE model_id = ? ORDER BY source_key", (row["id"],))]
    known = set(keys)
    kept = {normal_key(name): alias.strip() for name, alias in aliases.items() if normal_key(name) in known and alias.strip()}
    sources: dict[str, list[str]] = {}
    for key in keys:
        sources.setdefault(effective_key(key, namespace, kept.get(key, "")), []).append(key)
    others = packstore.owners(connection, LIBRARY, list(sources), row["id"])
    conflicts = []
    for key in sorted(sources):
        owners = others.get(key, []) + ([{"resource_id": row["file_path"], "source": source} for source in sources[key]] if len(sources[key]) > 1 else [])
        if owners:
            conflicts.append({"key": key, "owners": sorted(owners, key=lambda owner: (owner["resource_id"].casefold(), owner["resource_id"], owner["source"]))})
    if conflicts:
        raise KeyConflict(conflicts)
    packstore.store_activation(connection, row["id"], row["file_path"], True, namespace, kept)


def deactivate_sync(connection: sqlite3.Connection, row: sqlite3.Row) -> None:
    _, namespace, aliases = packstore.activation(connection, row["file_path"])
    packstore.store_activation(connection, row["id"], row["file_path"], False, namespace, aliases)


class WildcardService:
    def __init__(self, library: LibraryService, fileops: FileOps, temp_path):
        self.library = library
        self.fileops = fileops
        self.temp_path = temp_path

    async def scope(self) -> str:
        """The library to query; a disabled library answers like an empty one."""
        return LIBRARY if LIBRARY in enabled_libraries(await self.library.settings.get()) else "-"

    # ------------------------------------------------------------------ C1-C4

    async def activate(self, body: dict) -> dict:
        path, namespace, aliases = body.get("file_path"), body.get("namespace", ""), body.get("aliases", {})
        if not isinstance(path, str) or not path.strip():
            raise invalid("file_path must be text.")
        if not isinstance(namespace, str) or len(namespace.strip()) > MAX_NAMESPACE:
            raise invalid("namespace must be text of at most 200 characters.")
        if not isinstance(aliases, dict) or len(aliases) > MAX_ALIASES or not all(isinstance(value, str) for value in aliases.values()):
            raise invalid("aliases must map at most 1,000 keys to text.")
        scope = await self.scope()

        def work(connection):
            row = find(connection, scope, path)
            if row is None:
                raise unknown()
            activate_sync(connection, row, namespace.strip(), aliases)
            connection.commit()
            return resource(connection, row)
        return {"resource": await self.library.read(work)}

    async def deactivate(self, body: dict) -> dict:
        path = body.get("file_path")
        if not isinstance(path, str) or not path.strip():
            raise invalid("file_path must be text.")
        scope = await self.scope()

        def work(connection):
            row = find(connection, scope, path)
            if row is None:
                raise unknown()
            deactivate_sync(connection, row)
            connection.commit()
            return resource(connection, row)
        return {"resource": await self.library.read(work)}

    async def bulk(self, body: dict, active: bool) -> dict:
        paths = body.get("file_paths")
        if not isinstance(paths, list) or not 1 <= len(paths) <= MAX_BULK or not all(isinstance(path, str) for path in paths):
            raise invalid("file_paths must be a list of 1 to 1,000 paths.")
        scope = await self.scope()

        def work(connection):
            results = []
            for path in paths:
                row = find(connection, scope, path)
                if row is None:
                    results.append({"file_path": path, "success": False, "error": "This pack is not in the wildcard library."})
                    continue
                try:
                    if active:
                        _, namespace, aliases = packstore.activation(connection, row["file_path"])
                        activate_sync(connection, row, namespace, aliases)
                    else:
                        deactivate_sync(connection, row)
                except KeyConflict as clash:
                    results.append({"file_path": path, "success": False, "error": str(clash), **clash.extra})
                    continue
                connection.commit()
                results.append({"file_path": path, "success": True, "active": active})
            return results
        results = await self.library.read(work)
        done = sum(1 for result in results if result["success"])
        return {"total": len(results), "success_count": done, "failure_count": len(results) - done, "results": results}

    # ------------------------------------------------------------------ C5, C6

    async def entries(self, query) -> dict:
        q = Query(query)
        path, key = q.text("file_path"), q.text("key")
        if path is None or key is None:
            raise invalid("file_path and key are required.")
        offset = q.integer("offset", 0, 0)
        limit = min(max(q.integer("limit", 200), 1), 500)
        scope = await self.scope()

        def work(connection):
            row = find(connection, scope, path)
            entry = row and connection.execute("SELECT source_key, source_path, value_count, effective_key FROM wc_keys WHERE model_id = ? AND source_key = ?", (row["id"], normal_key(key))).fetchone()
            if not entry:
                raise DetailError("not_found", "This pack has no such key.", 404)
            values = [found[0] for found in connection.execute("SELECT value FROM wc_values WHERE model_id = ? AND source_key = ? AND position >= ? ORDER BY position LIMIT ?",
                                                               (row["id"], entry["source_key"], offset, limit))]
            return {"key": entry["effective_key"], "source_key": entry["source_key"], "source_path": entry["source_path"], "values": values, "total": entry["value_count"], "offset": offset}
        return await self.library.read(work)

    async def active(self) -> dict:
        scope = await self.scope()

        def work(connection):
            rows = connection.execute(f"{ITEM} JOIN wc_activation a ON a.path_key = m.{PATH_COLUMN} WHERE m.library = ? AND a.active = 1", (scope,)).fetchall()
            rows.sort(key=lambda row: (row["file_path"].casefold(), row["file_path"]))
            return {"resources": [resource(connection, row) for row in rows], "manual": {"entries": []},
                    "runtime_conflicts": packstore.runtime_conflicts(packstore.active_keys(connection, scope))}
        return await self.library.read(work)

    def active_table_sync(self) -> packstore.ActiveTable:
        """Effective key -> values of the active packs, for the Wildcards node; blocking, called from ComfyUI's executor."""
        connection = self.library.database.connect()
        try:
            rows = packstore.active_keys(connection, LIBRARY if LIBRARY in enabled_libraries(self.library.settings.current()) else "-")
        finally:
            connection.close()
        return packstore.ActiveTable(rows, self.values_sync)

    def values_sync(self, model_id: int, source: str) -> list[str]:
        connection = self.library.database.connect()
        try:
            return packstore.values_of(connection, model_id, source)
        finally:
            connection.close()

    def revision_sync(self) -> int:
        connection = self.library.database.connect()
        try:
            return packstore.revision(connection)
        finally:
            connection.close()

    # ------------------------------------------------------------------ editing

    async def text_path(self, path, scope: str) -> str:
        """The stored path of a text pack (TXT, YAML, JSON) of the library; a ZIP is not editable."""
        if not isinstance(path, str) or not path.strip():
            raise invalid("file_path must be text.")
        row = await self.library.read(lambda connection: find(connection, scope, path))
        if row is None:
            raise unknown()
        if not row["file_path"].lower().endswith(tuple(FORMATS)):
            raise DetailError("unsupported_format", "Only TXT, YAML and JSON packs can be edited.", 400)
        return row["file_path"]

    async def read_text(self, query) -> dict:
        path = Query(query).text("file_path")
        target = await self.text_path(path, await self.scope())
        try:
            data = await asyncio.to_thread(Path(target).read_bytes)
            content = data.decode("utf-8-sig")
        except (OSError, UnicodeDecodeError) as error:
            raise DetailError("io_error", f"The pack could not be read as UTF-8 text: {error}", 500) from None
        return {"content": content, "sha256": hashlib.sha256(data).hexdigest()}

    async def write_text(self, body: dict) -> dict:
        content, base = body.get("content"), body.get("base_sha256")
        if not isinstance(content, str) or len(content.encode()) > MAX_SOURCE:
            raise invalid("content must be text of at most 16 MiB.")
        if not isinstance(base, str):
            raise invalid("base_sha256 must be the sha256 returned when the pack was read.")
        scope = await self.scope()
        target = await self.text_path(body.get("file_path"), scope)
        settings = await self.library.settings.get()
        roots = self.library.roots(settings)[LIBRARY]

        def save() -> None:
            current = Path(target).read_bytes()
            if hashlib.sha256(current).hexdigest() != base:
                raise DetailError("conflict", "The pack changed on disk since it was opened; reload it first.", 409)
            try:
                atomic_write(target, content.encode())
            except OSError as error:
                raise DetailError("io_error", f"The pack could not be saved: {error}", 500) from None
            self.fileops.reread_sync(LIBRARY, roots, self.library.layout(settings), [], [target])
            connection = self.library.database.connect()
            try:
                packstore.bump(connection)
                connection.commit()
            finally:
                connection.close()
        async with self.fileops.lane(LIBRARY):
            await asyncio.to_thread(save)
        return {"resource": await self.library.read(lambda connection: resource(connection, find(connection, LIBRARY, target)))}

    async def create_text(self, body: dict) -> dict:
        """A new text pack in the wildcard folder, inactive; a name without a TXT, YAML or JSON extension becomes a TXT file."""
        name, content = body.get("name"), body.get("content", "\n")  # the library lists no zero-byte file
        if not isinstance(content, str) or len(content.encode()) > MAX_SOURCE:
            raise invalid("content must be text of at most 16 MiB.")
        name = validate_name(name)
        if not name.lower().endswith(tuple(FORMATS)):
            name += ".txt"
        root = await self.import_root()
        settings = await self.library.settings.get()
        roots = self.library.roots(settings)[LIBRARY]
        target = f"{root}/{name}"

        def create() -> None:
            if exists_fold(root, name):
                raise DetailError("exists", f"{name} already exists in the wildcard folder.", 409)
            try:
                atomic_write(target, content.encode())
            except OSError as error:
                raise DetailError("io_error", f"{name} could not be created: {error}", 500) from None
            connection = self.library.database.connect()
            try:
                connection.execute("DELETE FROM wc_activation WHERE path_key = ?", (activation_key(target),))
                connection.commit()
            finally:
                connection.close()
            self.fileops.reread_sync(LIBRARY, roots, self.library.layout(settings), [], [target])
        async with self.fileops.lane(LIBRARY):
            await asyncio.to_thread(create)
        return {"resource": await self.library.read(lambda connection: resource(connection, find(connection, LIBRARY, target)))}

    # ------------------------------------------------------------------ C7

    async def import_root(self) -> str:
        """The wildcard folder an import writes to; 400 when none is configured or it does not exist."""
        roots = self.library.roots(await self.library.settings.get())[LIBRARY]
        if not roots or not await asyncio.to_thread(os.path.isdir, roots[0].path):
            raise DetailError("path_not_configured", "No wildcard folder is configured.", 400)
        return roots[0].path

    @staticmethod
    def import_name(filename) -> str:
        """The last segment of a client file name, checked by the name rule and the pack extensions."""
        if not isinstance(filename, str) or not filename:
            raise invalid("Every file part needs a file name.")
        name = validate_name(re.split(r"[\\/]", filename)[-1])
        if not name.lower().endswith(PACK_EXTENSIONS) or name.lower().endswith(".metadata.json"):
            raise DetailError("unsupported_format", UNSUPPORTED, 400)
        return name

    async def import_files(self, root: str, files: list[tuple[str, str]]) -> dict:
        """Check every received pack, then move them all into the root under free names and list them at once, inactive."""
        def check():
            for name, temp in files:
                with open(temp, "rb") as file:
                    data = file.read(MAX_PACK + 1)
                if not data:
                    raise DetailError("invalid_pack", f"{name} is empty.", 400)
                if not parse_pack(name, data).sources:
                    raise DetailError("invalid_pack", f"{name} holds no readable wildcard key.", 400)
        await asyncio.to_thread(check)
        settings = await self.library.settings.get()
        roots = self.library.roots(settings)[LIBRARY]

        def place() -> list[str]:
            targets = []
            for name, temp in files:
                stem, extension = os.path.splitext(name)
                names = listing(root)
                chosen = next(candidate for candidate in (name, *(f"{stem} ({number}){extension}" for number in range(2, 10_000))) if not exists_fold(root, candidate, names))
                try:
                    move_file(temp, f"{root}/{chosen}")
                except OSError as error:
                    raise DetailError("io_error", f"{name} could not be stored: {error}", 500) from None
                targets.append(f"{root}/{chosen}")
            connection = self.library.database.connect()
            try:
                connection.executemany("DELETE FROM wc_activation WHERE path_key = ?", [(activation_key(path),) for path in targets])
                connection.commit()
            finally:
                connection.close()
            self.fileops.reread_sync(LIBRARY, roots, self.library.layout(settings), [], targets)
            return targets
        async with self.fileops.lane(LIBRARY):
            targets = await asyncio.to_thread(place)

        def answer(connection):
            return [resource(connection, row) for row in (find(connection, LIBRARY, path) for path in targets) if row is not None]
        return {"resources": await self.library.read(answer)}
