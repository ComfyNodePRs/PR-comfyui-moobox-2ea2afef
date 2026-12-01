"""Filters and facets: the golden fixtures replayed against the dev server app."""
import asyncio
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

from aiohttp.test_utils import TestClient, TestServer

from library_support import build_library, expand, fixture
from wait_support import until

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from manager.devserver import CONTEXT, make_app, models_provider

TREE = fixture("filter_tree.json", "filters")
SETTING_DEFAULTS = {"show_only_sfw": False, "enable_other_models": True, "lora_syntax_format": "legacy", "model_name_display": "model_name",
                    "priority_tags": {"lora": "", "checkpoint": "", "embedding": ""}}


def qs(query: dict) -> str:
    pairs = []
    for key, value in query.items():
        pairs += [(key, item) for item in value] if isinstance(value, list) else [(key, value)]
    return urlencode(pairs)


class FilterTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)
        self.models = self.tmp / "models"
        self.root = str(self.models).replace("\\", "/")
        build_library(self.models, TREE)
        await self.start()
        await self.call("POST", "/api/lm/settings", json=TREE["settings"])
        await self.call("POST", "/api/lm/first-scan/start", json={})
        await self.wait_idle()

    async def start(self):
        self.app = make_app(str(self.tmp / "user"), folders=models_provider(str(self.models)))
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.service = self.app[CONTEXT].library

    async def call(self, method, path, **kwargs):
        response = await self.client.request(method, path, **kwargs)
        return response, await response.json(content_type=None)

    async def get(self, path, **kwargs):
        return await self.call("GET", path, **kwargs)

    async def wait_idle(self, page=None):
        suffix = f"?page={page}" if page else ""
        await asyncio.sleep(0.05)
        async def idle():
            return (await self.get("/api/lm/init-status" + suffix))[1]["status"] != "initializing"
        await until(idle)

    async def with_settings(self, case, request):
        settings = case.get("settings", {})
        for key, value in settings.items():
            await self.call("POST", "/api/lm/settings", json={key: value})
        try:
            return await request()
        finally:
            for key in settings:
                await self.call("POST", "/api/lm/settings", json={key: SETTING_DEFAULTS[key]})

    async def names(self, library, query):
        _, body = await self.get(f"/api/lm/{library}/list?{qs({'page_size': 50, **query})}")
        return [item["file_name"] for item in body["items"]], body["total"]


class ListedTests(FilterTestCase):
    async def test_listed_models_of_every_library(self):
        for library, expected in TREE["listed"].items():
            names, _ = await self.names(library, {})
            self.assertEqual(names, expected, library)


