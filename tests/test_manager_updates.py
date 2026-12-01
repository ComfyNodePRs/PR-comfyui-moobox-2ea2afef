"""The pure logic (signature, classification, description text) and the update answers replayed from updates_library.json."""
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

from library_support import fixture
from manager.core import update_logic as logic
from manager.devserver import CONTEXT, make_app
from manager.fakes import FakeTransport
from wait_support import until

CLASSES = fixture("classification_cases.json", "updates")
DESCRIPTIONS = fixture("description_text_cases.json", "updates")
LIBRARY = fixture("updates_library.json", "updates")


def epoch(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp() if text else None


def first_difference(expected, actual, path=""):
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in expected:
            if key.startswith("_"):
                continue
            if key not in actual:
                return f"{path}.{key}: missing"
            problem = first_difference(expected[key], actual[key], f"{path}.{key}")
            if problem:
                return problem
        extra = {key for key in actual if key not in expected}
        return f"{path}: extra keys {sorted(extra)}" if extra else None
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            return f"{path}: {len(actual)} items != {len(expected)}"
        for index, (one, two) in enumerate(zip(expected, actual)):
            problem = first_difference(one, two, f"{path}[{index}]")
            if problem:
                return problem
        return None
    return None if expected == actual else f"{path}: {actual!r} != {expected!r}"


class Logic(unittest.TestCase):
    def test_signatures(self):
        for case in CLASSES["signature_cases"]["cases"]:
            with self.subTest(case["name"]):
                sig = logic.signature(case["version_name"], case["base"], case.get("model_bases", []))
                got = {"number": list(sig.number) if sig.number else None, "format": sorted(sig.format), "flavour": sorted(sig.flavour), "prerelease": sorted(sig.prerelease), "words": sorted(sig.words)}
                expected = {key: (sorted(value) if isinstance(value, list) and key != "number" else value) for key, value in case["expect"].items()}
                self.assertEqual(got, expected)

    def test_candidates(self):
        for case in CLASSES["candidate_cases"]["cases"]:
            with self.subTest(case["name"]):
                owned = [dict(id=o["id"], name=o["name"], released=epoch(o["date"]), size=o["size"]) for o in case["owned"]]
                base, reference = case["base"], logic.newest(owned)
                candidates = [dict(id=x["id"], name=x["name"], released=epoch(x["date"]), size=x["size"], base=x["base"]) for x in case["candidates"]]
                same = lambda item: item["base"].strip().casefold() == base.strip().casefold()
                line = [x for x in candidates if (same(x) or not base) and logic.newer(x, reference)]
                other = {}
                for item in candidates:
                    if base and not same(item) and logic.newer(item, reference):
                        key = item["base"].casefold()
                        if key not in other or logic.newer(item, other[key]):
                            other[key] = item
                got = {str(key): list(value) for key, value in logic.classify(base, owned, line, [x["base"] for x in candidates]).items()}
                got.update({str(item["id"]): ["possible", "other_base"] for item in other.values()})
                self.assertEqual(got, case["expect"])

    def test_descriptions(self):
        for case in DESCRIPTIONS["cases"]:
            with self.subTest(case["name"]):
                source = case.get("html")
                if "html_repeat" in case:
                    source = case["html_repeat"]["unit"] * case["html_repeat"]["times"]
                expected = case.get("text")
                if "text_repeat" in case:
                    expected = case["text_repeat"]["unit"] * case["text_repeat"]["times"] + case["text_repeat"]["then"]
                self.assertEqual(logic.description_text(source), expected)


class LibraryCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)
        self.L = str(self.tmp).replace("\\", "/") + "/loras"
        for entry in LIBRARY["files"]:
            path = Path(self.L) / entry["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(bytes(entry["size"]))
            if "mtime" in entry:
                os.utime(path, (entry["mtime"], entry["mtime"]))
            if entry["sidecar"] is not None:
                stem = path.stem
                path.with_suffix(".metadata.json").write_text(json.dumps({**entry["sidecar"], "file_name": stem, "sha256": stem[0] * 64}), encoding="utf-8")
        self.fake = FakeTransport({}, loose=True)
        user = str(self.tmp) + "_user"
        self.addCleanup(lambda: shutil.rmtree(user, ignore_errors=True))
        self.app = make_app(user, folders=lambda name: [self.L] if name == "loras" else [], transport=self.fake)
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.context = self.app[CONTEXT]
        self.updates = self.context.updates
        self.now = epoch(LIBRARY["now"])
        self.updates.now = lambda: self.now
        await self.call("POST", "/api/lm/settings", json=LIBRARY["settings"])
        await self.call("POST", "/api/lm/first-scan/start", json={})
        await self.wait_idle()
        self.load_store(LIBRARY["store"])

    def load_store(self, store):
        connection = sqlite3.connect(self.context.library.database.path)
        for model in store["models"]:
            connection.execute("INSERT OR REPLACE INTO remote_models VALUES (?, ?, ?, ?, ?)", (model["model_id"], model["name"], model["type"], model["status"], epoch(model["checked_at"])))
            for position, v in enumerate(model["versions"]):
                connection.execute("INSERT OR REPLACE INTO remote_versions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                    model["model_id"], v["version_id"], position, v.get("name"), v.get("base_model"), epoch(v.get("released_at")), v.get("file_count"), v.get("size_bytes"), v.get("usage_control"), v.get("availability"),
                    epoch(v.get("early_access_ends_at")), json.dumps(v["paid_access"]) if v.get("paid_access") else None, v.get("preview_url"), v.get("thumbnail_url"), v.get("description"), json.dumps(v["files"]) if v.get("files") else None))
        for model_id in store.get("ignored_models", []):
            connection.execute("INSERT OR REPLACE INTO ignored_models VALUES (?, ?)", (model_id, self.now))
        for item in store.get("ignored_versions", []):
            connection.execute("INSERT OR REPLACE INTO ignored_versions VALUES (?, ?, ?)", (item["model_id"], item["version_id"], self.now))
        connection.commit()
        connection.close()
        self.updates.generation += 1

    async def call(self, method, path, **kwargs):
        response = await self.client.request(method, path, headers={"X-LM-Client": "lm-ui"}, **kwargs)
        try:
            return response, await response.json(content_type=None)
        except ValueError:
            return response, None

    async def wait_idle(self):
        import asyncio
        await asyncio.sleep(0.05)
        async def idle():
            return (await self.call("GET", "/api/lm/init-status"))[1]["status"] != "initializing"
        await until(idle)

    def sub(self, value):
        return json.loads(json.dumps(value).replace("{L}", self.L))


