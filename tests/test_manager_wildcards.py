"""The wildcards library on the tree of tree.json (wildcard_cases.json): scan, keys, activation, entries, the active set,
file operations and the storage rules of the packs."""
import json
import sqlite3
import unittest
from pathlib import Path

from filelibs_support import FileLibraryCase, fixture
from manager.core.wildcardpack import effective_key, parse_pack, reference_problem

CASES = fixture("wildcard_cases.json", "bridge")
PAYLOADS = fixture("ui_test_payloads.json", "bridge")


class Keys(unittest.TestCase):
    def test_effective_key_matches_the_ui_helper(self):
        helper = next(entry for entry in PAYLOADS["helpers_pinned"] if entry["function"].startswith("effectiveWildcardKey"))
        for key, namespace, alias, expected in helper["cases"]:
            self.assertEqual(effective_key(key, namespace, alias), expected)

    def test_reference_problems(self):
        self.assertEqual([reference_problem(key) for key in ("bad__key", "_lead", "a+b", "a b-c.d/e_f", "")],
                         ["contains __", "does not start and end with a letter or digit", "has characters outside letters, digits, space, _ - . /", None,
                          "does not start and end with a letter or digit"])

    def test_pack_limits(self):
        import io
        import zipfile
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("../up.txt", "x")
            archive.writestr("ok.txt", "a\n﻿b\n")
            archive.writestr("raw.txt", b"good\n\xff\n")
            archive.writestr("deep.yaml", "a: [[1], b]\n")
        pack = parse_pack("p.zip", buffer.getvalue())
        self.assertEqual(pack.unsupported, ["../up.txt"])
        self.assertEqual([(source.key, source.values) for source in pack.sources], [("ok", ["a", "﻿b"]), ("raw", ["good", "�"]), ("a", ["b"])])
        self.assertEqual(len(pack.errors), 2)
        self.assertEqual(parse_pack("x.txt", "﻿one\n".encode()).sources[0].values, ["one"])


class WildcardList(FileLibraryCase):
    async def test_scan_parses_every_pack(self):
        _, body = await self.get("wildcards/list?page_size=100")
        self.assertEqual(body["total"], 6)
        expected = CASES["items"]["list"]
        self.contains(expected, body["items"], "list")
        for want, item in zip(expected, body["items"]):
            self.assertEqual(item["entries"], want["entries"], item["file_path"])
            self.assertEqual((item["active"], item["activation_namespace"], item["activation_aliases"], item["base_model"]), (False, "", {}, ""))
            self.assertEqual(item["sha256"], self.sha(item["file_path"]))
        self.assertEqual(len(body["items"][3]["errors"]), 1)

    async def test_generic_routes(self):
        for case in CASES["generic_routes"]:
            if "settings" in case["request"]:
                await self.post("settings", case["request"]["settings"])
            response, body = await self.request(case["request"])
            label = json.dumps(case["request"])
            self.assertEqual(response.status, case.get("status", 200), f"{label}: {body}")
            if "body_exact" in case or "body" in case:
                self.contains(case.get("body_exact", case.get("body")), body, label, exact="body_exact" in case)
        self.assertEqual((await self.get("wildcards/active"))[1]["resources"], [])

    async def test_examples_of_the_endpoint_fixture(self):
        examples = fixture("endpoint_cases.json", "bridge")["examples"]
        for example in examples:
            if example["id"] not in ("C5", "C6", "K2"):
                continue
            response, body = await self.request(example["request"])
            self.assertEqual(response.status, example["status"])
            if example["id"] == "K2":
                self.assertEqual(body["workflow"]["1"]["class_type"], "CheckpointLoaderSimple")
            else:
                self.contains(example["body_exact"], body, example["id"], exact=True)


