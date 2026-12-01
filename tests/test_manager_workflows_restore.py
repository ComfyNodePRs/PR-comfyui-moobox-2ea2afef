"""K5 restores a workflow from the original download (restore_cases.json). A scripted transport answers; no socket."""
import json
import os
import unittest
from pathlib import Path

from filelibs_support import DOCUMENTS, FileLibraryCase, fixture, zip_bytes
from manager.core.provider import ConnectionFailure
from manager.fakes import one

CASES = fixture("restore_cases.json", "bridge")["cases"]


class Script:
    """The exchanges of one case in order; any other request, or a header named in must_not_send, fails the test."""

    def __init__(self):
        self.exchanges = []
        self.failures = []

    async def stream(self, method, url, headers, proxy, header_timeout=30):
        if not self.exchanges:
            self.failures.append(f"unexpected request {method} {url}")
            raise ConnectionFailure("unexpected")
        exchange = self.exchanges.pop(0)
        wanted, response = exchange["request"], exchange["response"]
        if (method, url) != (wanted["method"], wanted["url"]):
            self.failures.append(f"expected {wanted['method']} {wanted['url']}, got {method} {url}")
        for name in wanted.get("must_not_send", []):
            if any(key.lower() == name.lower() for key in headers):
                self.failures.append(f"{name} sent to {url}")
        for name, value in wanted.get("headers", {}).items():
            if headers.get(name) != value:
                self.failures.append(f"{name} of {url} is {headers.get(name)!r}")
        if response.get("network_error"):
            raise ConnectionFailure("refused")
        if "body_json_of" in response:
            body = json.dumps(DOCUMENTS[response["body_json_of"].split(".", 1)[1]], indent=2).encode()
        elif "body_zip" in response:
            body = zip_bytes(response["body_zip"])
        else:
            body = response.get("body_text", "").encode()
        return one(response["status"], body, response.get("headers"))

    async def __call__(self, *args, **kwargs):
        raise AssertionError("K5 makes no API call")


class Restore(FileLibraryCase):
    async def asyncSetUp(self):
        self.transport = Script()
        await super().asyncSetUp()

    def snapshot(self) -> dict:
        return {path.name: path.read_bytes() for path in Path(self.W).rglob("*") if path.is_file()}

    async def run_case(self, case):
        self.transport.exchanges = [self.fill(exchange) for exchange in case["exchanges"]]
        self.transport.failures = []
        if "settings" in case:
            await self.post("settings", case["settings"])
        path = self.fill(case["file_path"])
        before = self.snapshot()
        response, body = await self.post("workflows/restore", {"file_path": path})
        label = case["name"]
        self.assertEqual(response.status, case["status"], f"{label}: {body}")
        self.assertEqual(self.transport.failures, [], label)
        self.assertEqual(self.transport.exchanges, [], f"{label}: requests not made")
        self.contains(case.get("body_exact", case.get("body", {})), body, label, exact="body_exact" in case)
        after = self.snapshot()
        temp = self.context.detail.tmp_dir
        self.assertEqual(os.listdir(temp) if os.path.isdir(temp) else [], [], label)
        self.assertFalse([name for name in after if name.startswith(".")], label)
        self.assertEqual({name: data for name, data in after.items() if name != Path(path).name}, {name: data for name, data in before.items() if name != Path(path).name}, label)
        if response.status == 200:
            self.assertEqual(body["sha256"], self.sha(path))
            for target, document in case.get("file_equals", {}).items():
                self.assertEqual(json.loads(Path(self.fill(target)).read_text(encoding="utf-8")), DOCUMENTS[document.split(".", 1)[1]])
            if "list_item" in case:
                self.contains(case["list_item"], await self.item("workflows", case["list_item"]["file_path"]), label)
        else:
            self.assertEqual(after[Path(path).name], before[Path(path).name], label)

    async def test_cases(self):
        for case in CASES:
            if case.get("standalone"):
                continue  # the dev server is standalone already; the case below runs every other case there too
            with self.subTest(case["name"]):
                await self.run_case(case)

    async def test_works_without_comfyui(self):
        self.assertTrue(self.context.library.standalone)
        await self.run_case(next(case for case in CASES if case.get("standalone")))


if __name__ == "__main__":
    unittest.main()
