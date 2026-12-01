"""The LLM client: the configured rule, one OpenAI-compatible endpoint and the Ollama model list.

Requests go only to the resolved base's scheme, host and port, through the transport (tests replace it); redirects are not
followed. The API key is read from the settings for each request and never appears in an error text. No aiohttp or ComfyUI imports.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any
from urllib.parse import urlsplit

from .provider import ConnectionFailure, ProviderError, USER_AGENT, proxy_url

PRESETS = {
    "openai": "https://api.openai.com/v1",
    "ollama": "http://localhost:11434/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "google": "https://generativelanguage.googleapis.com/v1beta/openai",
    "opencode-go": "https://opencode.ai/zen/go/v1",
}
KEYLESS = ("ollama", "custom")
FIRST_BYTE_SECONDS = 60
WHOLE_SECONDS = 120
SILENCE_SECONDS = 30
RETRY_AFTER_MAX = 20
UNAVAILABLE_PAUSES = (2, 5)
MAX_MODELS = 500
MAX_BASE = 500
ERROR_CHARS = 300
MAX_ANSWER_BYTES = 8 * 1024 * 1024
NOT_CONFIGURED = "LLM provider is not configured."
KINDS = {
    "unauthorized": (401, "The AI provider refused the API key."),
    "rate_limited": (429, "The AI provider is limiting requests; try again later."),
    "unavailable": (503, "The AI provider could not be reached."),
    "error": (502, "The AI provider answered something unexpected."),
}


class AgentError(Exception):
    """A failure of the AI routes: the code and HTTP status."""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status


class LLMError(AgentError):
    """kind: unauthorized, rate_limited, unavailable or error. `answered` is the provider's HTTP status, when it answered; `wait` its Retry-After."""

    def __init__(self, kind: str, message: str = "", answered: int | None = None, wait: float = 1.0):
        super().__init__(f"llm_{kind}", message or KINDS[kind][1], KINDS[kind][0])
        self.kind = kind
        self.answered = answered
        self.wait = wait


def resolved_base(settings: dict) -> str:
    base = (settings.get("llm_api_base") or "").strip().rstrip("/")
    return base or PRESETS.get(settings.get("llm_provider") or "", "")


def configured(settings: dict) -> bool:
    """3.1: a base, a model, and a key unless the provider runs without one."""
    if not resolved_base(settings) or not (settings.get("llm_model") or "").strip():
        return False
    return settings.get("llm_provider") in KEYLESS or bool((settings.get("llm_api_key") or "").strip())


def check_base(value: str) -> str:
    """An address typed into the AI settings: http(s), a host, no credentials, at most 500 characters."""
    value = value.strip().rstrip("/")
    try:
        parts = urlsplit(value)
    except ValueError:
        parts = None
    if len(value) > MAX_BASE or parts is None or parts.scheme not in ("http", "https") or not parts.hostname or "@" in parts.netloc:
        raise AgentError("forbidden_url", "The address must be an http or https address with a host, without a user name or password, of at most 500 characters.")
    return value


def is_local(host: str) -> bool:
    """A loopback or private address; such a server is asked without the proxy."""
    if host.lower() == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_private or address.is_link_local


def redact(text: str, key: str) -> str:
    """A provider text as it may be shown: the key replaced by ***, at most 300 characters."""
    if key:
        text = text.replace(key, "***")
    return text[:ERROR_CHARS]


def retry_seconds(headers: dict) -> float:
    value = (headers.get("retry-after") or "").strip()
    return min(float(value), RETRY_AFTER_MAX) if value.replace(".", "", 1).isdigit() else 1.0


def failure(status: int, headers: dict, body: bytes, key: str) -> LLMError:
    if status in (401, 403):
        return LLMError("unauthorized", answered=status)
    if status == 429:
        return LLMError("rate_limited", answered=status, wait=retry_seconds(headers))
    if status >= 500:
        return LLMError("unavailable", answered=status)
    if 300 <= status < 400:
        return LLMError("error", "The AI provider redirected the request; redirects are not followed.", status)
    text = redact(body.decode("utf-8", "replace").strip(), key)
    return LLMError("error", f"The AI provider answered {status}" + (f": {text}" if text else "."), status)


