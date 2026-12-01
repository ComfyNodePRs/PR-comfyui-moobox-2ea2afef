"""List behaviour that an earlier version of the list got wrong."""
import json
import sys
import unittest
from pathlib import Path

from library_support import LibraryTestCase, build_library

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class TrimmedComparisonTests(LibraryTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        padded = {"model_name": "Padded", "base_model": "  Pony ", "tags": [" Anime ", "anime", "", "  "], "civitai": {"id": 1, "modelId": 7}}
        plain = {"model_name": "Plain", "base_model": "pony", "tags": ["style"], "civitai": {"id": 2, "modelId": 7}}
        build_library(self.lib / "extra", {"files": [
            {"path": "padded.safetensors", "size": 10}, {"path": "padded.metadata.json", "json": padded},
            {"path": "plain.safetensors", "size": 10}, {"path": "plain.metadata.json", "json": plain}]})
        await self.first_scan()

    async def names(self, query):
        _, body = await self.get(f"/api/lm/loras/list?page_size=50&{query}")
        return sorted(item["file_name"] for item in body["items"])

    async def test_base_models_and_tags_compare_trimmed_and_folded(self):
        self.assertEqual(await self.names("base_model=PONY"), ["Beta10", "beta2", "padded", "plain"])
        self.assertEqual(await self.names("base_model=%20pony%20"), ["Beta10", "beta2", "padded", "plain"])
        self.assertEqual(await self.names("tag_include=%20ANIME%20"), ["alpha", "padded"])
        self.assertEqual(await self.names("tag_include=anime&tag_include=ANIME&tag_logic=all"), ["alpha", "padded"])
        self.assertEqual(await self.names("search=padded&search_tags=true&tag_exclude=anime"), [])

    async def test_a_blank_value_equals_an_absent_one(self):
        _, everything = await self.get("/api/lm/loras/list?page_size=50")
        self.assertEqual(await self.names("base_model=%20&tag_include=%20&model_type=%20&search=%20"), sorted(item["file_name"] for item in everything["items"]))

    async def test_civitai_model_id_combines_with_the_other_filters(self):
        self.assertEqual(await self.names("civitai_model_id=7"), ["padded", "plain"])
        self.assertEqual(await self.names("civitai_model_id=7&tag_include=style"), ["plain"])
        self.assertEqual(await self.names("civitai_model_id=7&folder=nowhere"), [])
        self.assertEqual(await self.names("civitai_model_id=7&base_model=sdxl%201.0"), [])


class DisabledLibraryTests(LibraryTestCase):
    async def test_a_disabled_library_lists_nothing(self):
        vae = self.tmp / "vae"
        vae.mkdir()
        (vae / "v.safetensors").write_bytes(b"1234")
        mapping = {"loras": [str(self.lib)], "vae": [str(vae)]}
        await self.start(lambda name: mapping.get(name, []))
        await self.call("POST", "/api/lm/settings", json={"enable_other_models": True})
        await self.call("POST", "/api/lm/first-scan/start", json={})
        await self.wait_idle()
        self.assertEqual((await self.get("/api/lm/other/list"))[1]["total"], 1)
        await self.call("POST", "/api/lm/settings", json={"enable_other_models": False})
        _, body = await self.get("/api/lm/other/list")
        self.assertEqual((body["items"], body["total"], body["total_pages"]), ([], 0, 0))
        self.assertEqual(json.loads(json.dumps(body))["page"], 1)


if __name__ == "__main__":
    unittest.main()
