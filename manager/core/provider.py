"""Outbound requests: transport, pacing and rate limits, and the Civitai and CivArchive providers.

Nothing here opens a socket unless a request is made; tests replace the transport. No ComfyUI imports.
"""
from __future__ import annotations

import asyncio
import heapq
import json
import math
import re
import time
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from typing import Any

from .version import VERSION

CIVITAI_API = "https://civitai.com/api/v1"
CIVARCHIVE_API = "https://civarchive.com/api"
MAX_IN_FLIGHT = 2
MIN_GAP = 0.25
CONNECT_TIMEOUT = 10
TOTAL_TIMEOUT = 30
PREVIEW_TIMEOUT = 60
PREVIEW_MAX_BYTES = 50 * 1024 * 1024
CACHE_SECONDS = 300
CACHE_ENTRIES = 256
MAX_CONSECUTIVE_429 = 5
USER_AGENT = f"MooBox-LM/{VERSION}"
INTERACTIVE, BULK = 0, 1


class ProviderError(Exception):
    """kind: rate_limited (with retry_after), unauthorized, unavailable, bad_answer."""

    def __init__(self, kind: str, message: str, retry_after: int = 0, status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.retry_after = retry_after
        self.status = status


class ConnectionFailure(Exception):
    """The transport got no answer: DNS, refused, timeout, proxy failure."""


class Cancelled(Exception):
    """A bulk run was asked to stop; raised from the request that was waiting or in flight."""


@dataclass
class Control:
    """What a bulk run lends its requests: a stop signal and a way to show a cooldown wait."""

    event: asyncio.Event
    on_wait: Callable[[int | None], None]


CONTROL: ContextVar[Control | None] = ContextVar("moobox_sync_control", default=None)


@dataclass
class Response:
    status: int
    headers: dict[str, str]
    body: bytes


@dataclass
class Stream:
    """A response whose body is still to be read: redirects are not followed, `chunks` yields the body blocks, `close` ends the connection."""

    status: int
    headers: dict[str, str]
    chunks: Any
    close: Callable[[], Awaitable]


Transport = Callable[..., Awaitable[Response]]


class AiohttpTransport:
    """The real transport. The session is created inside the first request, never earlier."""

    async def stream(self, method: str, url: str, headers: dict, proxy: str | None, header_timeout: float = 30, json_body: Any = None) -> Stream:
        import aiohttp
        session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, connect=CONNECT_TIMEOUT, sock_connect=CONNECT_TIMEOUT))
        try:
            reply = await asyncio.wait_for(session.request(method, url, headers=headers, json=json_body, proxy=proxy, allow_redirects=False), header_timeout)
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as problem:
            await session.close()
            raise ConnectionFailure(type(problem).__name__) from None

        async def blocks():
            try:
                async for block in reply.content.iter_chunked(1 << 20):
                    yield block
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as problem:
                raise ConnectionFailure(type(problem).__name__) from None

        async def close():
            reply.close()
            await session.close()
        return Stream(reply.status, {key.lower(): value for key, value in reply.headers.items()}, blocks(), close)

    async def __call__(self, method: str, url: str, headers: dict, json_body: Any, timeout: float, proxy: str | None, max_bytes: int | None = None) -> Response:
        import aiohttp
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout, connect=CONNECT_TIMEOUT)) as session:
                async with session.request(method, url, headers=headers, json=json_body, proxy=proxy, allow_redirects=False) as reply:
                    chunks, total = [], 0
                    async for block in reply.content.iter_chunked(1 << 16):
                        total += len(block)
                        if max_bytes is not None and total > max_bytes:
                            return Response(413, {}, b"")
                        chunks.append(block)
                    return Response(reply.status, {key.lower(): value for key, value in reply.headers.items()}, b"".join(chunks))
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as problem:
            raise ConnectionFailure(type(problem).__name__) from None


def proxy_url(settings: dict) -> str | None:
    """The proxy URL from the settings, None when disabled; a bad setting fails the request (never a direct fallback)."""
    if not settings.get("proxy_enabled"):
        return None
    host, port, kind = (settings.get("proxy_host") or "").strip(), (settings.get("proxy_port") or "").strip(), settings.get("proxy_type") or "http"
    if not host or not port:
        raise ProviderError("unavailable", "The proxy in Settings is switched on but has no host or port.")
    if kind in ("socks4", "socks5"):
        raise ProviderError("unavailable", "SOCKS proxies are not supported here (no SOCKS library is installed); choose an HTTP proxy in Settings.")
    user, password = settings.get("proxy_username") or "", settings.get("proxy_password") or ""
    login = f"{user}:{password}@" if user or password else ""
    return f"{kind}://{login}{host}:{port}"


