"""The usage collector and the seven statistics answers."""
import json
import sqlite3
import unittest
from datetime import datetime, timedelta

from examples_support import ExamplesCase, fixture, local_epoch

USAGE = fixture("usage_cases.json")
STATS = fixture("stats_cases.json")
LEGACY = fixture("legacy_usage_file.json")["sample"]


def named(value, items):
    """The statistics fixture with `<alpha>` and the like replaced by their item objects."""
    if isinstance(value, str) and value.startswith("<") and value[1:-1] in items:
        return dict(items[value[1:-1]])
    if isinstance(value, list):
        return [named(item, items) for item in value]
    if isinstance(value, dict):
        return {key: named(item, items) for key, item in value.items()}
    return value


class UsageCase(ExamplesCase):
    async def record(self, case):
        if "now" in case:
            self.now = local_epoch(case["now"])
        if "text" in case:
            return await self.call("POST", "/api/lm/usage/record", data=case["text"], headers={"Content-Type": "text/plain"})
        return await self.call("POST", "/api/lm/usage/record", json=case["json"])

    async def run_all(self):
        for case in USAGE["runs"]:
            response, body = await self.record(case)
            self.assertEqual(response.status, case["status"], case["name"])
            self.check(case["body"], body, exact=case.get("exact", False))

    async def overview(self):
        return (await self.call("GET", "/api/lm/stats/collection-overview"))[1]["data"]

    def counts(self):
        connection = self.db()
        try:
            return [connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in ("usage", "usage_days", "usage_runs", "usage_pending")]
        finally:
            connection.close()


class Runs(UsageCase):
    async def test_runs_in_order_and_their_effect(self):
        await self.run_all()
        after = USAGE["after_runs"]
        self.assertEqual((await self.overview())["total_generations"], after["run_counter"])
        for name, expected in after["list_items"].items():
            library = "checkpoints" if name in ("realism", "flux_dev") else "embeddings" if name == "neg" else "loras"
            response, body = await self.call("GET", f"/api/lm/{library}/list?search={name}&page_size=60" if name not in ("hidden",) else "/api/lm/loras/excluded")
            items = body["items"] if "items" in body else body["models"]
            item = next(item for item in items if item["file_name"] == (name if name != "hidden" else "hidden"))
            self.assertEqual({"usage_count": item["usage_count"], "last_used_at": item["last_used_at"]}, expected, name)
        connection = self.db()
        for library, hashes in after["day_counts"].items():
            if library == "_note":
                continue
            for sha, days in hashes.items():
                sha = self.sub(sha)
                rows = dict(connection.execute("SELECT day, count FROM usage_days WHERE library = ? AND sha256 = ?", (library, sha)).fetchall())
                self.assertEqual(rows, days, (library, sha))
        connection.close()
        for query in after["list_queries"]:
            response, body = await self.call("GET", query["path"])
            if "file_names" in query:
                self.assertEqual([item["file_name"] for item in body["items"]], query["file_names"], query["path"])
            else:
                self.assertEqual(body["facets"]["health"]["never_used"] if "facets" in body else body, query["health.never_used"])

    async def test_duplicate_changes_nothing(self):
        await self.record(USAGE["runs"][3])
        before = self.counts()
        response, body = await self.record(USAGE["runs"][4])
        self.assertTrue(body["duplicate"])
        self.assertEqual(self.counts(), before)

    async def test_errors_record_nothing(self):
        for case in USAGE["errors"]:
            case = dict(case)
            if case["name"] == "run_id_too_long":
                case["json"] = {"run_id": "a" * 129}
            if case["name"] == "too_many_names":
                case["json"] = {"run_id": "e3", "loras": ["alpha"] * 257}
            response, body = await self.record(case)
            self.assertEqual(response.status, case["status"], case["name"])
            self.assertEqual(body["code"], case["code"], case["name"])
        self.assertEqual(self.counts(), [0, 0, 0, 0])
        self.assertEqual((await self.overview())["total_generations"], 0)
        response, body = await self.call("POST", "/api/lm/usage/record", json={"run_id": "e2", "loras": ["alpha.safetensors"]})
        self.assertTrue(body["recorded"])

    async def test_cross_site_post_is_blocked(self):
        response, body = await self.call("POST", "/api/lm/usage/record", json={"run_id": "x"}, headers={"X-LM-Client": "", "Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"})
        self.assertEqual(response.status, 403)
        self.assertEqual(body["code"], "csrf_blocked")
        self.assertEqual(self.counts(), [0, 0, 0, 0])

    async def test_no_get_alias(self):
        response, _ = await self.call("GET", "/api/lm/usage/record")
        self.assertIn(response.status, (404, 405))

    async def test_other_cases(self):
        for case in USAGE["other_cases"]:
            if case.get("with"):
                continue
            runs = (await self.overview())["total_generations"]
            response, body = await self.record(case)
            self.assertEqual(response.status, case["status"], case["name"])
            self.check(case["body"], body)
            if case["name"] == "excluded_model_is_counted":
                response, body = await self.call("GET", "/api/lm/loras/excluded")
                self.assertEqual(next(item for item in body["items"] if item["file_name"] == "hidden")["usage_count"], 1)
            if "run_counter_delta" in case:
                self.assertEqual((await self.overview())["total_generations"] - runs, case["run_counter_delta"])

    async def test_retention(self):
        first, second = USAGE["retention"]["steps"]
        await self.record({"now": first["now"], "json": first["json"]})
        connection = self.db()
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM usage_days WHERE day = '2025-10-01'").fetchone()[0], 1)
        connection.close()
        await self.record({"now": second["now"], "json": second["json"]})
        connection = self.db()
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM usage_days WHERE day = '2025-10-01'").fetchone()[0], 0)
        connection.close()
        response, body = await self.call("GET", "/api/lm/loras/list?search=alpha")
        item = next(item for item in body["items"] if item["file_name"] == "alpha")
        self.assertEqual((item["usage_count"], item["last_used_at"]), (1, "2025-10-01"))
        self.assertEqual((await self.overview())["total_generations"], 2)

    async def test_run_ids_are_remembered_up_to_a_thousand(self):
        connection = self.db()
        connection.executemany("INSERT INTO usage_runs (run_id, at) VALUES (?, 0)", [(f"id{i}",) for i in range(1, 1001)])
        connection.commit()
        connection.close()
        response, body = await self.call("POST", "/api/lm/usage/record", json={"run_id": "id1001"})
        self.assertTrue(body["recorded"])
        response, body = await self.call("POST", "/api/lm/usage/record", json={"run_id": "id1"})
        self.assertTrue(body["recorded"], "the first id was forgotten")
        response, body = await self.call("POST", "/api/lm/usage/record", json={"run_id": "id3"})
        self.assertTrue(body["duplicate"])


