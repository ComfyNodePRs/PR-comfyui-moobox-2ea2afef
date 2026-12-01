"""The metadata archive: where the file lives, the usable check, the read-only provider, the download glue and removal. No aiohttp or ComfyUI imports."""
from __future__ import annotations

import asyncio
import errno
import json
import logging
import os
import re
import sqlite3
import threading
import time
import zipfile
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from .settings import SettingsStore
from .sidecar import DetailError

if TYPE_CHECKING:
    from .download import DownloadService

log = logging.getLogger(__name__)

# Lookups ask the archive only once archive_rows.json was checked against one real archive file and marked verified.
VERIFIED = False
NAME = "civitai.sqlite"
HEADER = b"SQLite format 3\x00"
ZIP_SIGNATURE = b"PK\x03\x04"
DATABASE_SUFFIXES = (".sqlite", ".sqlite3", ".db")
REQUIRED = {
    "models": ("id", "name", "type", "username", "data"),
    "model_versions": ("id", "model_id", "name", "base_model", "position", "published_at", "data"),
    "model_files": ("model_id", "version_id", "sha256", "type", "data"),
}
VERSION_COLUMNS = "id, model_id, name, base_model, position, published_at, data"
# The keys of a version record's `model` that a model record also has.
MODEL_IN_VERSION = ("nsfw", "poi", "mode")
QUERY_SECONDS = 5
MARGIN = 1 << 30
UNPACK_LIMIT = 64 << 30
BLOCK = 1 << 20
ID_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
SHA_PATTERN = re.compile(r"^[0-9a-fA-F]{64}$")
NOT_SQLITE = "The file is not an SQLite database."

Record = tuple[dict, dict | None]


def parsed(text) -> dict:
    """A `data` column as an object; anything that is not a JSON object is an empty one."""
    if not isinstance(text, str):
        return {}
    try:
        value = json.loads(text)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def open_readonly(path: str) -> sqlite3.Connection:
    """The read-only connection; nothing is ever written through it."""
    connection = sqlite3.connect(f"{Path(path).as_uri()}?mode=ro", uri=True, check_same_thread=False)
    connection.execute("PRAGMA query_only = ON")
    return connection


def inspect(path: str) -> tuple[str | None, bool]:
    """(problem, has a hash index) by the usable check; the problem is None for a usable archive. Blocking."""
    try:
        with open(path, "rb") as file:
            if file.read(len(HEADER)) != HEADER:
                return NOT_SQLITE, False
    except OSError:
        return "The archive file cannot be read.", False
    try:
        connection = open_readonly(path)
    except sqlite3.Error:
        return NOT_SQLITE, False
    try:
        for table, columns in REQUIRED.items():
            present = {row[0] for row in connection.execute("SELECT name FROM pragma_table_info(?)", (table,))}
            if not present:
                return f"The archive has no table {table}.", False
            missing = next((column for column in columns if column not in present), None)
            if missing:
                return f"The archive table {table} has no column {missing}.", False
        indexes = [row[0] for row in connection.execute("SELECT name FROM pragma_index_list('model_files')")]
        return None, any(connection.execute("SELECT 1 FROM pragma_index_info(?) WHERE seqno = 0 AND name = 'sha256'", (index,)).fetchone() for index in indexes)
    except sqlite3.Error:
        return NOT_SQLITE, False
    finally:
        connection.close()


def build(connection: sqlite3.Connection, row) -> Record | None:
    """The version record and the model record of one model_versions row, or None when it holds nothing usable."""
    version_id, model_id, name, base_model, _, published_at, data = row
    if not all(isinstance(value, int) and not isinstance(value, bool) for value in (version_id, model_id)):
        return None
    version = parsed(data)
    version.update(id=version_id, modelId=model_id)
    for key, value in (("name", name), ("baseModel", base_model), ("publishedAt", published_at)):
        if isinstance(value, str):
            version[key] = value
    if not any(value not in (None, "", [], {}) for key, value in version.items() if key not in ("id", "modelId")):
        return None
    if not version.get("files"):
        files = []
        for sha, kind, text in connection.execute("SELECT sha256, type, data FROM model_files WHERE version_id = ?", (version_id,)):
            entry = parsed(text)
            if isinstance(kind, str):
                entry.setdefault("type", kind)
            if isinstance(sha, str) and SHA_PATTERN.match(sha):
                entry["hashes"] = {**(entry["hashes"] if isinstance(entry.get("hashes"), dict) else {}), "SHA256": sha.upper()}
            files.append(entry)
        version["files"] = files
    found = connection.execute("SELECT name, type, username, data FROM models WHERE id = ?", (model_id,)).fetchone()
    if found is None:
        return version, None
    model_name, kind, username, data = found
    model = parsed(data)
    model["id"] = model_id
    summary = {key: model[key] for key in MODEL_IN_VERSION if key in model}
    for key, value in (("name", model_name), ("type", kind)):
        if isinstance(value, str):
            model[key] = summary[key] = value
    if isinstance(username, str) and username:
        model["creator"] = {**(model["creator"] if isinstance(model.get("creator"), dict) else {}), "username": username}
    version["model"] = summary
    return version, model


