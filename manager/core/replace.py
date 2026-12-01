"""Replace after a download: the checks of `replace_file_path`, the targets a queue row carries, and the replace step that runs when the download is in the library.

No aiohttp or ComfyUI imports. An old file is removed only after the new one is in the library; every doubt keeps it.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os

from . import fsops
from .fsops import fold, owned_paths, validate_path
from .library import enabled_libraries, path_key
from .sidecar import DetailError

log = logging.getLogger(__name__)

MAX_TARGETS = 8
UNDO_WINDOW = 600
TEXTS = {
    "replace_too_many": "At most 8 files can be replaced by one download.",
    "replace_requires_version": "Replacing needs both model_id and model_version_id.",
    "replace_path_invalid": "This is not a model file path: {name}.",
    "replace_path_outside_roots": "This file is not inside a model folder: {name}.",
    "replace_not_in_library": "This file is not a model of the library: {name}.",
    "replace_model_mismatch": "Only another version of the same model can be replaced: {name}.",
    "replace_same_version": "This is the version being downloaded: {name}.",
    "replace_target_queued": "A newer download of this file's version is already queued: {name}.",
    "replace_target_pending": "Another queued download already replaces this file: {name}.",
}


def refusal(code: str, name: str = "") -> DetailError:
    return DetailError(code, TEXTS[code].format(name=name), 400)


def normal(value) -> str:
    return value.replace("\\", "/") if isinstance(value, str) else str(value)


class Replacer:
    def __init__(self, downloads):
        self.dl = downloads
        self.lock = asyncio.Lock()

    # ------------------------------------------------------------------ B1

    async def targets_of(self, values: list, model_id, version_id, queue: list) -> list[dict]:
        """The targets of a queue row, or the first failing check as a 400. Every check is local."""
        settings = await self.dl.settings()
        roots_by_library = self.dl.library.roots(settings)
        all_roots = [root.path for group in roots_by_library.values() for root in group]
        clean: list[tuple[str, str]] = []
        for value in values:
            try:
                clean.append((value, validate_path(value, [], strict=True)[0]))
            except DetailError as problem:
                text = normal(value)
                if problem.code == "outside_roots":
                    clean.append((value, text.rstrip("/")))
                else:
                    clean.append((value, text))
        distinct: dict[str, str] = {}
        for value, path in clean:
            distinct.setdefault(fold(path), value)
        if len(distinct) > MAX_TARGETS:
            raise refusal("replace_too_many")
        if model_id is None or version_id is None:
            raise refusal("replace_requires_version")
        targets = []
        queued_versions = {row["version_id"] for row in queue}
        held = {path_key(item["path"]) for row in queue for item in self.parse(row["replace_targets"])}
        for value in distinct.values():
            name = os.path.basename(normal(value))
            try:
                validate_path(value, [], strict=True)
            except DetailError as problem:
                if problem.code != "outside_roots":
                    raise refusal("replace_path_invalid", name) from None
            if not fsops.is_model(name, True):
                raise refusal("replace_path_invalid", name)
            try:
                path, _ = validate_path(value, all_roots, strict=True)
            except DetailError:
                raise refusal("replace_path_outside_roots", name) from None
            row = await self.dl.library.read(lambda connection, p=path: self.find_row(connection, p))
            if row is None or not await asyncio.to_thread(lambda p=row["file_path"]: os.path.isfile(p) and not os.path.islink(p)):
                raise refusal("replace_not_in_library", name)
            if row["civ_model_id"] != model_id:
                raise refusal("replace_model_mismatch", name)
            if row["civ_id"] is None or row["civ_id"] == version_id:
                raise refusal("replace_same_version", name)
            if row["civ_id"] in queued_versions:
                raise refusal("replace_target_queued", name)
            if path_key(row["file_path"]) in held:
                raise refusal("replace_target_pending", name)
            civitai = json.loads(row["item"]).get("civitai") or {}
            targets.append({"path": row["file_path"], "file_name": os.path.basename(row["file_path"]), "model_type": row["library"], "version_id": row["civ_id"], "version_name": civitai.get("name") or "",
                            "size": row["size"], "status": None, "note": None, "batch_id": None, "undo_until": None})
        return targets

    @staticmethod
    def find_row(connection, path: str):
        column = "path_lower" if fsops.WINDOWS else "file_path"
        return connection.execute(f"SELECT * FROM models WHERE {column} = ?", (path.casefold() if fsops.WINDOWS else path,)).fetchone()

    @staticmethod
    def parse(text) -> list[dict]:
        try:
            value = json.loads(text) if text else []
        except ValueError:
            return []
        return value if isinstance(value, list) else []

    # ------------------------------------------------------------------ the step at completion

    async def complete(self, download_id: str) -> None:
        """Run the replace of a history row that ended completed. It runs at most once: the claim is one conditional update."""
        store = self.dl.store
        if not await asyncio.to_thread(store.claim_replace, download_id):
            return
        row = await asyncio.to_thread(store.history_get, download_id, None)
        targets = self.parse(row["replace_targets"])
        try:
            await self.apply(row, targets)
            status = "done"
        except Exception:
            log.exception("The replace after a download failed unexpectedly.")
            for target in targets:
                if target["status"] is None:
                    target["status"], target["note"] = "kept", "interrupted"
            status = "interrupted"
        await asyncio.to_thread(store.update_history, download_id, replace_targets=json.dumps(targets), replace_status=status)

    async def apply(self, row, targets: list[dict]) -> None:
        settings = await self.dl.fileops.settings()
        retention = settings["trash_retention_days"]
        verified = await self.new_file_ok(row)
        for target in targets:
            if not verified:
                target["status"], target["note"] = "kept", "new_file_not_verified"
            else:
                await self.one(settings, retention, row, target)
            log.info("Replace of a download: %s", target["status"])
        if any(target["status"] == "replaced" for target in targets) and self.dl.updates:
            self.dl.updates.generation += 1

    async def new_file_ok(self, row) -> bool:
        path = row["file_path"]
        if not path:
            return False
        found = await self.dl.library.read(lambda connection: self.find_row(connection, normal(path)))
        if found is None or found["civ_model_id"] != row["model_id"] or found["civ_id"] != row["version_id"]:
            return False
        try:
            return await asyncio.to_thread(lambda: os.path.isfile(found["file_path"]) and os.path.getsize(found["file_path"]) > 0)
        except OSError:
            return False

    def keep(self, target: dict, note: str) -> None:
        target["status"], target["note"] = "kept", note

    async def one(self, settings: dict, retention: int, row, target: dict) -> None:
        fileops = self.dl.fileops
        all_roots = fileops.all_root_paths(settings)
        try:
            path, _ = validate_path(target["path"], all_roots, strict=True)
        except DetailError:
            return self.keep(target, "unsafe_path")
        found = await self.dl.library.read(lambda connection: self.find_row(connection, path))
        exists = await asyncio.to_thread(os.path.lexists, path)
        if not exists:
            target["status"], target["note"] = "already_gone", None
            if found is not None:
                await asyncio.to_thread(fileops.reread_sync, found["library"], fileops.roots_of(settings, found["library"]), self.dl.library.layout(settings), [found["file_path"]], [])
            return
        if found is None:
            return self.keep(target, "not_in_library")
        if await asyncio.to_thread(lambda: os.path.islink(path) or not os.path.isfile(path)):
            return self.keep(target, "not_a_regular_file")
        if fold(normal(row["file_path"])) == fold(path):
            return self.keep(target, "same_version")
        if found["civ_model_id"] != row["model_id"]:
            return self.keep(target, "model_mismatch")
        if found["civ_id"] != target["version_id"]:
            return self.keep(target, "version_changed")
        library = found["library"]
        try:
            async with fileops.lane(library):
                outcome = await asyncio.to_thread(self.stage, settings, retention, library, found)
        except DetailError as problem:
            return self.keep(target, "scanner_unavailable" if problem.code == "busy" else "staging_failed")
        if outcome is None:
            return self.keep(target, "staging_failed")
        batch_id, expires = outcome
        target["status"], target["note"], target["batch_id"], target["undo_until"] = "replaced", None, batch_id, expires
        await fileops.log(settings, "delete", library, [fileops.log_item(target["path"], None, "ok")], {"batch_id": batch_id})
        loop = asyncio.get_running_loop()
        if retention <= 0:
            loop.call_later(UNDO_WINDOW + 1, lambda: asyncio.ensure_future(fileops.purge_expired()))

    def stage(self, settings: dict, retention: int, library: str, found) -> tuple[str, float] | None:
        """Stage one old model exactly as a delete does: one batch, a window of 600 s when nothing is kept."""
        fileops = self.dl.fileops
        roots = fileops.roots_of(settings, library)
        actual = found["file_path"]
        layout = self.dl.library.layout(settings)
        model = {"path": actual, "name": fileops.display_name(found), "file_name": found["stem"], "base_model": found["base_model"], "folder": found["folder"], "owned": owned_paths(actual, layout)}
        batch_id, outcomes = fileops.batches.stage(library, retention, [model], [root.path for root in roots], window=UNDO_WINDOW)
        if not outcomes or not outcomes[0]["ok"]:
            return None
        fileops.reread_sync(library, roots, layout, [actual], [])
        return batch_id, fileops.batches.index[batch_id]["expires_at"]