class FacetTests(FilterTestCase):
    cases = fixture("facets_cases.json", "filters")

    async def test_cases_agree_with_the_list(self):
        for case in self.cases["cases"]:
            async def run():
                query = dict(case["query"])
                _, body = await self.get(f"/api/lm/{case['library']}/facets?{qs(query)}")
                self.assertTrue(body["success"], (case, body))
                self.assertEqual(body["total"], case["total"], case["query"])
                self.assertEqual(body["facets"], case["facets"], case["query"])
                names, total = await self.names(case["library"], {key: value for key, value in query.items() if key != "facet"})
                self.assertEqual((names, total), (case["list_file_names"], case["total"]), case["query"])
            await self.with_settings(case, run)

    async def test_errors_and_ignored_parameters(self):
        for case in self.cases["errors"]:
            response, body = await self.get(f"/api/lm/{case['library']}/facets?{qs(case['query'])}")
            self.assertEqual((response.status, body["code"], body["success"]), (case["status"], case["code"], False), case)
        for case in self.cases["ignored_parameters"]:
            response, body = await self.get(f"/api/lm/{case['library']}/facets?{qs(case['query'])}")
            self.assertEqual((response.status, body["total"]), (200, case["total"]))

    async def test_invariants_over_the_cross_product(self):
        for folder in (None, "chars", "styles"):
            for letter in (None, "A", "D"):
                for health in (None, "no_preview"):
                    for base in (None, "Pony"):
                        for sfw in (False, True):
                            query = {key: value for key, value in (("folder", folder), ("first_letter", letter), ("health", health), ("base_model", base)) if value}
                            await self.call("POST", "/api/lm/settings", json={"show_only_sfw": sfw})
                            await self.check_invariants(query)
        await self.call("POST", "/api/lm/settings", json={"show_only_sfw": False})

    async def facets(self, query):
        return (await self.get(f"/api/lm/loras/facets?{qs(query)}"))[1]

    async def check_invariants(self, query):
        body = await self.facets(query)
        _, listed = await self.get(f"/api/lm/loras/list?{qs({**query, 'page_size': 50})}")
        self.assertEqual(body["total"], listed["total"], query)
        without_letter = await self.facets({key: value for key, value in query.items() if key != "first_letter"})
        self.assertEqual(sum(body["facets"]["letter"].values()), without_letter["total"], query)
        without_folder = await self.facets({key: value for key, value in query.items() if key != "folder"})
        folders = body["facets"]["folder"]
        self.assertEqual(folders.get("", {"total": 0})["total"], without_folder["total"], query)
        self.assertEqual(sum(entry["direct"] for entry in folders.values()), without_folder["total"], query)
        for flag, value in body["facets"]["health"].items():
            single = await self.facets({**{key: v for key, v in query.items() if key != "health"}, "health": flag})
            self.assertEqual(value, single["total"], (query, flag))

    async def test_civitai_model_id_combines_with_the_other_filters_in_list_and_facets(self):
        for query in ({"civitai_model_id": 10, "base_model": "Pony"}, {"civitai_model_id": 10, "folder": "styles"}, {"civitai_model_id": 10}):
            names, total = await self.names("loras", query)
            self.assertEqual((await self.facets(query))["total"], total, query)
        self.assertEqual((await self.names("loras", {"civitai_model_id": 10, "base_model": "Pony"}))[0], [])


class AggregateTests(FilterTestCase):
    cases = fixture("aggregates.json", "filters")

    async def test_option_lists_and_search_tags(self):
        for group in ("base_models", "top_tags", "model_types", "search_tags"):
            for case in self.cases[group]:
                async def run():
                    _, body = await self.get(f"/api/lm/{case['path']}?{qs(case['query'])}")
                    self.assertEqual(body, {"success": True, **case["answer"]}, case)
                await self.with_settings(case, run)

    async def test_limit_errors(self):
        for case in self.cases["limit_errors"]:
            response, body = await self.get(f"/api/lm/{case['path']}?{qs(case['query'])}")
            self.assertEqual((response.status, body["code"]), (400, "invalid_parameter"), case)

    async def test_priority_tags_follow_the_settings_at_once(self):
        for case in self.cases["priority_tags"]:
            async def run():
                _, body = await self.get(f"/api/lm/{case['path']}")
                self.assertEqual(body, {"success": True, **case["answer"]}, case)
            await self.with_settings(case, run)


class ExcludedTests(FilterTestCase):
    cases = fixture("excluded.json", "filters")

    async def test_cases(self):
        for case in self.cases["cases"]:
            async def run():
                _, body = await self.get(f"/api/lm/{case['path']}?{qs(case['query'])}")
                answer = case["answer"]
                self.assertEqual([item["file_name"] for item in body["items"]], answer["file_names"], case)
                self.assertNotIn("sections", body)
                for key in ("total", "page", "page_size", "total_pages"):
                    self.assertEqual(body[key], answer[key], (key, case))
                for item in body["items"]:
                    self.assertIs(item["exclude"], True)
                    self.assertTrue({"file_path", "preview_url", "usage_count", "version_count", "sub_type", "civitai"} <= set(item))
            await self.with_settings(case, run)

    async def test_errors(self):
        for case in self.cases["errors"]:
            response, body = await self.get(f"/api/lm/{case['path']}?{qs(case['query'])}")
            self.assertEqual((response.status, body["code"]), (case["status"], case["code"]), case)