@dataclass(order=True)
class _Waiter:
    priority: int
    order: int
    future: asyncio.Future = field(compare=False)


class Gate:
    """Per-host pacing: at most 2 requests in flight, 250 ms between starts, interactive before bulk, and the 429 cooldown."""

    def __init__(self, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], Awaitable] = asyncio.sleep):
        self.clock, self.sleep = clock, sleep
        self.in_flight = 0
        self.last_start = -1e9
        self.cooldown_until = 0.0
        self.streak = 0
        self.waiters: list[_Waiter] = []
        self.counter = 0
        self.pacing = asyncio.Lock()

    def remaining(self) -> int:
        return max(0, math.ceil(self.cooldown_until - self.clock()))

    async def acquire(self, priority: int) -> None:
        self.counter += 1
        waiter = _Waiter(priority, self.counter, asyncio.get_running_loop().create_future())
        heapq.heappush(self.waiters, waiter)
        self.wake()
        await waiter.future
        async with self.pacing:
            wait = self.last_start + MIN_GAP - self.clock()
            if wait > 0:
                await self.sleep(wait)
            self.last_start = self.clock()

    def wake(self) -> None:
        while self.waiters and self.in_flight < MAX_IN_FLIGHT:
            waiter = heapq.heappop(self.waiters)
            if not waiter.future.done():
                self.in_flight += 1
                waiter.future.set_result(None)

    def release(self) -> None:
        self.in_flight -= 1
        self.wake()

    def start_cooldown(self, hint: int | None) -> int:
        self.streak += 1
        wait = hint if hint else min(30, 2 ** (self.streak - 1))
        wait = max(1, min(600, wait))
        self.cooldown_until = self.clock() + wait
        return wait


def retry_hint(response: Response) -> int | None:
    limit = re.search(r"t=(\d+)", response.headers.get("ratelimit") or response.headers.get("RateLimit") or "")
    if limit:
        return int(limit.group(1))
    header = response.headers.get("retry-after") or response.headers.get("Retry-After")
    if header:
        if header.strip().isdigit():
            return int(header)
        try:
            return max(1, math.ceil(parsedate_to_datetime(header).timestamp() - time.time()))
        except (TypeError, ValueError):
            pass
    try:
        seconds = json.loads(response.body.decode("utf-8")).get("rateLimit", {}).get("retryAfterSeconds")
        return int(seconds) if isinstance(seconds, (int, float)) else None
    except (ValueError, AttributeError):
        return None


