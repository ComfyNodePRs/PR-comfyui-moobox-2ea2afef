"""A transport that answers from recorded exchanges instead of the network. Used by the tests and the dev server's --fake-source; opens no socket."""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import re
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from PIL import Image
from urllib.parse import parse_qs, urlsplit

from .core.provider import ConnectionFailure, Response, Stream

BY_HASH = "https://civitai.com/api/v1/model-versions/by-hash"
JPEG = b"\xff\xd8\xff\xe0fake-preview"


@dataclass
class Reply:
    """A scripted answer. `url_has` and `json` are checked against the request when given."""

    status: int = 200
    body: Any = None
    headers: dict = field(default_factory=dict)
    url_has: str = ""
    json: Any = None


def resolve(exchanges: dict) -> dict:
    """The exchanges with `body_same_as` and `body_is_array_of` replaced by the bodies they name."""
    done = {}
    for name, exchange in exchanges.items():
        done[name] = dict(exchange)
    for exchange in done.values():
        if "body_same_as" in exchange and "body" not in exchange:
            exchange["body"] = done[exchange["body_same_as"]]["body"]
        if "body_is_array_of" in exchange and "body" not in exchange:
            exchange["body"] = [done[other]["body"] for other in exchange["body_is_array_of"]]
    return done


def response_of(status: int, headers: dict | None, body: Any) -> Response:
    raw = body if isinstance(body, bytes) else body.encode() if isinstance(body, str) else json.dumps(body).encode()
    return Response(status, {key.lower(): value for key, value in (headers or {}).items()}, raw)


class FakeTransport:
    """Strict mode (tests): every request must be the next scripted item. Loose mode (dev server): any request found in the table is answered, as often as it comes."""

    def __init__(self, exchanges: dict | None = None, loose: bool = False):
        self.exchanges = resolve(exchanges or {})
        self.loose = loose
        self.script: deque = deque()
        self.requests: list[dict] = []
        self.files = FakeFiles()

    async def stream(self, method: str, url: str, headers: dict, proxy: str | None, header_timeout: float = 30, json_body: Any = None) -> Stream:
        self.requests.append({"method": method, "url": url, "headers": dict(headers), "json": json_body, "timeout": header_timeout, "proxy": proxy})
        if self.files.script:
            item = self.files.script.popleft()
            if isinstance(item, Exception) or (isinstance(item, type) and issubclass(item, Exception)):
                raise item if isinstance(item, Exception) else item()
            if isinstance(item, Reply):
                return one(item.status, item.body if isinstance(item.body, bytes) else json.dumps(item.body).encode(), item.headers)
        if self.loose:
            known = next((item for item in self.exchanges.values() if (item["request"]["method"], item["request"]["url"]) == (method, url)), None)
            if known is not None:
                body = pattern_bytes(known["body_bytes"], 1) if "body_bytes" in known else known.get("body")
                return one(known["status"], body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else b"", known.get("headers"))
        if self.loose and "/api/" not in url and not DOWNLOAD_PATH.match(urlsplit(url).path):
            return one(200, sample_image(url), {"content-type": "image/jpeg"})
        return self.files.serve(url, headers)

    @classmethod
    def from_file(cls, path: str) -> "FakeTransport":
        with open(path, encoding="utf-8") as file:
            data = json.load(file)
        fake = cls(data["exchanges"], loose=True)
        for version, files in data.get("downloads", {}).items():
            for file_id, spec in files.items():
                fake.files.contents[(int(version), int(file_id))] = pattern_bytes(spec["size"], spec.get("seed", 1))
        fake.files.delay = data.get("block_delay", 0)
        return fake

    def expect(self, *items) -> None:
        """Items: an exchange name, `name@url-part` (that exchange's answer for a request whose URL has the part), a Reply, `Preview(...)` or ConnectionFailure."""
        self.script.extend(items)

    async def __call__(self, method: str, url: str, headers: dict, json_body: Any, timeout: float, proxy: str | None, max_bytes: int | None = None) -> Response:
        self.requests.append({"method": method, "url": url, "headers": dict(headers), "json": json_body, "timeout": timeout, "proxy": proxy})
        if self.loose:
            return self.lookup(method, url, json_body)
        if not self.script:
            raise AssertionError(f"unexpected request: {method} {url}")
        item = self.script.popleft()
        if isinstance(item, type) and issubclass(item, Exception) or isinstance(item, Exception):
            raise item if isinstance(item, Exception) else item()
        if isinstance(item, Reply):
            assert item.url_has in url, f"expected a request for {item.url_has!r}, got {url}"
            assert item.json is None or item.json == json_body, f"unexpected body {json_body!r}"
            return response_of(item.status, item.headers, item.body)
        name, _, part = item.partition("@")
        exchange = self.exchanges[name]
        if part:
            assert part in url, f"expected a request for {part!r}, got {url}"
        else:
            wanted = exchange["request"]
            assert (method, url) == (wanted["method"], wanted["url"]), f"expected {wanted['method']} {wanted['url']}, got {method} {url}"
            assert "json" not in wanted or wanted["json"] == json_body, f"unexpected body {json_body!r}"
        return response_of(exchange["status"], exchange.get("headers"), exchange.get("body"))

    def lookup(self, method: str, url: str, json_body: Any) -> Response:
        if method == "POST" and url == BY_HASH:
            wanted = set(json_body or [])
            found = [exchange["body"] for exchange in self.exchanges.values()
                     if exchange["request"]["url"].startswith(BY_HASH + "/") and exchange["status"] == 200 and exchange["request"]["url"].rsplit("/", 1)[1] in wanted]
            return response_of(200, {}, found)
        for exchange in self.exchanges.values():
            if (exchange["request"]["method"], exchange["request"]["url"]) == (method, url):
                return response_of(exchange["status"], exchange.get("headers"), exchange.get("body"))
        bulk = re.match(r"^https://civitai\.com/api/v1/models\?ids=([\d,]+)&", url)
        if method == "GET" and bulk:
            known = {}
            for exchange in self.exchanges.values():
                body = exchange.get("body")
                if exchange["status"] == 200 and isinstance(body, dict):
                    for model in body.get("items", [body]):
                        if isinstance(model, dict) and "id" in model and "modelVersions" in model:
                            known[model["id"]] = model
            return response_of(200, {"Content-Type": "application/json"}, {"items": [known[i] for i in map(int, bulk.group(1).split(",")) if i in known], "metadata": {}})
        if "civitai.com/api/" in url or "civarchive.com/api/" in url:
            return response_of(404, {}, {"error": "Not found"})
        return Response(200, {"content-type": "image/jpeg"}, JPEG)