class Answers(LibraryCase):
    async def test_overview(self):
        response, body = await self.call("GET", "/api/lm/loras/updates/overview")
        self.assertEqual(response.status, 200, body)
        self.assertIsNone(first_difference(self.sub(LIBRARY["expect_overview"]), body), first_difference(self.sub(LIBRARY["expect_overview"]), body))

    async def test_old_versions(self):
        response, body = await self.call("GET", "/api/lm/loras/updates/old-versions")
        self.assertIsNone(first_difference(self.sub(LIBRARY["expect_old_versions"]), body), first_difference(self.sub(LIBRARY["expect_old_versions"]), body))

    async def test_versions_of_700(self):
        response, body = await self.call("GET", "/api/lm/loras/updates/versions/700")
        expected = self.sub(LIBRARY["expect_versions_700"])
        self.assertIsNone(first_difference(expected, body), first_difference(expected, body))

    async def test_list_flags(self):
        flags = LIBRARY["expect_list_flags"]
        response, body = await self.call("GET", "/api/lm/loras/list?page_size=50")
        got = {item["file_name"]: item["update_available"] for item in body["items"]}
        self.assertEqual(got, {key: value for key, value in flags["update_available"].items() if key in got and True} | {key: got[key] for key in got if key not in flags["update_available"]})
        only = await self.call("GET", "/api/lm/loras/list?page_size=50&update_available_only=true")
        self.assertEqual(sorted(item["file_name"] for item in only[1]["items"]), sorted(key for key, value in flags["update_available"].items() if value))
        for key, value in flags["version_count"].items():
            self.assertEqual(next(item for item in body["items"] if item["file_name"] == key)["version_count"], value)

    async def test_other_prefixes_are_404(self):
        for route in ("overview", "old-versions", "versions/1"):
            response, body = await self.call("GET", f"/api/lm/other/updates/{route}")
            self.assertEqual((response.status, body["code"]), (404, "not_found"), route)

    async def test_ignore_lists(self):
        response, body = await self.call("POST", "/api/lm/loras/updates/ignore", json={"modelId": 100, "shouldIgnore": True})
        self.assertTrue(body["success"] and body["record"]["shouldIgnore"])
        again = await self.call("POST", "/api/lm/loras/updates/ignore", json={"modelId": 100, "shouldIgnore": True})
        self.assertEqual(again[1]["record"]["shouldIgnore"], True)
        response, body = await self.call("POST", "/api/lm/loras/updates/ignore-version", json={"modelId": 100, "versionId": 1002, "shouldIgnore": True})
        self.assertIn("1002", json.dumps(body["record"]["versions"]))
        bad = await self.call("POST", "/api/lm/loras/updates/ignore", json={"modelId": "x", "shouldIgnore": True})
        self.assertEqual(bad[0].status, 400)


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------------------- endpoint_cases.json replay