class Requester:
    """Sends the requests of one provider host through the transport with retries, pacing and the cooldown."""

    def __init__(self, transport: Callable[[], Transport], settings: Callable[[], Awaitable[dict]], clock=time.monotonic, sleep=asyncio.sleep):
        self.transport = transport
        self.settings = settings
        self.clock, self.sleep = clock, sleep
        self.gates: dict[str, Gate] = {}

    async def call(self, control: Control | None, *args) -> Response:
        """One transport call; a stop signal abandons it."""
        call = asyncio.ensure_future(self.transport()(*args))
        if control is None:
            return await call
        stop = asyncio.ensure_future(control.event.wait())
        try:
            await asyncio.wait({call, stop}, return_when=asyncio.FIRST_COMPLETED)
            if not call.done():
                call.cancel()
                raise Cancelled()
            return call.result()
        finally:
            stop.cancel()

    async def nap(self, control: Control | None, seconds: float) -> None:
        """A retry pause; a bulk run's stop signal is looked at every second."""
        while seconds > 0:
            if control and control.event.is_set():
                raise Cancelled()
            step = min(seconds, 1.0) if control else seconds
            await self.sleep(step)
            seconds -= step

    def gate(self, host: str) -> Gate:
        return self.gates.setdefault(host, Gate(self.clock, self.sleep))

    async def send(self, host: str, method: str, url: str, *, json_body: Any = None, key: str = "", priority: int = INTERACTIVE, timeout: float = TOTAL_TIMEOUT, max_bytes: int | None = None, expect_json: bool = True) -> tuple[int, Any]:
        """(status, parsed JSON or raw bytes). 404 is a result; every other failure raises ProviderError."""
        gate = self.gate(host)
        bulk = priority == BULK
        settings = await self.settings()
        proxy = proxy_url(settings)
        headers = {"Accept": "application/json" if expect_json else "*/*", "User-Agent": USER_AGENT}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        attempts = 5 if bulk else 3
        failures = 0
        control = CONTROL.get() if bulk else None
        while True:
            if control and control.event.is_set():
                raise Cancelled()
            remaining = gate.remaining()
            if remaining:
                if not control:
                    raise ProviderError("rate_limited", f"Civitai is rate limiting requests. Try again in {remaining} seconds.", retry_after=remaining)
                control.on_wait(remaining)
                await self.sleep(min(remaining, 1.0))
                continue
            if control:
                control.on_wait(None)
            await gate.acquire(priority)
            try:
                if control and control.event.is_set():
                    raise Cancelled()
                response = await self.call(control, method, url, headers, json_body, timeout, proxy, max_bytes)
            except ConnectionFailure:
                response = None
            finally:
                gate.release()
            if response is None or response.status >= 500:
                failures += 1
                if failures >= attempts:
                    if response is None:
                        raise ProviderError("unavailable", "The model source did not answer.")
                    raise ProviderError("bad_answer", f"The model source answered {response.status}.", status=response.status)
                await self.nap(control, min(2 ** (failures - 1), 8))
                continue
            if response.status == 429:
                wait = gate.start_cooldown(retry_hint(response))
                if not bulk or gate.streak >= MAX_CONSECUTIVE_429:
                    raise ProviderError("rate_limited", f"Civitai is rate limiting requests. Try again in {wait} seconds.", retry_after=wait)
                continue
            gate.streak = 0
            if response.status in (401, 403):
                raise ProviderError("unauthorized", "The model source refused the request.", status=response.status)
            if response.status == 404:
                return 404, None
            if response.status == 413:
                return 413, None
            if response.status >= 400:
                raise ProviderError("bad_answer", f"The model source answered {response.status}.", status=response.status)
            if not expect_json:
                return response.status, response
            try:
                return response.status, json.loads(response.body.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise ProviderError("bad_answer", "The model source did not answer JSON.") from None


class Cache:
    def __init__(self, clock):
        self.clock = clock
        self.items: dict[str, tuple[float, Any]] = {}

    def get(self, key: str):
        found = self.items.get(key)
        return found[1] if found and self.clock() - found[0] < CACHE_SECONDS else None

    def stale(self, key: str):
        """An entry even after it expired; it stays until the size limit evicts it."""
        found = self.items.get(key)
        return found[1] if found else None

    def put(self, key: str, value) -> None:
        if len(self.items) >= CACHE_ENTRIES:
            self.items.pop(min(self.items, key=lambda name: self.items[name][0]))
        self.items[key] = (self.clock(), value)


class Civitai:
    name, metadata_source = "civitai", "civitai_api"
    host = "civitai.com"

    def __init__(self, requester: Requester, settings: Callable[[], Awaitable[dict]], clock=time.monotonic, base: str = CIVITAI_API):
        self.requester, self.settings = requester, settings
        self.cache = Cache(clock)
        self.base = base
        self.on_model = None

    async def get(self, path: str, priority: int, fresh: bool = False, cache: bool = False):
        url = f"{self.base}/{path}"
        if cache and not fresh and (hit := self.cache.get(url)) is not None:
            return hit
        key = (await self.settings()).get("civitai_api_key") or ""
        status, body = await self.requester.send(self.host, "GET", url, key=key, priority=priority)
        if status == 404:
            return None
        if not isinstance(body, dict):
            raise ProviderError("bad_answer", "The model source did not answer the expected JSON.")
        if cache:
            self.cache.put(url, body)
        if self.on_model and path.startswith("models/"):
            await self.on_model(body)
        return body

    async def by_hash(self, sha: str, priority: int = INTERACTIVE):
        return await self.get(f"model-versions/by-hash/{sha}", priority)

    async def by_hashes(self, hashes: list[str], priority: int = BULK) -> list[dict]:
        key = (await self.settings()).get("civitai_api_key") or ""
        status, body = await self.requester.send(self.host, "POST", f"{self.base}/model-versions/by-hash", json_body=hashes, key=key, priority=priority)
        if not isinstance(body, list):
            raise ProviderError("bad_answer", "The model source did not answer the expected JSON.")
        return [item for item in body if isinstance(item, dict)]

    async def version(self, version_id: int, priority: int = INTERACTIVE, fresh: bool = False):
        return await self.get(f"model-versions/{version_id}", priority, fresh, cache=True)

    async def model(self, model_id: int, priority: int = INTERACTIVE, fresh: bool = False):
        return await self.get(f"models/{model_id}", priority, fresh, cache=True)


class CivArchive:
    """Hash lookup fallback. UNVERIFIED: CivArchive publishes no API documentation; the path and the key names are assumptions and civarchive_api_responses.json is hand-written. Parsing is tolerant; correct it against one real answer."""

    name, metadata_source = "civarchive", "civarchive"
    host = "civarchive.com"

    def __init__(self, requester: Requester):
        self.requester = requester

    async def by_hash(self, sha: str, priority: int = INTERACTIVE):
        status, body = await self.requester.send(self.host, "GET", f"{CIVARCHIVE_API}/sha256/{sha}", priority=priority)
        if status == 404 or not isinstance(body, dict):
            return None
        return normalise_civarchive(body, sha)


def normalise_civarchive(body: dict, sha: str) -> dict | None:
    """(version record, model record, deleted) of a CivArchive answer in the shapes, or None when the asked hash is not among its files."""
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    version, model = data.get("version"), data.get("model")
    if not isinstance(version, dict):
        return None
    files = []
    for entry in version.get("files") or []:
        if not isinstance(entry, dict):
            continue
        copy = {key: value for key, value in entry.items() if key not in ("sha256", "mirrors")}
        digest = str(entry.get("sha256") or "").upper()
        copy["hashes"] = {**(entry.get("hashes") if isinstance(entry.get("hashes"), dict) else {}), **({"SHA256": digest} if digest else {})}
        mirror = next((m for m in entry.get("mirrors") or [] if isinstance(m, dict) and not m.get("deletedAt") and m.get("url")), None)
        if mirror and "downloadUrl" not in copy:
            copy["downloadUrl"] = mirror["url"]
        files.append(copy)
    if not any(str(file.get("hashes", {}).get("SHA256", "")).lower() == sha.lower() for file in files):
        return None
    record = {key: value for key, value in version.items() if key not in ("files", "nsfw_level", "deletedAt")}
    record["files"] = files
    record.setdefault("images", [])
    if "nsfw_level" in version:
        record["nsfwLevel"] = version["nsfw_level"]
    model = model if isinstance(model, dict) else {}
    model_record = {key: value for key, value in model.items() if key not in ("is_nsfw", "creator_username", "creator_image", "deletedAt")}
    if "is_nsfw" in model:
        model_record["nsfw"] = model["is_nsfw"]
    if model.get("creator_username"):
        model_record["creator"] = {"username": model["creator_username"], "image": model.get("creator_image")}
    record.setdefault("model", {k: model_record[k] for k in ("name", "type", "nsfw") if k in model_record})
    record.setdefault("modelId", model.get("id"))
    return {"version": record, "model": model_record, "deleted": bool(model.get("deletedAt") or version.get("deletedAt"))}


# ---------------------------------------------------------------------------- registry

SOURCES = (
    {"platform": "huggingface", "label": "Hugging Face", "supports_enrichment": True, "supports_download": True, "default_revision": "main", "example_url": "https://huggingface.co/user/repo"},
    {"platform": "modelscope", "label": "ModelScope", "supports_enrichment": True, "supports_download": True, "default_revision": "master", "example_url": "https://modelscope.cn/models/user/repo"},
    {"platform": "modelscope-ai", "label": "ModelScope (International)", "supports_enrichment": True, "supports_download": False, "default_revision": "master", "example_url": "https://www.modelscope.ai/models/user/repo"},
    {"platform": "tensorart", "label": "TensorArt", "supports_enrichment": False, "supports_download": False, "default_revision": "", "example_url": "https://tensor.art/models/827823520299086029"},
    {"platform": "openmodeldb", "label": "OpenModelDB", "supports_enrichment": True, "supports_download": True, "default_revision": "", "example_url": "https://openmodeldb.info/models/4x-UltraSharp"},
)
NAME = r"[A-Za-z0-9_.\-]+"
URL_PATTERNS = (
    ("huggingface", re.compile(rf"^https?://(?:www\.)?huggingface\.co/({NAME}/{NAME})(?:[/?#].*)?$", re.I), "https://huggingface.co/{}"),
    ("modelscope", re.compile(rf"^https?://(?:www\.)?modelscope\.(?:cn|com)/models/({NAME}/{NAME})(?:[/?#].*)?$", re.I), "https://modelscope.cn/models/{}"),
    ("modelscope-ai", re.compile(rf"^https?://(?:www\.)?modelscope\.ai/models/({NAME}/{NAME})(?:[/?#].*)?$", re.I), "https://www.modelscope.ai/models/{}"),
    ("tensorart", re.compile(r"^https?://(?:www\.)?(?:tensor\.art|tusi\.cn)/models/(\d+)(?:[/?#].*)?$", re.I), "https://tensor.art/models/{}"),
    ("openmodeldb", re.compile(r"^https?://(?:www\.)?openmodeldb\.info/models/([A-Za-z0-9_][A-Za-z0-9_.\-]*)(?:[/?#].*)?$", re.I), "https://openmodeldb.info/models/{}"),
)


def recognise_url(text: str) -> dict | None:
    for platform, pattern, canonical in URL_PATTERNS:
        found = pattern.match((text or "").strip())
        if found:
            return {"platform": platform, "id": found.group(1), "canonical_url": canonical.format(found.group(1))}
    return None