class PresenceTests(FilterTestCase):
    cases = fixture("presence.json", "filters")

    async def test_check_models_exist(self):
        for case in self.cases["check_models_exist"]:
            async def run():
                response, body = await self.get(f"/api/lm/check-models-exist?{qs(case['query'])}", headers={"Sec-Fetch-Site": "cross-site", "Origin": "chrome-extension://abc"})
                self.assertEqual((response.status, body), (200, {"success": True, "results": case["results"]}), case)
            await self.with_settings(case, run)
        for case in self.cases["check_models_exist_errors"]:
            response, body = await self.get(f"/api/lm/check-models-exist?{qs(case['query'])}")
            self.assertEqual((response.status, body["code"]), (400, "invalid_parameter"), case["query"])
        ids = ",".join(str(number) for number in range(1, 501))
        self.assertEqual((await self.get(f"/api/lm/check-models-exist?modelIds={ids}"))[0].status, 200)

    async def test_list_of_a_model_and_active_filters(self):
        for case in self.cases["list_of_model"]:
            names, total = await self.names(case["library"], case["query"])
            self.assertEqual((names, total), (case["file_names"], len(case["file_names"])), case)
        # Supersedes the null: the Quick Pick reads an object.
        self.assertEqual((await self.get("/api/lm/loras/active-filters"))[1], {"success": True, "filters": {}})


class ToolListTests(FilterTestCase):
    cases = fixture("tools_lists.json", "filters")

    async def test_lists(self):
        for kind, key, name in (("find_duplicates", "duplicates", "hash"), ("find_filename_conflicts", "conflicts", "filename")):
            for case in self.cases[kind]:
                async def run():
                    _, body = await self.get(f"/api/lm/{case['path']}")
                    expected = expand(case[key], self.root)
                    self.assertEqual(body["count"], case["count"], case)
                    self.assertEqual([(group[name], [model["file_path"] for model in group["models"]]) for group in body[key]],
                                     [(group[name], group["file_paths"]) for group in expected], case)
                    for group in body[key]:
                        for model in group["models"]:
                            self.assertIn("preview_url", model)
                await self.with_settings(case, run)


class PayloadTests(FilterTestCase):
    cases = fixture("ui_test_payloads.json", "filters")

    async def test_asserted_urls_answer(self):
        for entry in self.cases["requests_asserted"]:
            for url in entry["urls"]:
                url = url.removeprefix("/comfy")
                response, body = await self.get(url)
                self.assertEqual((response.status, body.get("success")), (200, True), url)
                self.assertEqual((await self.get(url.replace("/api/lm/", "/lm/", 1)))[0].status, 200)

    async def test_payload_keys_and_types(self):
        for entry in self.cases["payloads"]:
            if not entry["endpoint"].startswith("{prefix}/facets"):
                continue
            _, body = await self.get("/api/lm/loras/facets")
            self.assertEqual(set(entry["answer"]) - set(body), set(), entry)


