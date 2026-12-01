"""Helpers tests: a fake LLM driven by llm_api_responses.json, a library with a.safetensors and b.safetensors, and an event-stream reader.
The provider is the strict fake transport of the sync tests; no test opens a socket or reaches an LLM."""
import asyncio
import json
import logging
import sys
from collections import deque
from pathlib import Path
from unittest import mock

from library_support import fixture
from sync_support import SyncCase

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from manager.core import agent as agent_module  # noqa: E402
from manager.core.provider import ConnectionFailure, Stream  # noqa: E402
from manager.fakes import Reply  # noqa: E402

LLM = fixture("llm_api_responses.json", "agent")
ERRORS = {item["name"]: item for item in LLM["errors"]}
KEY = "sk-TEST"
OPENAI = "https://api.openai.com/v1"
# Test-only page addresses: the real raw README addresses are unverified and stay out of the code until checked.
TEST_README_URLS = {"huggingface": "https://huggingface.co/{repo}/raw/{revision}/README.md", "modelscope": "https://modelscope.cn/models/{repo}/README.md"}
FOREIGN = {"Sec-Fetch-Site": "cross-site", "Origin": "https://evil.example"}


def reply(name: str) -> Reply:
    """A whole answer: an entry of llm_api_responses.json (`errors.<name>` for an error answer)."""
    if name.startswith("errors."):
        answer = ERRORS[name[len("errors."):]]["answer"]
    else:
        answer = LLM[name]["answer"]
    return Reply(answer["status"], answer.get("body", ""), answer.get("headers", {}))


def assistant(text: str) -> Reply:
    return Reply(200, {"choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}]})


async def noop():
    return None


def stream(lines: list[str], hold: asyncio.Event | None = None, closed: list | None = None) -> Stream:
    """A streamed 200 answer of these SSE lines, sent in odd pieces so a line is split across chunks; `hold` keeps it open before the end."""
    data = ("\n".join(lines) + "\n").encode("utf-8")

    async def chunks():
        for start in range(0, len(data), 37):
            yield data[start:start + 37]
        if hold is not None:
            await hold.wait()

    async def close():
        if closed is not None:
            closed.append(True)
    return Stream(200, {"content-type": "text/event-stream"}, chunks(), close)


def named_stream(name: str, **kwargs) -> Stream:
    return stream(LLM[name]["answer_lines"], **kwargs)


def tool_stream(name: str, arguments: dict, call_id: str = "call_x") -> Stream:
    """A streamed answer that asks for one tool call, the arguments in two fragments."""
    text = json.dumps(arguments)
    half = len(text) // 2
    first = {"choices": [{"index": 0, "delta": {"role": "assistant", "content": None, "tool_calls": [{"index": 0, "id": call_id, "type": "function", "function": {"name": name, "arguments": text[:half]}}]}, "finish_reason": None}]}
    second = {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "function": {"arguments": text[half:]}}]}, "finish_reason": None}]}
    last = {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}
    return stream([f"data: {json.dumps(item)}" for item in (first, second, last)] + ["data: [DONE]"])


def error_stream(name: str) -> Stream:
    answer = ERRORS[name]["answer"]
    body = answer.get("body", "")
    raw = body.encode() if isinstance(body, str) else json.dumps(body).encode()

    async def chunks():
        yield raw
    return Stream(answer["status"], {key.lower(): value for key, value in answer.get("headers", {}).items()}, chunks(), noop)


def parse_events(text: str) -> list[dict]:
    events = []
    for block in text.split("\n\n"):
        lines = [line for line in block.split("\n") if line and not line.startswith(":")]
        if not lines:
            continue
        name = next(line[len("event: "):] for line in lines if line.startswith("event: "))
        data = json.loads(next(line[len("data: "):] for line in lines if line.startswith("data: ")))
        events.append({"event": name, "data": data})
    return events


class Recorder(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


class AgentCase(SyncCase):
    """SyncCase plus a.safetensors and b.safetensors (with sidecars), the LLM settings of the fixtures and a scripted LLM stream."""

    extra_sidecars = {"fennec_style_v1": {"file_name": "fennec_style_v1", "model_name": "Fennec v1", "base_model": "SDXL 1.0"}}

    async def asyncSetUp(self):
        await super().asyncSetUp()
        for stem in ("a", "b", "c"):
            (self.lib / f"{stem}.safetensors").write_bytes(bytes(1000))
        self.write_sidecar("a", {"model_name": "a", "hf_url": "https://huggingface.co/sampleuser/sample-style", "base_model": "Unknown", "tags": []})
        self.write_sidecar("b", {"model_name": "b", "hf_url": "https://huggingface.co/sampleuser/other", "base_model": "SDXL 1.0", "tags": ["t"],
                                 "modelDescription": "d", "civitai": {"trainedWords": ["w"]}})
        self.write_sidecar("c", {"model_name": "c", "hf_url": "https://huggingface.co/sampleuser/third", "tags": []})
        await self.rescan()
        self.agent = self.context.agent
        self.agent.llm.sleep = self.clock.sleep
        self.agent.clock = self.clock
        self.agent.now = self.clock.wall
        self.streams = deque()
        self.fake.stream = self.scripted_stream
        await self.settings(llm_provider="openai", llm_model="some-model", llm_api_key=KEY)
        patcher = mock.patch.dict(agent_module.README_URLS, TEST_README_URLS, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.log = Recorder()
        logging.getLogger().addHandler(self.log)
        self.addCleanup(logging.getLogger().removeHandler, self.log)

    async def scripted_stream(self, method, url, headers, proxy, header_timeout=30, json_body=None):
        self.fake.requests.append({"method": method, "url": url, "headers": dict(headers), "json": json_body, "timeout": header_timeout, "proxy": proxy})
        assert self.streams, f"unexpected streamed request: {url}"
        item = self.streams.popleft()
        if isinstance(item, Exception):
            raise item
        return item

    def llm_requests(self) -> list[dict]:
        return [request for request in self.fake.requests if request["url"].startswith(OPENAI)]

    def page_requests(self) -> list[dict]:
        return [request for request in self.fake.requests if not request["url"].startswith(OPENAI)]

    async def post_json(self, route, body, headers=None):
        response = await self.client.request("POST", f"/api/lm/{route}", json=body, headers=headers or {"X-LM-Client": "lm-ui"})
        return response, await response.json(content_type=None)

    async def events(self, route, body):
        """POST a chat route and read its whole event stream."""
        response = await self.client.request("POST", f"/api/lm/{route}", json=body, headers={"X-LM-Client": "lm-ui"})
        text = await response.text()
        if response.headers.get("Content-Type", "").startswith("text/event-stream"):
            return response, parse_events(text)
        return response, json.loads(text)


__all__ = ["AgentCase", "ConnectionFailure", "ERRORS", "FOREIGN", "KEY", "LLM", "OPENAI", "Reply", "assistant", "error_stream", "named_stream", "parse_events", "reply", "stream", "tool_stream"]
