"""The workflows library: resolving a request path to a cached workflow, reading it, writing a graph back
and restoring the original from Civitai. No ComfyUI imports."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import sqlite3
from urllib.parse import urljoin, urlsplit

from .download import DownloadService
from .fileops import FileOps
from .library import read_sidecar
from .packstore import PATH_COLUMN, activation_key
from .provider import USER_AGENT, ConnectionFailure, ProviderError, proxy_url
from .service import LibraryService
from .sidecar import DetailError, atomic_write, dumps, sidecar_source
from .sync import SyncService
from . import workflowfile

MAX_DOWNLOAD = 64 * 1024 * 1024
MAX_HOPS = 5
REDIRECTS = (301, 302, 303, 307, 308)


class KindError(DetailError):
    """A failure the UI tells apart by its `error` text: the kind word there and a sentence in `message`."""

    def __init__(self, kind: str, status: int, message: str, code: str | None = None):
        super().__init__(code or kind, kind, status)
        self.extra = {"message": message}


def disabled() -> KindError:
    return KindError("Workflow management is disabled", 400, "Switch on workflow management in the settings first.", "disabled")


def not_a_workflow() -> KindError:
    return KindError("not_a_workflow", 404, "This file is not a workflow of the library.")


def download_failed(message: str) -> KindError:
    return KindError("download_failed", 502, message)


class WorkflowService:
    """`context.workflows`. K1, K3 and K4 (the bridge routes) use resolve, read, claim and update_from_document."""

    def __init__(self, library: LibraryService, fileops: FileOps, sync: SyncService, downloads: DownloadService):
        self.library = library
        self.fileops = fileops
        self.sync = sync
        self.downloads = downloads
        self.writing: set[str] = set()

    async def resolve(self, file_path) -> sqlite3.Row:
        """The cached workflow whose path equals `file_path` by the path comparison; the cached path is the one opened."""
        settings = await self.library.settings.get()
        if not settings["enable_workflows"]:
            raise disabled()
        if not isinstance(file_path, str) or not file_path.strip():
            raise DetailError("invalid_parameter", "file_path is required.", 400)
        wanted = activation_key(file_path.strip().replace("\\", "/").rstrip("/"))
        roots = {root.path for root in self.library.roots(settings)["workflows"]}
        row = await self.library.read(lambda connection: connection.execute(f"SELECT * FROM models WHERE library = 'workflows' AND {PATH_COLUMN} = ?", (wanted,)).fetchone())
        if row is None or row["root"] not in roots:
            raise not_a_workflow()
        return row

    async def read(self, item: sqlite3.Row) -> dict:
        """{document, format, sha256, name} of the file as it is now; not_a_workflow when it is gone or no longer a workflow."""
        def work():
            try:
                with open(item["file_path"], "rb") as file:
                    data = file.read(workflowfile.MAX_BYTES + 1)
            except OSError:
                return None
            found = workflowfile.parse(data)
            return (*found, hashlib.sha256(data).hexdigest()) if found else None
        found = await asyncio.to_thread(work)
        if found is None:
            raise not_a_workflow()
        display_file = (await self.library.settings.get())["model_name_display"] == "file_name"
        return {"document": found[0], "format": found[1], "sha256": found[2], "name": item["stem"] if display_file else item["model_name"]}

    @contextlib.contextmanager
    def claim(self, item: sqlite3.Row):
        """The per-file marker of a K4 or K5: a second one of the same file meanwhile is 409 busy."""
        key = activation_key(item["file_path"])
        if key in self.writing:
            raise DetailError("busy", "This workflow is being written; try again in a moment.", 409)
        self.writing.add(key)
        try:
            yield key
        finally:
            self.writing.discard(key)

    async def update_from_document(self, item: sqlite3.Row, document, claim: str | None = None) -> str:
        """6.4 steps 4-6: write an editor graph over the file unless it equals it without view state and marker; answers the new sha256.
        A caller that holds `claim(item)` passes its key; without one the call takes the marker itself."""
        if claim is None:
            with self.claim(item) as key:
                return await self.update_from_document(item, document, key)
        if workflowfile.workflow_format(document) != "ui":
            raise DetailError("invalid_parameter", "ComfyUI sent no editor workflow.", 400)
        current = await self.read(item)
        if workflowfile.content_key(current["document"]) == workflowfile.content_key(document):
            raise KindError("no_changes", 400, "The workflow in ComfyUI equals the file.")
        return await self.replace(item, dumps(workflowfile.without_marker(document)))

    async def replace(self, item: sqlite3.Row, data: bytes) -> str:
        """Replace the workflow file atomically under the library's write lane and update its cache row; sidecar and preview stay."""
        settings = await self.library.settings.get()
        roots = self.library.roots(settings)["workflows"]
        async with self.fileops.lane("workflows"):
            try:
                await asyncio.to_thread(atomic_write, item["file_path"], data)
            except OSError as error:
                raise DetailError("io_error", f"The workflow could not be written: {error}", 500) from None
            await asyncio.to_thread(self.fileops.reread_sync, "workflows", roots, self.library.layout(settings), [], [item["file_path"]])
        return hashlib.sha256(data).hexdigest()

    # ------------------------------------------------------------------ K5

    async def restore(self, file_path) -> str:
        """Put the original file of the sidecar's Civitai version back; answers the new sha256."""
        item = await self.resolve(file_path)
        layout = self.library.layout(await self.library.settings.get())
        data = await asyncio.to_thread(lambda: read_sidecar(sidecar_source(item["file_path"], layout))) or {}
        civitai = data.get("civitai") if isinstance(data.get("civitai"), dict) else {}
        files = [entry for entry in civitai.get("files") or [] if isinstance(entry, dict)] if isinstance(civitai.get("files"), list) else []
        entry = next((entry for entry in files if entry.get("primary") is True), files[0] if files else {})
        version, file_id = civitai.get("id"), entry.get("id")
        if not all(isinstance(value, int) and not isinstance(value, bool) and value > 0 for value in (version, file_id)):
            raise KindError("no_source", 400, "The metadata names no Civitai file to download.")
        with self.claim(item):
            body = await self.fetch(f"{self.downloads.base_url}/api/download/models/{version}?fileId={file_id}")
            workflow = await asyncio.to_thread(workflowfile.from_download, body, item["stem"])
            if workflow is None:
                raise download_failed("The download holds no workflow that fits this file.")
            return await self.replace(item, workflow)

    async def fetch(self, url: str) -> bytes:
        """GET with redirects followed by hand: the API key goes to the Civitai host only, https only, at most 64 MiB."""
        settings = await self.library.settings.get()
        try:
            proxy = proxy_url(settings)
        except ProviderError as error:
            raise download_failed(str(error)) from None
        key = (settings.get("civitai_api_key") or "").strip()
        api = urlsplit(self.downloads.base_url).netloc.lower()
        headers = {"User-Agent": USER_AGENT, "Accept": "*/*", "Accept-Encoding": "identity"}
        for _ in range(MAX_HOPS + 1):
            sent = {**headers, "Authorization": f"Bearer {key}"} if key and urlsplit(url).netloc.lower() == api else dict(headers)
            try:
                stream = await self.sync.transport.stream("GET", url, sent, proxy, 30)
            except ConnectionFailure:
                raise download_failed("Civitai could not be reached.") from None
            try:
                if stream.status in REDIRECTS:
                    target = urlsplit(urljoin(url, stream.headers.get("location") or ""))
                    loopback = self.downloads.allow_loopback and target.scheme == "http" and target.hostname == "127.0.0.1"
                    if not stream.headers.get("location") or not (target.scheme == "https" or loopback):
                        raise download_failed("Civitai answered with a redirect that is not followed.")
                    url = target.geturl()
                    continue
                if stream.status == 429:
                    raise DetailError("rate_limited", "Civitai is limiting requests; try again in a moment.", 429)
                if stream.status != 200 or stream.headers.get("content-type", "").lower().startswith("text/html"):
                    raise download_failed(f"Civitai answered with status {stream.status}.")
                length = stream.headers.get("content-length", "")
                if length.isdigit() and int(length) > MAX_DOWNLOAD:
                    raise download_failed("The download is larger than 64 MiB.")
                chunks, total = [], 0
                try:
                    async for block in stream.chunks:
                        total += len(block)
                        if total > MAX_DOWNLOAD:
                            raise download_failed("The download is larger than 64 MiB.")
                        chunks.append(block)
                except ConnectionFailure:
                    raise download_failed("The download broke off.") from None
                return b"".join(chunks)
            finally:
                await stream.close()
        raise download_failed("Civitai answered with too many redirects.")