class LLMClient:
    def __init__(self, transport: Callable[[], Any], sleep: Callable[[float], Awaitable] = asyncio.sleep):
        self.transport = transport
        self.sleep = sleep

    @staticmethod
    def proxy_for(settings: dict, url: str) -> str | None:
        if is_local(urlsplit(url).hostname or ""):
            return None
        try:
            return proxy_url(settings)
        except ProviderError as problem:
            raise LLMError("unavailable", str(problem)) from None

    @staticmethod
    def headers(key: str, json_body: bool) -> dict:
        headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
        if json_body:
            headers["Content-Type"] = "application/json"
        if key:
            headers["Authorization"] = f"Bearer {key}"
        return headers

    async def retrying(self, attempt: Callable[[], Awaitable[Any]]) -> Any:
        """One request with the retries: one more after a 429 (its Retry-After, at most 20 s), two more after a failed connection or a 5xx."""
        limited, pauses = False, list(UNAVAILABLE_PAUSES)
        while True:
            try:
                return await attempt()
            except LLMError as problem:
                if problem.kind == "rate_limited" and not limited:
                    limited = True
                    await self.sleep(problem.wait)
                elif problem.kind == "unavailable" and pauses:
                    await self.sleep(pauses.pop(0))
                else:
                    raise

    async def request(self, settings: dict, method: str, url: str, key: str, json_body: Any = None) -> Any:
        """A whole answer parsed as JSON."""
        proxy = self.proxy_for(settings, url)

        async def attempt():
            try:
                reply = await self.transport()(method, url, self.headers(key, json_body is not None), json_body, WHOLE_SECONDS, proxy, MAX_ANSWER_BYTES)
            except ConnectionFailure:
                raise LLMError("unavailable") from None
            if reply.status != 200:
                raise failure(reply.status, reply.headers, reply.body, key)
            try:
                return json.loads(reply.body.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise LLMError("error", "The AI provider did not answer JSON.", reply.status) from None
        return await self.retrying(attempt)

    async def complete(self, settings: dict, body: dict) -> dict:
        """POST <base>/chat/completions without streaming."""
        return await self.request(settings, "POST", resolved_base(settings) + "/chat/completions", settings.get("llm_api_key") or "", {"model": settings["llm_model"], **body, "stream": False})

    async def stream(self, settings: dict, body: dict) -> AsyncIterator[dict]:
        """POST <base>/chat/completions with `stream: true`: the parsed chunks until `data: [DONE]`. Closing the iterator ends the connection."""
        url = resolved_base(settings) + "/chat/completions"
        key = settings.get("llm_api_key") or ""
        proxy = self.proxy_for(settings, url)
        payload = {"model": settings["llm_model"], **body, "stream": True}

        async def attempt():
            try:
                reply = await self.transport().stream("POST", url, self.headers(key, True), proxy, FIRST_BYTE_SECONDS, json_body=payload)
            except ConnectionFailure:
                raise LLMError("unavailable") from None
            if reply.status != 200:
                data = b""
                try:
                    async for block in reply.chunks:
                        data += block
                        if len(data) > 4096:
                            break
                except ConnectionFailure:
                    pass
                await reply.close()
                raise failure(reply.status, reply.headers, data, key)
            return reply
        reply = await self.retrying(attempt)
        chunks = reply.chunks.__aiter__()
        pending, received = "", 0
        try:
            while True:
                try:
                    block = await asyncio.wait_for(chunks.__anext__(), SILENCE_SECONDS)
                except StopAsyncIteration:
                    return
                except (asyncio.TimeoutError, ConnectionFailure):
                    raise LLMError("unavailable", "The AI provider stopped sending its answer.") from None
                received += len(block)
                if received > MAX_ANSWER_BYTES:
                    raise LLMError("error", "The AI provider's answer is too large.")
                pending += block.decode("utf-8", "replace")
                *lines, pending = pending.split("\n")
                for line in lines:
                    line = line.strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        return
                    try:
                        chunk = json.loads(data)
                    except ValueError:
                        continue
                    if isinstance(chunk, dict):
                        yield chunk
        finally:
            await reply.close()

    async def model_ids(self, settings: dict) -> list[str]:
        """G3: the ids of GET <resolved base>/models with the saved key, sorted, at most 500."""
        body = await self.request(settings, "GET", resolved_base(settings) + "/models", settings.get("llm_api_key") or "")
        entries = body.get("data") if isinstance(body, dict) else None
        if not isinstance(entries, list):
            raise LLMError("error", "The AI provider did not answer a model list.")
        return sorted({item["id"] for item in entries if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"]})[:MAX_MODELS]

    async def server_models(self, settings: dict, provider: str, api_base: str) -> list[str]:
        """G4: the models of an Ollama (GET <host root>/api/tags) or custom server (GET <base>/models). The saved key goes only to the saved base."""
        saved = resolved_base(settings)
        base = check_base(api_base) if api_base.strip() else saved
        if not base:
            raise AgentError("invalid_parameter", "api_base is required when no address is saved.")
        key = (settings.get("llm_api_key") or "") if base == saved else ""
        if provider == "ollama":
            root = base[:-3] if base.endswith("/v1") else base
            body = await self.request(settings, "GET", root + "/api/tags", key)
            entries, field = (body.get("models") if isinstance(body, dict) else None), "name"
        else:
            body = await self.request(settings, "GET", base + "/models", key)
            entries, field = (body.get("data") if isinstance(body, dict) else None), "id"
        if not isinstance(entries, list):
            raise LLMError("error", "The server did not answer a model list.")
        return [item[field] for item in entries if isinstance(item, dict) and isinstance(item.get(field), str) and item[field]][:MAX_MODELS]