class Duplicate(UsageCase):
    optional = ("duplicate",)

    async def test_two_files_one_hash_count_once(self):
        case = next(case for case in USAGE["other_cases"] if case["name"] == "two_files_one_hash_count_once")
        response, body = await self.record(case)
        self.check(case["body"], body)
        response, body = await self.call("GET", "/api/lm/loras/list?page_size=60")
        for name, expected in case["list_items"].items():
            self.assertEqual(next(item for item in body["items"] if item["file_name"] == name)["usage_count"], expected["usage_count"], name)


class Pending(UsageCase):
    async def test_pending_is_folded_when_the_hash_arrives(self):
        await self.run_all()
        spy = []
        original = self.context.detail.open_file
        self.context.detail.open_file = lambda path: (spy.append(path), original(path))[1]
        connection = self.db()
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM usage_pending").fetchone()[0], 1)
        connection.close()
        self.assertEqual(spy, [], "U1 read no model file")
        response, body = await self.call("POST", "/api/lm/loras/calculate-hash", json={"file_path": f"{self.L}/nohash.safetensors"})
        self.assertEqual(response.status, 200, body)
        response, body = await self.call("GET", "/api/lm/loras/list?search=nohash")
        item = next(item for item in body["items"] if item["file_name"] == "nohash")
        self.assertEqual((item["usage_count"], item["last_used_at"]), (1, "2026-11-30"))
        overview = await self.overview()
        self.assertEqual(overview["unused_loras"], USAGE["pending_fold"]["collection_overview"]["unused_loras"])
        response, body = await self.call("GET", "/api/lm/stats/usage-analytics")
        self.assertEqual(body["data"]["usage_timeline"][-1], USAGE["pending_fold"]["usage_timeline_last"])


class Schema(UsageCase):
    async def test_rebuild_keeps_usage_and_failures(self):
        await self.run_all()
        connection = self.db()
        connection.execute("INSERT INTO example_failures (sha256, idx, url, reason, at) VALUES (?, 1, 'https://x.test/a.jpeg', 'HTTP 404', 1)", ("a" * 64,))
        connection.commit()
        before = self.counts()
        connection.execute("PRAGMA user_version = 99")
        connection.commit()
        connection.close()
        self.context.library.database.init()
        self.assertEqual(self.counts(), before)
        connection = self.db()
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM example_failures").fetchone()[0], 1)
        self.assertEqual(int(connection.execute("SELECT value FROM kv WHERE key = 'usage_runs'").fetchone()[0]), 5)
        connection.close()


