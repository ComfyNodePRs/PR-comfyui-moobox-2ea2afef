"""Example images: the folder layout, listing, import, delete, rating, opening the folder and the clean-up. No aiohttp or ComfyUI imports."""
from __future__ import annotations

import asyncio
import copy
import os
import re
import secrets
import shutil
import sqlite3
from urllib.parse import quote

from PIL import Image

from . import previews
from .library import LIBRARIES, enabled_libraries, path_key
from .natural import natural_key
from .sidecar import DetailError, Layout, read_strict, sidecar_source

EXTENSIONS = {".jpeg": "image/jpeg", ".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif", ".avif": "image/avif", ".jxl": "image/jxl",
              ".mp4": "video/mp4", ".webm": "video/webm"}
VIDEOS = (".mp4", ".webm")
KIND_EXTENSION = {"jpeg": ".jpeg", "png": ".png", "webp": ".webp", "gif": ".gif", "mp4": ".mp4", "webm": ".webm", "avif": ".avif", "jxl": ".jxl"}
HASH = re.compile(r"^[0-9a-f]{64}$")
SHORT_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
LEVELS = (0, 1, 2, 4, 8, 16, 32)
STATIC = "/example_images_static"
DELETED = "_deleted"
IMAGE_LIMIT = 50_000_000
VIDEO_LIMIT = 200_000_000
MAX_FILES = 50
MAX_REQUEST = 1_000_000_000
NOT_CONFIGURED = "No example images path configured"
NO_FOLDER = "The example images folder does not exist."
JXL_BOX = bytes.fromhex("0000000C4A584C200D0A870A")
SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")
UNSAFE = re.compile(r"[^A-Za-z0-9\-._~]")


def invalid(message: str) -> DetailError:
    return DetailError("invalid_parameter", message, 400)


def not_found(message: str = "Model not found in the library.") -> DetailError:
    return DetailError("not_found", message, 404)


def valid_hash(value) -> str:
    text = value.strip().lower() if isinstance(value, str) else ""
    if not HASH.match(text):
        raise invalid("model_hash must be 64 hexadecimal characters.")
    return text


def sniff_kind(head: bytes) -> str | None:
    """The kind of a content from its first bytes: AVIF is told from MP4 first, JPEG XL is added."""
    if head[4:8] == b"ftyp" and head[8:12] in (b"avif", b"avis"):
        return "avif"
    if head[:2] == b"\xff\x0a" or head[:12] == JXL_BOX:
        return "jxl"
    return previews.sniff(head)


def limit_of(extension: str) -> int:
    return VIDEO_LIMIT if extension in VIDEOS else IMAGE_LIMIT


def file_entry(sha: str, name: str) -> dict:
    extension = os.path.splitext(name)[1].lower()
    return {"name": name, "path": f"{STATIC}/{sha}/{quote(name, safe='')}", "extension": extension, "is_video": extension in VIDEOS}


def is_example(name: str) -> bool:
    return not name.startswith(".") and os.path.splitext(name)[1].lower() in EXTENSIONS


def list_folder(root: str, sha: str) -> list[dict]:
    """The example files of one hash folder in natural order; nothing is created or read."""
    folder = os.path.join(root, sha)
    try:
        with os.scandir(folder) as entries:
            names = [entry.name for entry in entries if is_example(entry.name) and entry.is_file(follow_symlinks=False)]
    except OSError:
        return []
    return [file_entry(sha, name) for name in sorted(names, key=natural_key)]


def static_path(root: str, sha: str, name: str) -> str | None:
    """The file X13 serves, or None. The textual rules come first, then one look at the file system."""
    if not root or not HASH.match(sha.lower()) or not name or name.startswith(".") or re.search(r"[/\\:\x00-\x1f]", name) or not is_example(name):
        return None
    folder = os.path.join(root, sha.lower())
    path = os.path.join(folder, name)
    if os.path.islink(folder) or os.path.islink(path) or not os.path.isfile(path):
        return None
    return path


def entry_files(root: str, sha: str, prefix: str) -> list[str]:
    """Files of a hash folder named `<prefix>.<extension>` exactly."""
    folder = os.path.join(root, sha)
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    return [os.path.join(folder, name) for name in names if not name.startswith(".") and os.path.splitext(name)[0] == prefix and os.path.splitext(name)[1].lower() in EXTENSIONS]


