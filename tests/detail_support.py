"""Helpers tests: the fixture library plus the files a fixture adds, sidecar comparison, snapshots."""
import copy
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from library_support import LibraryTestCase, build_library, expand, fixture, matches  # noqa: E402,F401


def detail(name):
    return fixture(name, "detail")


def snapshot(root: Path):
    return sorted((str(path.relative_to(root)), path.stat().st_size, path.stat().st_mtime_ns) for path in root.rglob("*") if path.is_file())


class DetailCase(LibraryTestCase):
    """The fixture library, scanned once, plus `add_files`, then one quick scan."""

    add_files: list = []

    async def asyncSetUp(self):
        await super().asyncSetUp()
        await self.first_scan()
        if self.add_files:
            build_library(self.lib, {"files": self.add_files})
            await self.get("/api/lm/loras/scan")

    def original(self, relative: str):
        for entry in [*self.spec["files"], *self.add_files]:
            if entry["path"] == relative and "json" in entry:
                return copy.deepcopy(entry["json"])
        raise KeyError(relative)

    def read_json(self, relative: str):
        return json.loads((self.lib / relative).read_text(encoding="utf-8"))

    def expected_sidecar(self, case: dict):
        if "equals" in case:
            return expand(case["equals"], self.root)
        original = self.original(case["sidecar"])
        target = original
        patch = case.get("patch")
        if "civitai_patch" in case:
            target, patch = original["civitai"], case["civitai_patch"]
        for key, value in (patch or {}).items():
            if value == "{REMOVED}":
                target.pop(key, None)
            else:
                target[key] = expand(value, self.root)
        return original

    def assert_sidecar(self, case: dict):
        actual, expected = self.read_json(case["sidecar"]), self.expected_sidecar(case)
        self.assertEqual(list(actual.items()), list(expected.items()), case.get("name"))

    async def post(self, path, body=None, **kwargs):
        headers = {"X-LM-Client": "lm-ui", **kwargs.pop("headers", {})}
        return await self.call("POST", path, json=body, headers=headers, **kwargs)

    async def item(self, name, library="loras"):
        _, body = await self.get(f"/api/lm/{library}/list?page_size=50&search={name}&search_filename=true")
        return next(item for item in body["items"] if item["file_name"] == name)