class FollowTheDiskAndSettingsTests(FilterTestCase):
    async def snapshot(self):
        return [(await self.get(f"/api/lm/loras/{path}"))[1] for path in ("facets", "base-models", "top-tags")]

    async def test_counts_follow_the_disk(self):
        before = await self.snapshot()
        (self.models / "loras" / "styles" / "new.safetensors").write_bytes(b"1234")
        (self.models / "loras" / "styles" / "new.metadata.json").write_text(json.dumps({"base_model": "Pony", "tags": ["style", "fresh"]}), encoding="utf-8")
        await self.get("/api/lm/loras/scan")
        facets, bases, tags = await self.snapshot()
        self.assertEqual(facets["facets"]["folder"]["styles"]["direct"], 3)
        self.assertEqual(next(entry["count"] for entry in bases["base_models"] if entry["name"] == "Pony"), 3)
        self.assertIn("fresh", [entry["tag"] for entry in tags["tags"]])
        (self.models / "loras" / "styles" / "new.safetensors").unlink()
        (self.models / "loras" / "styles" / "new.metadata.json").unlink()
        await self.get("/api/lm/loras/scan")
        self.assertEqual(await self.snapshot(), before)

    async def test_counts_follow_the_settings_without_a_scan(self):
        async def illustrious():
            return next(e["count"] for e in (await self.get("/api/lm/loras/base-models"))[1]["base_models"] if e["name"] == "Illustrious")
        self.assertEqual(await illustrious(), 4)
        await self.call("POST", "/api/lm/settings", json={"show_only_sfw": True})
        self.assertEqual(await illustrious(), 3)
        await self.call("POST", "/api/lm/settings", json={"show_only_sfw": False})
        before = (await self.get("/api/lm/loras/facets?facet=letter"))[1]["facets"]["letter"]
        self.assertEqual((before["E"], before["D"]), (1, 1))
        await self.call("POST", "/api/lm/settings", json={"model_name_display": "file_name"})
        after = (await self.get("/api/lm/loras/facets?facet=letter"))[1]["facets"]["letter"]
        self.assertEqual((after["E"], after["D"]), (0, 2))

    async def test_a_disabled_library_answers_empty(self):
        await self.call("POST", "/api/lm/settings", json={"enable_other_models": False})
        for path in ("facets", "base-models", "top-tags", "model-types", "search-tags", "excluded", "find-duplicates", "find-filename-conflicts", "list"):
            response, body = await self.get(f"/api/lm/other/{path}")
            self.assertEqual(response.status, 200, path)
            self.assertFalse(any(body.get(key) for key in ("items", "base_models", "tags", "model_types", "duplicates", "conflicts", "total")), path)
        results = (await self.get("/api/lm/check-models-exist?modelIds=80"))[1]["results"]
        self.assertEqual(results[0]["versions"], [])

    async def test_nothing_is_written(self):
        def snapshot():
            return sorted((str(p.relative_to(self.models)), p.stat().st_size, p.stat().st_mtime_ns) for p in self.models.rglob("*"))
        before = snapshot()
        for path in ("loras/facets", "loras/base-models", "loras/top-tags", "loras/excluded", "loras/find-duplicates", "check-models-exist?modelIds=10", "priority-tags"):
            await self.get(f"/api/lm/{path}")
        self.assertEqual(snapshot(), before)

    async def test_both_prefixes_and_a_dropped_client(self):
        self.assertEqual((await self.get("/lm/loras/facets"))[0].status, 200)
        task = asyncio.create_task(self.client.get("/api/lm/loras/facets"))
        await asyncio.sleep(0)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        self.assertEqual((await self.get("/api/lm/loras/facets"))[0].status, 200)

    async def test_switched_off_file_libraries_answer_like_empty_ones(self):
        # Workflows and wildcards serve these routes; switched off (the default) they list nothing.
        self.assertEqual((await self.get("/api/lm/workflows/facets"))[1]["total"], 0)
        self.assertEqual((await self.get("/api/lm/wildcards/base-models"))[1]["base_models"], [])


class MigrationTests(FilterTestCase):
    async def test_an_older_database_is_upgraded_and_rebuilt_in_the_background(self):
        db = self.tmp / "user" / "moobox" / "manager.db"
        before = (await self.get("/api/lm/loras/list?page_size=50"))[1]
        await self.service.close()
        await self.client.close()
        connection = sqlite3.connect(db)
        for index in ("models_sha", "models_stem", "models_civ_any", "models_listed"):
            connection.execute(f"DROP INDEX {index}")
        connection.execute("UPDATE models SET base_lower = ' ' || base_lower, s_tags = 'broken'")
        connection.execute("PRAGMA user_version = 1")
        connection.commit()
        connection.close()
        await self.start()
        await self.get("/api/lm/init-status")
        await self.wait_idle("loras")
        self.assertEqual((await self.get("/api/lm/loras/list?page_size=50"))[1], before)
        connection = sqlite3.connect(db)
        self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 5)
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM sqlite_master WHERE name IN ('models_sha','models_stem','models_civ_any','models_listed')").fetchone()[0], 4)
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM models WHERE s_tags = 'broken'").fetchone()[0], 0)
        connection.close()
        bases = (await self.get("/api/lm/loras/base-models"))[1]["base_models"]
        self.assertEqual(next(e["count"] for e in bases if e["name"] == "Illustrious"), 4)


if __name__ == "__main__":
    unittest.main()