def check_root(value: str, library_roots: list[str]) -> None:
    """The rule for saving example_images_path; raises ValueError with the reason."""
    if not os.path.isabs(value):
        raise ValueError("it is not an absolute path")
    if not os.path.exists(value):
        raise ValueError("it does not exist")
    if not os.path.isdir(value):
        raise ValueError("it is not a folder")
    with os.scandir(value) as entries:
        for entry in entries:
            if entry.name.startswith(".") or (entry.is_dir() and (entry.name == DELETED or HASH.match(entry.name.lower()))):
                continue
            raise ValueError(f"it holds other files: {entry.name}")
    key = path_key(os.path.abspath(value)).rstrip("/")
    for root in library_roots:
        other = path_key(os.path.abspath(root)).rstrip("/")
        if key == other or key.startswith(other + "/") or other.startswith(key + "/"):
            raise ValueError(f"it overlaps the library folder {root}")


def local_path(root: str, local_root: str, sha: str) -> str:
    if not local_root:
        return root.replace("\\", "/").rstrip("/") + "/" + sha
    separator = "\\" if "\\" in local_root else "/"
    return local_root.rstrip("/\\") + separator + sha


def file_uri(path: str) -> str:
    text = path.replace("\\", "/")
    if text.startswith("//"):
        host, _, rest = text[2:].partition("/")
        return "file://" + host + "/" + "/".join(quote(part, safe="") for part in rest.split("/"))
    parts = text.split("/")
    if re.match(r"^[A-Za-z]:$", parts[0]):
        return "file:///" + parts[0] + "/" + "/".join(quote(part, safe="") for part in parts[1:])
    return "file://" + "/".join(quote(part, safe="") for part in parts)


def expand_template(template: str, root: str, local_root: str, sha: str) -> str:
    path = local_path(root, local_root, sha)
    values = {"local_path": path, "encoded_local_path": UNSAFE.sub(lambda match: "".join(f"%{byte:02X}" for byte in match.group().encode()), path),
              "relative_path": sha, "encoded_relative_path": sha, "file_uri": file_uri(path), "model_hash": sha}
    uri = re.sub(r"\{\{(\w+)\}\}", lambda match: values.get(match.group(1), match.group(0)), template)
    scheme = SCHEME.match(uri)
    if not scheme or len(scheme.group(1)) < 2 or scheme.group(1).lower() in ("javascript", "data", "vbscript", "blob"):
        raise invalid("The URI template gives no usable address.")
    return uri


def dimensions(path: str) -> tuple[int | None, int | None]:
    try:
        with Image.open(path) as image:
            return int(image.width), int(image.height)
    except Exception:
        return None, None


def cleanup_folders(root: str, has_model, mover, forget) -> dict:
    """Move the empty and the orphaned hash folders below `_deleted`. Never deletes."""
    counts = {"checked_folders": 0, "moved_empty_folders": 0, "moved_orphaned_folders": 0, "skipped_non_hash": 0, "move_failures": 0}
    errors: list[str] = []
    deleted = os.path.join(root, DELETED)
    with os.scandir(root) as entries:
        children = sorted((entry.name for entry in entries if entry.is_dir(follow_symlinks=False) and not entry.name.startswith(".") and entry.name != DELETED), key=str.lower)
    for name in children:
        if not HASH.match(name.lower()):
            counts["skipped_non_hash"] += 1
            continue
        counts["checked_folders"] += 1
        folder = os.path.join(root, name)
        empty = not any(not entry.startswith(".") for entry in os.listdir(folder))
        if not empty and has_model(name.lower()):
            continue
        target = os.path.join(deleted, name)
        number = 2
        while os.path.lexists(target):
            target = os.path.join(deleted, f"{name}-{number}")
            number += 1
        try:
            os.makedirs(deleted, exist_ok=True)
            mover(folder, target)
        except OSError as error:
            counts["move_failures"] += 1
            errors.append(f"{name}: {error.strerror or error}")
            continue
        counts["moved_empty_folders" if empty else "moved_orphaned_folders"] += 1
        forget(name.lower())
    return {**counts, "errors": errors, "deleted_root": deleted.replace("\\", "/"), "moved_total": counts["moved_empty_folders"] + counts["moved_orphaned_folders"]}