def sample_image(url: str) -> bytes:
    """A small JPEG whose colour follows the URL: what the dev server's fake source answers for an image host."""
    digest = hashlib.sha256(url.encode()).digest()
    buffer = io.BytesIO()
    Image.new("RGB", (96, 128), (digest[0], digest[1], digest[2])).save(buffer, "JPEG")
    return buffer.getvalue()


def preview(url_has: str = "", content_type: str = "image/jpeg", size: int = 64, status: int = 200) -> Reply:
    return Reply(status, JPEG.ljust(size, b"\0") if status == 200 else b"", {"Content-Type": content_type}, url_has)


__all__ = ["FakeTransport", "Reply", "preview", "ConnectionFailure"]


# ---------------------------------------------------------------------------- file downloads

BLOCK = 262144
DOWNLOAD_PATH = re.compile(r"^/api/download/models/(\d+)$")


def pattern_bytes(size: int, seed: int) -> bytes:
    """The generated contents of the download fixtures: byte i is (i * 31 + seed) % 251."""
    cycle = bytes((i * 31 + seed) % 251 for i in range(251))
    return (cycle * (size // 251 + 1))[:size]


class FakeFiles:
    """Serves generated contents for the download route with Range, ETag, holds and cuts. Part of the fake transport: no socket."""

    def __init__(self):
        self.contents: dict[tuple[int, int], bytes] = {}
        self.hold_after: int | None = None
        self.cut_after: int | None = None
        self.released = asyncio.Event()
        self.script: deque = deque()
        self.delay = 0

    def serve(self, url: str, headers: dict) -> Stream:
        parts = urlsplit(url)
        match = DOWNLOAD_PATH.match(parts.path)
        file_id = int(parse_qs(parts.query).get("fileId", ["0"])[0])
        body = self.contents.get((int(match.group(1)), file_id)) if match else None
        if body is None:
            return one(404, b'{"error": "Model not found"}')
        size, reply = len(body), {"accept-ranges": "bytes", "etag": '"content-v1"', "content-type": "application/octet-stream"}
        wanted = re.match(r"bytes=(\d+)-", headers.get("Range", ""))
        if wanted and int(wanted.group(1)) >= size:
            return Stream(416, {**reply, "content-range": f"bytes */{size}"}, one_chunk(b""), noop)
        start = int(wanted.group(1)) if wanted else 0
        if wanted:
            status, reply["content-range"] = 206, f"bytes {start}-{size - 1}/{size}"
        else:
            status = 200
        data = body[start:]
        reply["content-length"] = str(len(data))
        return Stream(status, reply, self.blocks(data), noop)

    async def blocks(self, data: bytes):
        sent = 0
        for start in range(0, len(data), BLOCK):
            if self.cut_after is not None and sent >= self.cut_after:
                self.cut_after = None
                raise ConnectionFailure("cut")
            if self.hold_after is not None and sent >= self.hold_after:
                await self.released.wait()
            if self.delay:
                await asyncio.sleep(self.delay)
            block = data[start:start + BLOCK]
            sent += len(block)
            yield block


async def noop() -> None:
    return None


async def one_chunk(data: bytes):
    if data:
        yield data


def one(status: int, data: bytes, headers: dict | None = None) -> Stream:
    return Stream(status, {key.lower(): value for key, value in (headers or {}).items()}, one_chunk(data), noop)
