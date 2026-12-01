"""Helpers tests: the library and recipes of recipes_tree.json built in a temporary folder (the owner has no recipe files, so every file is synthetic)."""
import asyncio
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import quote

from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from library_support import fixture  # noqa: E402
from manager.devserver import CONTEXT, make_app  # noqa: E402
from manager.fakes import FakeTransport  # noqa: E402
from wait_support import until  # noqa: E402

TREE = fixture("recipes_tree.json", "recipes")
IMAGES = Path(__file__).parent / "manager" / "fixtures" / "recipes" / "images"
IDS = {f"r{n}": f"{str(n) * 8}-{str(n) * 4}-4{str(n) * 3}-8{str(n) * 3}-{str(n) * 12}" for n in range(1, 5)}
NAMES = {value: key for key, value in IDS.items()}


def contains(expected, actual, path=""):
    """None when `actual` contains `expected` (extra keys allowed; `<...>` wildcards; `{V}` any integer inside a string); else the first difference."""
    if isinstance(expected, str):
        if expected.startswith("<") and expected.endswith(">"):
            return None
        if "{V}" in expected:
            pattern = re.escape(expected).replace(re.escape("{V}"), r"\d+")
            return None if isinstance(actual, str) and re.fullmatch(pattern, actual) else f"{path}: {actual!r} !~ {expected!r}"
        return None if expected == actual else f"{path}: {actual!r} != {expected!r}"
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return f"{path}: not an object"
        for key, value in expected.items():
            if key not in actual:
                return f"{path}.{key}: missing"
            problem = contains(value, actual[key], f"{path}.{key}")
            if problem:
                return problem
        return None
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(expected) != len(actual):
            return f"{path}: {actual!r} != {expected!r}"
        for index, (one, two) in enumerate(zip(expected, actual)):
            problem = contains(one, two, f"{path}[{index}]")
            if problem:
                return problem
        return None
    return None if expected == actual else f"{path}: {actual!r} != {expected!r}"


class RecipeCase(unittest.IsolatedAsyncioTestCase):
    spec = TREE
    roots = True

    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)
        self.T = str(self.tmp).replace("\\", "/")
        self.L, self.C = self.T + "/loras", self.T + "/checkpoints"
        self.R = self.L + "/recipes"
        for folder in (self.L, self.C):
            Path(folder).mkdir()
        self.build()
        self.fake = FakeTransport({}, loose=True)
        user = str(self.tmp) + "_user"
        self.addCleanup(lambda: shutil.rmtree(user, ignore_errors=True))
        self.app = make_app(user, folders=lambda name: ([self.L] if name == "loras" else [self.C] if name == "checkpoints" else []) if self.roots else [], transport=self.fake)
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.context = self.app[CONTEXT]
        self.now = 1_700_050_000.0
        self.context.fileops.clock = lambda: self.now
        self.sync, self.recipes, self.analysis, self.ops = self.context.sync, self.context.recipes, self.context.recipe_analysis, self.context.fileops
        self.recipes.background = None
        if self.roots:
            for library in ("loras", "checkpoints"):
                await self.call("GET", f"/api/lm/{library}/scan?full_rebuild=true")
            await self.wait_idle()

    def build(self):
        for library, base in (("loras", self.L), ("checkpoints", self.C)):
            for entry in self.spec[library]:
                path = Path(base) / entry["path"]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(entry["json"]), encoding="utf-8") if "json" in entry else path.write_bytes(bytes(entry["size"]))
        for entry in self.spec["recipes"]:
            path = Path(self.R) / entry["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            if "copy" in entry:
                path.write_bytes((IMAGES / Path(entry["copy"]).name).read_bytes())
            elif "json" in entry:
                path.write_text(json.dumps(entry["json"]), encoding="utf-8")
            else:
                path.write_text(entry["text"], encoding="utf-8")

    def sub(self, value):
        if isinstance(value, str):
            value = re.sub(r"\{Q:((?:[^{}]|\{[^{}]*\})*)\}", lambda m: quote(self.sub(m.group(1)), safe=""), value)
            for key, text in (("{R_BACKSLASH}", self.R.replace("/", "\\")), ("{R}", self.R), ("{L}", self.L), ("{C}", self.C), ("{T}", self.T)):
                value = value.replace(key, text)
            return re.sub(r"<(r[1-4])>", lambda m: IDS[m.group(1)], value)
        if isinstance(value, list):
            return [self.sub(item) for item in value]
        if isinstance(value, dict):
            return {key: self.sub(item) for key, item in value.items()}
        return value

    async def call(self, method, path, **kwargs):
        headers = kwargs.pop("headers", None)
        headers = {"X-LM-Client": "lm-ui", **(headers or {})} if not kwargs.pop("no_client", False) else (headers or {})
        response = await self.client.request(method, path, headers=headers, **kwargs)
        try:
            return response, await response.json(content_type=None)
        except ValueError:
            return response, None

    async def wait_idle(self):
        await asyncio.sleep(0.05)
        async def idle():
            return (await self.call("GET", "/api/lm/init-status"))[1]["status"] != "initializing"
        await until(idle)

    async def get(self, url, **kw):
        return await self.call("GET", f"/api/lm/{url}", **kw)

    async def ids(self, url):
        response, body = await self.get(url)
        assert response.status == 200, body
        return [NAMES.get(item["id"], item["id"]) for item in body["items"]], body

    def tree_snapshot(self):
        return {str(p.relative_to(self.R)): (p.stat().st_size, p.stat().st_mtime_ns) for p in Path(self.R).rglob("*") if p.is_file()} if Path(self.R).exists() else {}