class ExampleService:
    def __init__(self, library, detail):
        self.library = library
        self.detail = detail
        self.locks: dict[str, asyncio.Lock] = {}
        self.mover = shutil.move
        self.job_active = lambda: False
        self.cleaning = False
        library.examples = self

    def lock(self, sha: str) -> asyncio.Lock:
        return self.locks.setdefault(sha, asyncio.Lock())

    # ------------------------------------------------------------------ root and models

    async def configured(self) -> tuple[str, dict]:
        settings = await self.library.settings.get()
        root = (settings.get("example_images_path") or "").strip()
        if not root:
            raise DetailError("path_not_configured", NOT_CONFIGURED, 400)
        return root, settings

    async def existing(self) -> tuple[str, dict]:
        root, settings = await self.configured()
        if not await asyncio.to_thread(os.path.isdir, root):
            raise DetailError("path_not_found", NO_FOLDER, 400)
        return root, settings

    async def models_of(self, sha: str, settings: dict) -> list[sqlite3.Row]:
        """Every cached model with this hash in an enabled library, excluded ones included, in library then path order."""
        enabled = enabled_libraries(settings)
        rows = await self.library.read(lambda connection: connection.execute("SELECT * FROM models WHERE sha256 = ?", (sha,)).fetchall())
        return sorted((row for row in rows if row["library"] in enabled), key=lambda row: (LIBRARIES.index(row["library"]), row["path_lower"]))

    @staticmethod
    def primary(rows: list[sqlite3.Row], path) -> sqlite3.Row:
        if path is None:
            return rows[0]
        if not isinstance(path, str) or not path.strip():
            raise invalid("model_path must be a path.")
        wanted = path_key(path.replace("\\", "/"))
        for row in rows:
            if path_key(row["file_path"]) == wanted:
                return row
        raise invalid("model_path is not a model with this hash.")

    @staticmethod
    def display(row, settings: dict) -> str:
        return row["stem"] if settings.get("model_name_display") == "file_name" else row["model_name"]

    async def checked_sidecars(self, rows) -> None:
        for row in rows:
            await self.detail.readable_sidecar(row)

    async def answer(self, primary, files: list[dict] | None = None) -> dict:
        civitai = (await self.detail.sidecar_of(primary)).get("civitai")
        civitai = civitai if isinstance(civitai, dict) else {}
        regular, custom = civitai.get("images"), civitai.get("customImages")
        answer = {"regular_images": regular if isinstance(regular, list) else [], "custom_images": custom if isinstance(custom, list) else [], "model_file_path": primary["file_path"]}
        return {"files": files, **answer} if files is not None else answer

    # ------------------------------------------------------------------ X1

    async def files(self, query) -> dict:
        root, _ = await self.configured()
        sha = valid_hash(query.get("model_hash"))
        return {"files": await asyncio.to_thread(list_folder, root, sha)}

    # ------------------------------------------------------------------ X8

    async def import_files(self, body: dict, uploads: list[tuple[str, str]]) -> dict:
        """`uploads` are (file name, path of the stored upload); the caller removes them."""
        root, settings = await self.configured()
        sha = valid_hash(body.get("model_hash"))
        if not uploads:
            raise invalid("No files were sent.")
        if not await asyncio.to_thread(os.path.isdir, root):
            raise DetailError("path_not_found", NO_FOLDER, 400)
        rows = await self.models_of(sha, settings)
        if not rows:
            raise not_found()
        primary = self.primary(rows, body.get("model_path"))
        await self.checked_sidecars(rows)
        async with self.lock(sha):
            stored, errors, entries = await asyncio.to_thread(self.store_uploads, root, sha, uploads, rows, await self.detail.layout())
            if not entries:
                return {"success": False, "error": "No file could be imported.", "errors": errors, "files": [], **await self.answer(primary)}
            try:
                await self.edit_all(rows, lambda data: self.with_entries(data, entries))
            except DetailError:
                for path in stored:
                    try:
                        os.remove(path)
                    except OSError:
                        pass
                raise
        return {"success": True, "errors": errors, **await self.answer(primary, [file_entry(sha, os.path.basename(path)) for path in stored])}

    def store_uploads(self, root: str, sha: str, uploads, rows, layout: Layout) -> tuple[list[str], list[str], list[dict]]:
        folder = os.path.join(root, sha)
        known: set[str] = set()
        for row in rows:
            civitai = read_strict(sidecar_source(row["file_path"], layout)).get("civitai")
            customs = civitai.get("customImages") if isinstance(civitai, dict) else None
            known.update(item["id"] for item in customs if isinstance(item, dict) and isinstance(item.get("id"), str)) if isinstance(customs, list) else None
        stored, errors, entries = [], [], []
        try:
            for name, upload in uploads:
                with open(upload, "rb") as file:
                    kind = sniff_kind(file.read(16))
                if kind is None:
                    errors.append(f"{name}: unsupported file type")
                    continue
                extension = KIND_EXTENSION[kind]
                os.makedirs(folder, exist_ok=True)
                while True:
                    short = secrets.token_hex(4)
                    if short not in known and not entry_files(root, sha, f"custom_{short}"):
                        break
                known.add(short)
                target = os.path.join(folder, f"custom_{short}{extension}")
                temp = os.path.join(folder, f".custom_{short}.tmp")
                try:
                    shutil.copyfile(upload, temp)
                    os.replace(temp, target)
                except OSError as error:
                    if os.path.exists(temp):
                        os.remove(temp)
                    raise DetailError("io_error", f"The image could not be stored: {error}", 500) from None
                stored.append(target)
                width, height = (None, None) if extension in VIDEOS else dimensions(target)
                entries.append({"id": short, "url": "", "nsfwLevel": 0, "width": width, "height": height, "type": "video" if extension in VIDEOS else "image", "meta": None, "hasMeta": False, "hasPositivePrompt": False})
        except BaseException:
            for path in stored:
                if os.path.exists(path):
                    os.remove(path)
            self.drop_empty(folder)
            raise
        if not entries:
            self.drop_empty(folder)
        return stored, errors, entries

    @staticmethod
    def drop_empty(folder: str) -> None:
        try:
            os.rmdir(folder)
        except OSError:
            pass

    @staticmethod
    def with_entries(data: dict, entries: list[dict]):
        new = copy.deepcopy(data)
        civitai = new.get("civitai") if isinstance(new.get("civitai"), dict) else {}
        custom = civitai.get("customImages") if isinstance(civitai.get("customImages"), list) else []
        civitai["customImages"] = [*custom, *copy.deepcopy(entries)]
        new["civitai"] = civitai
        return new, {}

    async def edit_all(self, rows, mutate) -> None:
        for row in rows:
            await self.detail.edit(row, mutate)

    # ------------------------------------------------------------------ X9

    async def delete(self, body: dict) -> dict:
        root, settings = await self.configured()
        sha = valid_hash(body.get("model_hash"))
        short = body.get("short_id")
        if not isinstance(short, str) or not SHORT_ID.match(short):
            raise invalid("short_id must be 1 to 64 characters of letters, digits, _ and -.")
        rows = await self.models_of(sha, settings)
        if not rows:
            raise not_found()
        primary = rows[0]
        await self.checked_sidecars(rows)
        async with self.lock(sha):
            civitai = (await self.detail.sidecar_of(primary)).get("civitai")
            listed = isinstance(civitai, dict) and isinstance(civitai.get("customImages"), list) and any(isinstance(item, dict) and item.get("id") == short for item in civitai["customImages"])
            files = await asyncio.to_thread(entry_files, root, sha, f"custom_{short}")
            if not listed and not files:
                raise not_found("No such imported image.")
            for path in files:
                try:
                    await asyncio.to_thread(os.remove, path)
                except OSError as error:
                    raise DetailError("io_error", f"The image could not be removed: {error}", 500) from None

            def remove(data: dict):
                civ = data.get("civitai")
                if not isinstance(civ, dict) or not isinstance(civ.get("customImages"), list):
                    return data, {}
                new = copy.deepcopy(data)
                new["civitai"]["customImages"] = [item for item in civ["customImages"] if not (isinstance(item, dict) and item.get("id") == short)]
                return new, {}
            await self.edit_all(rows, remove)
        return await self.answer(primary)

    # ------------------------------------------------------------------ X10

    async def rate(self, body: dict) -> dict:
        _, settings = await self.configured()
        sha = valid_hash(body.get("model_hash"))
        level, source = body.get("nsfw_level"), body.get("source")
        if isinstance(level, bool) or not isinstance(level, int) or level not in LEVELS:
            raise invalid("nsfw_level must be one of 0, 1, 2, 4, 8, 16 and 32.")
        index = body.get("index")
        short = body.get("id")
        if source == "civitai":
            if isinstance(index, bool) or not isinstance(index, int) or index < 0:
                raise invalid("index must be a whole number of 0 or more.")
        elif source == "custom":
            if not isinstance(short, str) or not short:
                raise invalid("id must be the id of an imported image.")
        else:
            raise invalid("source must be civitai or custom.")
        rows = await self.models_of(sha, settings)
        if not rows:
            raise not_found()
        primary = rows[0]
        await self.checked_sidecars(rows)
        civitai = (await self.detail.sidecar_of(primary)).get("civitai")
        civitai = civitai if isinstance(civitai, dict) else {}
        if source == "civitai":
            images = civitai.get("images")
            if not isinstance(images, list) or index >= len(images) or not isinstance(images[index], dict):
                raise not_found("No such image.")
            url = images[index].get("url")

            def mutate(data: dict):
                civ = data.get("civitai")
                items = civ.get("images") if isinstance(civ, dict) else None
                if not isinstance(items, list) or index >= len(items) or not isinstance(items[index], dict) or items[index].get("url") != url or items[index].get("nsfwLevel") == level:
                    return data, {}
                new = copy.deepcopy(data)
                new["civitai"]["images"][index]["nsfwLevel"] = level
                return new, {}
        else:
            customs = civitai.get("customImages")
            if not isinstance(customs, list) or not any(isinstance(item, dict) and item.get("id") == short for item in customs):
                raise not_found("No such imported image.")

            def mutate(data: dict):
                civ = data.get("civitai")
                items = civ.get("customImages") if isinstance(civ, dict) else None
                if not isinstance(items, list) or not any(isinstance(item, dict) and item.get("id") == short and item.get("nsfwLevel") != level for item in items):
                    return data, {}
                new = copy.deepcopy(data)
                for item in new["civitai"]["customImages"]:
                    if isinstance(item, dict) and item.get("id") == short:
                        item["nsfwLevel"] = level
                return new, {}
        async with self.lock(sha):
            await self.edit_all(rows, mutate)
        return await self.answer(primary)

    # ------------------------------------------------------------------ X11

    async def open_folder(self, body: dict, request) -> dict:
        root, settings = await self.configured()
        sha = valid_hash(body.get("model_hash"))
        folder = os.path.join(root, sha)
        if not await asyncio.to_thread(os.path.isdir, folder):
            raise not_found("No example images folder for this model yet.")
        mode, local_root = settings.get("example_images_open_mode"), settings.get("example_images_local_root") or ""
        if mode == "uri_template":
            return {"mode": "uri", "uri": expand_template(settings.get("example_images_open_uri_template") or "", root, local_root, sha)}
        path = local_path(root, local_root, sha)
        if mode == "clipboard":
            return {"mode": "clipboard", "path": path}
        shown = await asyncio.to_thread(self.detail.locations.show, folder.replace("\\", "/"), self.detail.peer_of(request), request.headers)
        return {"mode": "clipboard", "path": path} if shown.get("mode") == "clipboard" else {}

    # ------------------------------------------------------------------ X12

    async def cleanup(self) -> dict:
        root, settings = await self.configured()
        if not await asyncio.to_thread(os.path.isdir, root):
            raise DetailError("path_not_found", NO_FOLDER, 400)
        if self.cleaning or self.job_active():
            raise DetailError("busy", "Example images are being downloaded or cleaned up.", 409)
        enabled = enabled_libraries(settings)

        def prepare(connection):
            scanned = {row["library"]: row["scanned_at"] for row in connection.execute("SELECT library, scanned_at FROM library_state")}
            return all(scanned.get(library) is not None for library in enabled)
        if not await self.library.read(prepare):
            raise DetailError("library_not_scanned", "A library was never scanned, so folders without a model cannot be told.", 409)
        self.cleaning = True
        try:
            def work(connection):
                marks = ",".join("?" * len(enabled))
                result = cleanup_folders(root, lambda sha: connection.execute(f"SELECT 1 FROM models WHERE sha256 = ? AND library IN ({marks}) LIMIT 1", (sha, *enabled)).fetchone() is not None,
                                         self.mover, lambda sha: connection.execute("DELETE FROM example_failures WHERE sha256 = ?", (sha,)))
                connection.commit()
                return result
            result = await self.library.read(work)
        finally:
            self.cleaning = False
        return result