from manager.core.provider import ConnectionFailure  # noqa: E402
from recipes_support import contains  # noqa: E402
from sync_support import Clock  # noqa: E402

CASES = fixture("endpoint_cases.json", "updates")["cases"]
BULK = fixture("civitai_models_bulk.json", "updates")


class Endpoints(LibraryCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.clock = Clock()
        self.fake = FakeTransport(self.expand_models(BULK["exchanges"]))
        self.context.sync.transport = self.fake
        sync = self.context.sync
        sync.requester.clock, sync.requester.sleep, sync.civitai.cache.clock = self.clock, self.clock.sleep, self.clock
        sync.requester.gates.clear()  # a gate made before the swap would keep the real clock
        self.base = 1796040000.0
        self.updates.now = lambda: self.base + self.clock.t - 1000
        self.context.downloads.now = self.updates.now

    @staticmethod
    def expand_models(value):
        if isinstance(value, str) and value.startswith("<models.") and value.endswith(">"):
            return BULK["models"][value[8:-1]]
        if isinstance(value, dict):
            return {key: Endpoints.expand_models(item) for key, item in value.items()}
        if isinstance(value, list):
            return [Endpoints.expand_models(item) for item in value]
        return value

    def apply_state(self, state):
        if "now" in state:
            self.base = epoch(state["now"])
            self.updates.now = lambda: self.base + self.clock.t - 1000
            self.context.downloads.now = self.updates.now
        if "files" in state and not state["files"]:
            for path in list(Path(self.L).rglob("*.safetensors")):
                path.unlink()
            self.rescan_needed = True
        patch = (state or {}).get("store_patch", {})
        connection = sqlite3.connect(self.context.library.database.path)
        for model in patch.get("models", []):
            if "checked_at" in model:
                connection.execute("UPDATE remote_models SET checked_at = ? WHERE model_id = ?", (epoch(model["checked_at"]), model["model_id"]))
            if "status" in model:
                connection.execute("UPDATE remote_models SET status = ? WHERE model_id = ?", (model["status"], model["model_id"]))
        connection.commit()
        connection.close()
        self.updates.generation += 1

    async def send(self, spec):
        kwargs = {"json": spec["json"]} if "json" in spec else {"data": spec["text"]} if "text" in spec else {}
        return await self.call(spec["method"], spec["path"], **kwargs)

    async def step(self, case, root=True):
        if case.get("state"):
            self.apply_state(case["state"])
        if getattr(self, "rescan_needed", False):
            self.rescan_needed = False
            await self.call("GET", "/api/lm/loras/scan?full_rebuild=true")
            await self.wait_idle()
        self.fake.script.clear()
        self.fake.expect(*[ConnectionFailure("down") if name == "<connection error>" else name for name in case.get("provider", [])])
        before = len(self.fake.requests)
        if "during" in case:
            real, seen = self.clock.sleep, []

            async def spy(seconds):
                if not seen:
                    seen.append(await self.call("POST", case["during"]["request"]["path"], json={}))
                await real(seconds)
            self.context.sync.requester.sleep = spy
        response, body = await self.send(case["request"])
        self.assertEqual(response.status, case.get("status", 200), (case.get("name"), body))
        for name, value in case.get("headers", {}).items():
            self.assertEqual(response.headers[name], value)
        for key in ("body", "body_contains"):
            if key in case:
                problem = contains(self.sub(case[key]), body)
                self.assertIsNone(problem, (case.get("name"), problem, body))
        self.assertEqual(len(self.fake.requests) - before, len(case.get("provider", [])), case.get("name"))
        for follow in case.get("then", []):
            await self.step(follow, False)


def endpoint_test(case):
    async def run(self):
        await self.step(case)
    return run


for _case in CASES:
    setattr(Endpoints, "test_" + _case["name"], endpoint_test(_case))


class LooseFake(unittest.IsolatedAsyncioTestCase):
    async def test_bulk_ids_answered_from_the_recorded_models(self):
        bulk = json.loads((Path(__file__).parent / "manager" / "fixtures" / "updates" / "civitai_models_bulk.json").read_text(encoding="utf-8"))
        models = bulk["models"]
        exchanges = {"model_100": {"request": {"method": "GET", "url": "https://civitai.com/api/v1/models/100"}, "status": 200, "body": models["model_100"]},
                     "model_600": {"request": {"method": "GET", "url": "https://civitai.com/api/v1/models/600"}, "status": 200, "body": models["model_600"]}}
        fake = FakeTransport(exchanges, loose=True)
        answer = await fake("GET", "https://civitai.com/api/v1/models?ids=100,600,999&limit=100&nsfw=true", {}, None, 5, None)
        self.assertEqual(answer.status, 200)
        self.assertEqual(sorted(item["id"] for item in json.loads(answer.body)["items"]), [100, 600])
