"""Helpers source tests: the provider answers of source_api_responses.json behind a scripted fake transport. No test opens a socket."""
import asyncio
import hashlib
import json
import re
from collections import deque
from pathlib import Path

from manager.core.provider import ConnectionFailure, Response, Stream
from manager.fakes import FakeTransport

FIXTURES = Path(__file__).parent / "manager" / "fixtures" / "secondary"
API = json.loads((FIXTURES / "source_api_responses.json").read_text(encoding="utf-8"))
SIZES = {"small.safetensors": 1048576, "sub/big.gguf": 4194304, "a.safetensors": 2097152, "2x-Direct-Example.safetensors": 1048576}


def pattern(size: int) -> bytes:
    return bytes(index % 256 for index in range(256)) * (size // 256) + bytes(index % 256 for index in range(size % 256))


def sha_of(name: str) -> str:
    return hashlib.sha256(pattern(SIZES[name])).hexdigest()


def expand(value):
    if isinstance(value, str):
        return re.sub(r"<sha256_of ([^>]+) body>", lambda match: sha_of(match.group(1)), value)
    if isinstance(value, list):
        return [expand(item) for item in value]
    if isinstance(value, dict):
        return {key: expand(item) for key, item in value.items()}
    return value


def entry(name: str) -> dict:
    site, key = name.split(".", 1)
    return expand(API[site][key])


async def chunks(data: bytes, hold=None):
    for start in range(0, len(data), 65536):
        if hold and start >= hold["at"] and not hold["event"].is_set():
            hold["reached"].set()
            await hold["event"].wait()
        yield data[start:start + 65536]


class SourceHost(FakeTransport):
    """Answers the queued entries of source_api_responses.json in order and fails the test on any other request."""

    def __init__(self):
        super().__init__({}, loose=False)
        self.items = deque()
        self.sent = []
        self.hold = None

    def queue(self, *names):
        self.items.extend(names)

    def take(self, method, url, headers, proxy):
        self.sent.append({"method": method, "url": url, "headers": dict(headers), "proxy": proxy})
        assert self.items, f"unexpected request: {method} {url}"
        name = self.items.popleft()
        exchange = name if isinstance(name, dict) else entry(name)
        assert exchange["request"]["url"] == url, f"{name!s:.60}: expected {exchange['request']['url']}, got {url}"
        return exchange

    @staticmethod
    def body_of(exchange) -> bytes:
        if "body_bytes" in exchange:
            return pattern(exchange["body_bytes"])
        body = exchange.get("body")
        return b"" if body is None else body if isinstance(body, bytes) else json.dumps(body).encode()

    async def __call__(self, method, url, headers, json_body, timeout, proxy, max_bytes=None):
        exchange = self.take(method, url, headers, proxy)
        return Response(exchange["status"], {key.lower(): value for key, value in exchange.get("headers", {}).items()}, self.body_of(exchange))

    async def stream(self, method, url, headers, proxy, header_timeout=30):
        exchange = self.take(method, url, headers, proxy)
        data = self.body_of(exchange)

        async def noop():
            pass
        return Stream(exchange["status"], {key.lower(): value for key, value in exchange.get("headers", {}).items()}, chunks(data, self.hold), noop)