class MetadataArchive:
    """The archive file in `<user dir>/moobox/archive/`: its status, the lookups of the provider `archive_db`, R2 and R3."""

    def __init__(self, home: str, settings: SettingsStore):
        self.folder = os.path.join(home, "archive")
        self.path = os.path.join(self.folder, NAME)
        self.part = f"{self.path}.part"
        self.unpack = f"{self.path}.unpack"
        self.settings = settings
        self.checked: tuple[tuple[int, int], str | None, bool] | None = None
        self.connection: sqlite3.Connection | None = None
        self.lock = threading.Lock()
        self.task: asyncio.Task | None = None

    # ------------------------------------------------------------------ the file

    def state(self) -> tuple[int, str | None, bool] | None:
        """(size, problem, has a hash index) of the archive file, None without one. The check runs again only when the size or the time changed. Blocking."""
        try:
            stat = os.stat(self.path)
        except FileNotFoundError:
            return None
        key = (stat.st_size, stat.st_mtime_ns)
        if self.checked is None or self.checked[0] != key:
            self.close()
            self.checked = (key, *inspect(self.path))
        return stat.st_size, self.checked[1], self.checked[2]

    def close(self) -> None:
        """Close the read handle; the next lookup opens it again. Blocking."""
        with self.lock:
            if self.connection is not None:
                self.connection.close()
                self.connection = None

    async def shutdown(self) -> None:
        if self.task is not None:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        await asyncio.to_thread(self.close)

    def running(self) -> bool:
        return self.task is not None and not self.task.done()

    async def status(self) -> dict:
        """R1: reads the file and the settings, writes nothing."""
        settings = await self.settings.get()
        state = await asyncio.to_thread(self.state)
        available = state is not None and state[1] is None
        return {"isAvailable": available, "isEnabled": settings["enable_metadata_archive_db"] and available, "databaseSize": state[0] if state else 0,
                "databasePath": self.path.replace("\\", "/"), "downloadConfigured": bool(settings["metadata_archive_url"]), "problem": state[1] if state else None}

    async def usable(self, settings: dict) -> bool:
        """Whether lookups ask the archive: the gate is open, the setting is on and the file passes the check."""
        if not VERIFIED or not settings["enable_metadata_archive_db"]:
            return False
        state = await asyncio.to_thread(self.state)
        return state is not None and state[1] is None

    # ------------------------------------------------------------------ lookups

    def query(self, work: Callable[[sqlite3.Connection], Record | None]) -> Record | None:
        """`work` on the read-only connection, stopped after QUERY_SECONDS; a stop or a read error counts as "not found". Blocking."""
        with self.lock:
            try:
                if self.connection is None:
                    self.connection = open_readonly(self.path)
                deadline = time.monotonic() + QUERY_SECONDS
                self.connection.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
                return work(self.connection)
            except sqlite3.Error as error:
                log.warning("A metadata archive lookup failed: %s", error)
                if self.connection is not None:
                    self.connection.close()
                    self.connection = None
                return None

    def by_hash(self, sha: str) -> Record | None:
        """The version of a file by its SHA-256: the lower- and the upper-case form through the index, never a function on the column."""
        state = self.state()
        if not SHA_PATTERN.match(sha) or state is None or state[1] is not None or not state[2]:
            return None

        def work(connection):
            found = connection.execute("SELECT version_id FROM model_files WHERE sha256 IN (?, ?) LIMIT 1", (sha.lower(), sha.upper())).fetchone()
            row = connection.execute(f"SELECT {VERSION_COLUMNS} FROM model_versions WHERE id = ?", (found[0],)).fetchone() if found else None
            return build(connection, row) if row else None
        return self.query(work)

    def by_version(self, version_id: int) -> Record | None:
        def work(connection):
            row = connection.execute(f"SELECT {VERSION_COLUMNS} FROM model_versions WHERE id = ?", (version_id,)).fetchone()
            return build(connection, row) if row else None
        return self.query(work)

    def by_model(self, model_id: int) -> Record | None:
        """The model's version with the lowest `position`."""
        def work(connection):
            row = connection.execute(f"SELECT {VERSION_COLUMNS} FROM model_versions WHERE model_id = ? ORDER BY position IS NULL, position LIMIT 1", (model_id,)).fetchone()
            return build(connection, row) if row else None
        return self.query(work)

    # ------------------------------------------------------------------ downloads from the configured address

    async def download(self, downloads: DownloadService, download_id) -> dict:
        """Fetch the file from the configured address and swap it in; a client that goes away does not stop it."""
        if not isinstance(download_id, str) or not ID_PATTERN.match(download_id):
            raise DetailError("invalid_parameter", "download_id must be 1 to 80 letters, digits, dots, underscores or hyphens.", 400)
        url = (await self.settings.get())["metadata_archive_url"]
        if not url:
            folder = self.folder.replace("\\", "/")
            raise DetailError("no_archive_url", f"Set the archive address in Settings first, or copy the database file into {folder}.", 400)
        if self.running():
            raise DetailError("busy", "The metadata archive is being downloaded.", 409)
        self.task = asyncio.ensure_future(self.fetch(downloads, download_id, url))
        return await asyncio.shield(self.task)

    async def fetch(self, downloads: DownloadService, download_id: str, url: str) -> dict:
        live = downloads.track(download_id)
        status = "failed"
        try:
            try:
                await asyncio.to_thread(os.makedirs, self.folder, exist_ok=True)
            except OSError:
                raise DetailError("storage_error", f"MooBox LM cannot write to {self.folder}.", 500) from None
            await downloads.fetch_plain(download_id, live, url, self.part, MARGIN)
            live.stage = "verifying"
            await asyncio.to_thread(self.install, downloads.free_space)
            await self.settings.update({"enable_metadata_archive_db": True})
            status = "completed"
            return {"message": "Metadata archive downloaded and enabled"}
        finally:
            downloads.untrack(download_id, status)

    def install(self, free_space: Callable[[str], int]) -> None:
        """Steps 5 to 7: take the database from the .part (bare or as the one database of a zip), check it and rename it over the archive. Blocking."""
        try:
            with open(self.part, "rb") as file:
                head = file.read(len(HEADER))
            if head == HEADER:
                candidate = self.part
            elif head.startswith(ZIP_SIGNATURE):
                self.unzip(free_space)
                candidate = self.unpack
            else:
                raise DetailError("invalid_archive", "The downloaded file is neither an SQLite database nor a zip file.", 502)
            problem, _ = inspect(candidate)
            if problem:
                raise DetailError("invalid_archive", f"The downloaded file is no usable metadata archive: {problem}", 502)
            self.close()
            os.replace(candidate, self.path)
        except DetailError as error:
            self.discard(self.unpack, *((self.part,) if error.code in ("invalid_archive", "too_large") else ()))
            raise
        except OSError as error:
            self.discard(self.unpack)
            if error.errno == errno.ENOSPC:
                raise DetailError("disk_full", f"Not enough free disk space in {self.folder}.", 507) from None
            raise DetailError("storage_error", f"MooBox LM cannot write to {self.folder}: {error.strerror or error}", 500) from None
        self.discard(self.part, self.unpack)

    def unzip(self, free_space: Callable[[str], int]) -> None:
        """Unpack the one member named like a database to the fixed name `civitai.sqlite.unpack`; the member name is never used as a path."""
        try:
            with zipfile.ZipFile(self.part) as bundle:
                members = [info for info in bundle.infolist() if not info.is_dir() and info.filename.lower().endswith(DATABASE_SUFFIXES)]
                if len(members) != 1:
                    raise DetailError("invalid_archive", "The downloaded zip file must hold exactly one database file (.sqlite, .sqlite3 or .db).", 502)
                member = members[0]
                if member.file_size > UNPACK_LIMIT:
                    raise DetailError("too_large", "The archive database is larger than 64 GiB.", 413)
                if free_space(self.folder) < member.file_size + MARGIN:
                    raise DetailError("disk_full", f"Not enough free disk space in {self.folder} to unpack the archive.", 507)
                written = 0
                with bundle.open(member) as source, open(self.unpack, "wb") as target:
                    while block := source.read(BLOCK):
                        written += len(block)
                        if written > UNPACK_LIMIT:
                            raise DetailError("too_large", "The archive database is larger than 64 GiB.", 413)
                        target.write(block)
        except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError):
            raise DetailError("invalid_archive", "The downloaded zip file cannot be unpacked.", 502) from None

    @staticmethod
    def discard(*paths: str) -> None:
        for path in paths:
            try:
                os.remove(path)
            except FileNotFoundError:
                pass

    # ------------------------------------------------------------------ R3

    async def remove(self) -> dict:
        if self.running():
            raise DetailError("busy", "The metadata archive is being downloaded.", 409)
        await asyncio.to_thread(self.delete)
        await self.settings.update({"enable_metadata_archive_db": False})
        return {"message": "Metadata archive removed"}

    def delete(self) -> None:
        self.close()
        try:
            self.discard(self.path, self.part, f"{self.part}.etag", self.unpack)
        except OSError as error:
            raise DetailError("storage_error", f"The metadata archive could not be deleted: {error.strerror or error}", 500) from None
        self.checked = None