class Statistics(UsageCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await self.run_all()
        self.now = local_epoch("2026-11-30T12:00:00")

    async def get(self, name, query=""):
        return await self.call("GET", f"/api/lm/stats/{name}" + (f"?{query}" if query else ""))

    def verify(self, name, case, body, items=None):
        expected = named(case["body"], items or STATS["items"]) if "body" in case else {}
        self.check(expected, body, exact=case.get("exact", False))
        if "timeline" in case:
            timeline, data = case["timeline"], body["data"]["usage_timeline"]
            self.assertEqual(len(data), timeline["length"])
            self.assertEqual((data[0]["date"], data[-1]["date"]), (timeline["first"], timeline["last"]))
            nonzero = {entry["date"]: entry for entry in timeline["nonzero"]}
            day = datetime.strptime(timeline["first"], "%Y-%m-%d")
            for entry in data:
                self.assertEqual(entry, nonzero.get(entry["date"], {"date": entry["date"], "lora_usage": 0, "checkpoint_usage": 0, "embedding_usage": 0, "total_usage": 0}), entry["date"])
                self.assertEqual(entry["date"], day.strftime("%Y-%m-%d"))
                day += timedelta(days=1)

    async def test_default_answers(self):
        for name, case in STATS["default"].items():
            if name == "model-usage-list":
                for item in case:
                    response, body = await self.get(name, item["query"])
                    if "status" in item:
                        self.assertEqual((response.status, body["code"]), (item["status"], item["code"]), item["query"])
                        continue
                    self.assertEqual(response.status, 200, item["query"])
                    self.verify(name, item, body)
                continue
            response, body = await self.get(name)
            self.assertEqual(response.status, 200, name)
            self.verify(name, case, body)

    async def test_storage_order_and_insights(self):
        response, body = await self.get("storage-analytics")
        self.assertEqual([entry["name"] for entry in body["data"]["loras"]], ["Beta LoCon", "gamma", "Alpha Style", "Mature Mix", "No Hash"])

    async def test_show_only_sfw(self):
        await self.call("POST", "/api/lm/settings", json={"show_only_sfw": True})
        for name, case in STATS["sfw"].items():
            if name == "_note":
                continue
            if name == "model-usage-list":
                for item in case:
                    response, body = await self.get(name, item["query"])
                    self.check(named(item["body"], STATS["items"]), body)
                continue
            response, body = await self.get(name)
            if name == "storage-analytics":
                self.assertEqual([entry["name"] for entry in body["data"]["loras"]], case["loras_names"])
                continue
            self.check(named(case["body"], STATS["items"]), body, exact=case.get("exact", False))

    async def test_insight_rules(self):
        from manager.core.stats import insights
        for case in STATS["insight_rules"]["cases"]:
            self.assertEqual(insights(case["overview"]), case["insights"], case["overview"])

    async def test_reads_write_nothing(self):
        before = self.counts()
        for _ in range(20):
            for name in ("collection-overview", "usage-analytics", "model-usage-list?type=lora", "base-model-distribution", "tag-analytics", "storage-analytics", "insights"):
                response, _ = await self.call("GET", f"/api/lm/stats/{name}")
                self.assertEqual(response.status, 200)
        self.assertEqual(self.counts(), before)


class Empty(UsageCase):
    async def asyncSetUp(self):
        self.root_setting = False
        await super().asyncSetUp()

    async def test_nothing_scanned(self):
        # the setUp scanned: wipe the cache like a fresh database
        connection = self.db()
        connection.execute("DELETE FROM tags")
        connection.execute("DELETE FROM models")
        connection.commit()
        connection.close()
        for name, case in STATS["empty"].items():
            if name == "model-usage-list":
                for item in case:
                    response, body = await self.call("GET", f"/api/lm/stats/{name}?{item['query']}")
                    self.check(item["body"], body, exact=item.get("exact", False))
                continue
            response, body = await self.call("GET", f"/api/lm/stats/{name}")
            self.check(case["body"], body, exact=case.get("exact", False))
            if "timeline" in case:
                self.assertEqual(len(body["data"]["usage_timeline"]), 30)


class Importer(unittest.TestCase):
    def test_import_of_the_earlier_file(self):
        from manager.core.db import Database, STATIC_TABLES
        from manager.core.usage import import_legacy
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        connection.executescript(STATIC_TABLES)
        answer = import_legacy(connection, LEGACY)
        self.assertTrue(answer["imported"])
        for library in ("loras", "checkpoints", "embeddings"):
            for sha, entry in (LEGACY.get(library) or {}).items():
                row = connection.execute("SELECT count, last_used FROM usage WHERE library = ? AND sha256 = ?", (library, sha)).fetchone()
                self.assertEqual((row["count"], row["last_used"]), (entry["total"], max(entry["history"]) if entry["history"] else None))
                days = dict(connection.execute("SELECT day, count FROM usage_days WHERE library = ? AND sha256 = ?", (library, sha)).fetchall())
                self.assertEqual(days, entry["history"])
        self.assertEqual(int(connection.execute("SELECT value FROM kv WHERE key = 'usage_runs'").fetchone()[0]), LEGACY["total_executions"])
        sent = connection.execute("SELECT last_sent FROM usage WHERE library = 'loras' AND sha256 = ?", ("a" * 64,)).fetchone()[0]
        self.assertEqual(sent, 1796040000)
        self.assertEqual(import_legacy(connection, LEGACY)["imported"], False)
        self.assertEqual(int(connection.execute("SELECT value FROM kv WHERE key = 'usage_runs'").fetchone()[0]), LEGACY["total_executions"])


if __name__ == "__main__":
    unittest.main()