class Activation(FileLibraryCase):
    async def test_the_sequence(self):
        for step in CASES["sequence"]:
            name = step["name"]
            if "appends the line" in step.get("setup", ""):
                with open(f"{self.C}/Style/moods.yaml", "a", encoding="utf-8") as file:
                    file.write("colors: [teal]\n")
                response, _ = await self.get("wildcards/scan")
                self.assertEqual(response.status, 200)
            response, body = await self.request(step["request"])
            self.assertEqual(response.status, step.get("status", 200), f"{name}: {body}")
            if "body_exact" in step:
                self.contains(step["body_exact"], body, name, exact=True)
            elif "body" in step:
                self.contains(step["body"], body, name)
            if "body_exact_keys" in step:
                self.assertEqual(set(body), set(step["body_exact_keys"]))
            if name == "a key another active pack owns":
                self.assertFalse((await self.item("wildcards", "{C}/pack.zip"))["active"])
            if name == "moving an active pack keeps it active":
                _, active = await self.get("wildcards/active")
                paths = [item["file_path"] for item in active["resources"]]
                self.assertIn(f"{self.C}/Style/colors.txt", paths)
                self.assertNotIn(f"{self.C}/colors.txt", paths)
                self.assertTrue(Path(self.C, "Style", "colors.metadata.json").exists())
            if name == "deleting an active pack deactivates it":
                _, active = await self.get("wildcards/active")
                self.assertNotIn(f"{self.C}/Style/colors.txt", [item["file_path"] for item in active["resources"]])
                self.assertEqual(active["runtime_conflicts"], [])
                response, restored = await self.post("undo-delete", {"batch_id": body["batch_id"]})
                self.assertEqual(response.status, 200, restored)
                self.assertFalse((await self.item("wildcards", "{C}/Style/colors.txt"))["active"])

    async def test_invalid_requests(self):
        for case in CASES["activate_invalid"]:
            response, body = await self.request(case["request"])
            label = json.dumps(case["request"])
            self.assertEqual(response.status, case["status"], f"{label}: {body}")
            self.contains(case.get("body", {}), body, label)

    async def test_entries(self):
        for case in CASES["entries"]:
            response, body = await self.request(case["request"])
            label = json.dumps(case["request"])
            self.assertEqual(response.status, case.get("status", 200), f"{label}: {body}")
            if "body_exact" in case or "body" in case:
                self.contains(case.get("body_exact", case.get("body")), body, label, exact="body_exact" in case)

    async def test_cross_site_posts_are_refused(self):
        for path, body in (("activate", {"file_path": f"{self.C}/colors.txt"}), ("deactivate", {"file_path": f"{self.C}/colors.txt"}),
                           ("bulk-activate", {"file_paths": [f"{self.C}/colors.txt"]}), ("bulk-deactivate", {"file_paths": [f"{self.C}/colors.txt"]})):
            response, answer = await self.call("POST", f"/api/lm/wildcards/{path}", json=body, headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site", "X-LM-Client": ""})
            self.assertEqual((response.status, answer["code"]), (403, "csrf_blocked"), path)
            response, _ = await self.call("GET", f"/api/lm/wildcards/{path}")
            self.assertIn(response.status, (404, 405), path)
        self.assertFalse((await self.item("wildcards", "{C}/colors.txt"))["active"])

    async def test_activation_survives_a_full_scan_and_a_schema_rebuild(self):
        await self.post("wildcards/activate", {"file_path": "{C}/pack.zip", "namespace": "zoo", "aliases": {"animals/cat": "kitty"}})
        await self.get("wildcards/scan?full_rebuild=true")
        await self.wait_idle()
        self.contains({"active": True, "activation_aliases": {"animals/cat": "kitty"}}, await self.item("wildcards", "{C}/pack.zip"))
        connection = sqlite3.connect(self.context.library.database.path)
        connection.execute("PRAGMA user_version = 99")
        connection.commit()
        connection.close()
        self.context.library._loaded = False
        await self.context.library.ensure()
        self.assertEqual((await self.get("wildcards/list"))[1]["total"], 0)
        await self.get("wildcards/scan?full_rebuild=true")
        await self.wait_idle()
        item = await self.item("wildcards", "{C}/pack.zip")
        self.contains({"active": True, "activation_namespace": "zoo"}, item)
        self.assertIn({"key": "animals/cat", "effective_key": "zoo/kitty"}, [{"key": entry["key"], "effective_key": entry["effective_key"]} for entry in item["entries"]])
        _, entries = await self.get("wildcards/entries?file_path={C}/pack.zip&key=animals/cat")
        self.assertEqual(entries["key"], "zoo/kitty")

    async def test_the_active_table_and_revision(self):
        service = self.context.wildcards
        start = service.revision_sync()
        self.assertEqual(service.active_table_sync(), {})
        await self.post("wildcards/activate", {"file_path": "{C}/colors.txt"})
        await self.post("wildcards/activate", {"file_path": "{C}/Style/moods.yaml", "namespace": "", "aliases": {"count": "numbers"}})
        self.assertGreater(service.revision_sync(), start)
        self.assertEqual(service.active_table_sync(), {"colors": ["red", "2::blue", "green"], "moods/happy": ["cheerful", "__colors__ smile"], "moods/sad": ["gloomy"], "numbers": ["1", "2"]})
        settled = service.revision_sync()
        self.assertEqual(service.revision_sync(), settled)
        await self.post("wildcards/deactivate", {"file_path": "{C}/colors.txt"})
        self.assertNotIn("colors", service.active_table_sync())
        self.assertGreater(service.revision_sync(), settled)
        await self.post("settings", {"enable_wildcards": False})
        self.assertEqual(service.active_table_sync(), {})


if __name__ == "__main__":
    unittest.main()
