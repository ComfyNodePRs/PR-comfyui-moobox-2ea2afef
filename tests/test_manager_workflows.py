"""The workflows library on the tree of tree.json (workflow_cases.json): scan, list, the routes, K2 and the
write-back helper that K4 uses."""
import asyncio
import json
import os
import unittest
from pathlib import Path

from filelibs_support import DOCUMENTS, FileLibraryCase, fixture

CASES = fixture("workflow_cases.json", "bridge")
SUBGRAPH_NODE = {"id": 5, "type": "VAELoader", "pos": [0, 600], "size": [300, 60], "flags": {}, "order": 4, "mode": 0, "inputs": [], "outputs": [], "properties": {}, "widgets_values": ["ae.safetensors"]}


def portrait(**extra) -> dict:
    document = json.loads(json.dumps(DOCUMENTS["portrait"]))
    document.update(extra)
    return document


def portrait_plus_vae(**extra) -> dict:
    document = portrait(**extra)
    document["last_node_id"] = 5
    document["nodes"].append(dict(SUBGRAPH_NODE))
    return document


class WorkflowList(FileLibraryCase):
    async def test_scan_lists_ui_and_api_files_with_their_facts(self):
        _, body = await self.get("workflows/list?page_size=100")
        self.assertEqual(body["total"], 5)
        self.contains(CASES["items"]["list"], body["items"], "list")
        for item in body["items"]:
            for key in ("file_path", "preview_url", "usage_count", "last_used_at", "last_sent_at", "favorite", "sha256"):
                self.assertIn(key, item)
            self.assertEqual(item["sha256"], self.sha(item["file_path"]))
        self.assertTrue(next(item for item in body["items"] if item["file_name"] == "portrait")["preview_url"])
        self.assertEqual([item["preview_url"] for item in body["items"] if item["file_name"] != "portrait"], [""] * 4)

    async def test_generic_routes(self):
        for case in CASES["generic_routes"]:
            if case.get("before_first_scan"):
                continue
            response, body = await self.request(case["request"])
            label = json.dumps(case["request"])
            self.assertEqual(response.status, case.get("status", 200), f"{label}: {body}")
            if "body_exact" in case:
                self.contains(case["body_exact"], body, label, exact=True)
            elif "body" in case and "facets" not in label:
                self.contains(case["body"], body, label)
            elif "body" in case:
                expected = case["body"]
                self.assertEqual(body["total"], expected["total"])
                self.contains(expected["folder"], body["facets"]["folder"], label)
                self.contains(expected["health"], body["facets"]["health"], label)
            if "then" in case and "delete" in label:
                self.assertFalse(any(Path(self.W, name).exists() for name in ("portrait.json", "portrait.metadata.json", "portrait.png")))
                self.assertEqual((await self.get("workflows/list"))[1]["total"], 4)
            if "then" in case and "move_model" in label:
                self.contains({"folder": "sub"}, await self.item("workflows", "{W}/sub/nosource.json"))

    async def test_scan_runs_by_prefix_and_guards(self):
        response, body = await self.call("GET", "/api/lm/workflows/scan", headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site", "X-LM-Client": ""})
        self.assertEqual(response.status, 403)
        response, body = await self.get("workflows/scan?full_rebuild=true")
        self.assertEqual((response.status, body["status"]), (200, "success"))

    async def test_a_file_that_stops_being_a_workflow_leaves_the_list(self):
        Path(self.W, "nofile.json").write_text('{"hello": 1}', encoding="utf-8")
        await self.get("workflows/scan")
        self.assertEqual([item["file_name"] for item in await self.items("workflows")], ["api_flow", "nosource", "portrait", "zipflow"])


class FirstRunInfo(FileLibraryCase):
    scan = False

    async def test_both_libraries_are_counted_before_the_first_scan(self):
        case = next(case for case in CASES["generic_routes"] if case.get("before_first_scan"))
        _, body = await self.request(case["request"])
        self.contains(case["body"], body, "first-run-info")
        self.assertEqual((await self.get("init-status?page=workflows"))[1]["status"], "awaiting_first_scan")


class Disabled(FileLibraryCase):
    settings = {"enable_workflows": False, "enable_wildcards": True}

    async def test_a_disabled_library_answers_like_an_empty_one(self):
        for case in CASES["disabled"]["cases"]:
            response, body = await self.request(case["request"])
            label = json.dumps(case["request"])
            if "send-to-comfy" in label or "update-from-comfy" in label:
                continue  # K1 and K4 belong to the bridge pass
            self.assertEqual(response.status, case.get("status", 200), f"{label}: {body}")
            self.contains(case.get("body_exact", case.get("body")), body, label, exact="body_exact" in case)
        self.assertEqual((await self.get("init-status?page=workflows"))[1]["status"], "complete")
        self.assertEqual((await self.get("workflows/facets"))[1]["total"], 0)


class NoFolder(FileLibraryCase):
    settings = {"enable_workflows": True, "enable_wildcards": True, "workflow_path": ""}

    async def test_no_folder_lists_nothing(self):
        for case in CASES["no_folder"]["cases"]:
            response, body = await self.request(case["request"])
            self.contains(case.get("body_exact", case.get("body")), body, json.dumps(case["request"]), exact="body_exact" in case)


class Content(FileLibraryCase):
    async def test_k2_returns_the_document_unchanged_and_opens_only_cached_items(self):
        Path(self.T, "outside.json").write_text(json.dumps(DOCUMENTS["small"]), encoding="utf-8")
        for case in CASES["content"]:
            setup = case.get("setup", "")
            if "deleted {W}/nosource.json" in setup:
                os.remove(f"{self.W}/nosource.json")
            if "overwrote {W}/nofile.json" in setup:
                Path(self.W, "nofile.json").write_text('{"hello": 1}', encoding="utf-8")
            response, body = await self.request(case["request"])
            label = json.dumps(case["request"])
            self.assertEqual(response.status, case.get("status", 200), f"{label}: {body}")
            expected = case.get("body_exact", case.get("body"))
            if isinstance(expected, dict) and isinstance(expected.get("workflow"), str):
                self.assertEqual(body["workflow"], DOCUMENTS[expected["workflow"].split(".", 1)[1]])
                self.assertEqual(set(body), {"success", "workflow"})
            elif expected is not None:
                self.contains(expected, body, label, exact="body_exact" in case)

    async def test_k2_is_a_plain_get(self):
        response, _ = await self.call("GET", f"/api/lm/workflows/content?file_path={self.W}/portrait.json", headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site", "X-LM-Client": ""})
        self.assertEqual(response.status, 200)
        response, body = await self.call("POST", f"/api/lm/workflows/content?file_path={self.W}/portrait.json")
        self.assertEqual(response.status, 405)


class WriteBack(FileLibraryCase):
    """The library side of K4: WorkflowService.update_from_document and claim."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.service = self.context.workflows
        self.item_row = await self.service.resolve(f"{self.W}/portrait.json")

    async def test_a_changed_graph_replaces_the_file_and_updates_the_item(self):
        sidecar, preview = Path(self.W, "portrait.metadata.json").read_bytes(), Path(self.W, "portrait.png").read_bytes()
        marked = portrait_plus_vae(extra={"ds": {"scale": 0.5, "offset": [10, 20]}, "moobox_lm": {"file_path": f"{self.W}/portrait.json", "sha256": "c" * 64, "dirty": True}})
        sha = await self.service.update_from_document(self.item_row, marked)
        self.assertEqual(sha, self.sha(f"{self.W}/portrait.json"))
        self.assertEqual(json.loads(Path(self.W, "portrait.json").read_text(encoding="utf-8")), portrait_plus_vae(extra={"ds": {"scale": 0.5, "offset": [10, 20]}}))
        self.assertEqual((Path(self.W, "portrait.metadata.json").read_bytes(), Path(self.W, "portrait.png").read_bytes()), (sidecar, preview))
        self.assertEqual([name for name in os.listdir(self.W) if name.startswith(".")], [])
        case = next(case for case in CASES["update_from_comfy"] if "list_item" in case)
        self.contains(case["list_item"], await self.item("workflows", "{W}/portrait.json"), "list item")
        self.assertEqual((await self.item("workflows", "{W}/portrait.json"))["sha256"], sha)
        self.assertEqual((await self.service.read(self.item_row))["sha256"], sha)

    async def test_view_state_and_marker_are_no_change(self):
        before = Path(self.W, "portrait.json").read_bytes()
        moved = portrait(extra={"ds": {"scale": 0.5, "offset": [10, 20]}, "moobox_lm": {"file_path": "x", "sha256": "c" * 64, "dirty": True}})
        with self.assertRaises(Exception) as caught:
            await self.service.update_from_document(self.item_row, moved)
        self.assertEqual((caught.exception.status, str(caught.exception), caught.exception.code, bool(caught.exception.extra["message"])), (400, "no_changes", "no_changes", True))
        self.assertEqual(Path(self.W, "portrait.json").read_bytes(), before)

    async def test_another_key_of_extra_counts_as_a_change(self):
        await self.service.update_from_document(self.item_row, portrait(extra={"ds": {"scale": 1, "offset": [0, 0]}, "note": "kept"}))
        self.assertEqual(json.loads(Path(self.W, "portrait.json").read_text(encoding="utf-8"))["extra"]["note"], "kept")

    async def test_an_api_graph_is_refused(self):
        with self.assertRaises(Exception) as caught:
            await self.service.update_from_document(self.item_row, DOCUMENTS["api_flow"])
        self.assertEqual((caught.exception.status, caught.exception.code), (400, "invalid_parameter"))

    async def test_a_second_writer_of_the_file_is_busy(self):
        with self.service.claim(self.item_row) as key:
            with self.assertRaises(Exception) as caught:
                await self.service.update_from_document(self.item_row, portrait_plus_vae())
            self.assertEqual((caught.exception.status, caught.exception.code), (409, "busy"))
            response, body = await self.post("workflows/restore", {"file_path": "{W}/portrait.json"})
            self.assertEqual((response.status, body["code"]), (409, "busy"))
            await self.service.update_from_document(self.item_row, portrait_plus_vae(), key)
        self.assertEqual(self.service.writing, set())

    async def test_resolve_errors(self):
        for value, code, status in ((f"{self.W}/notes.json", "not_a_workflow", 404), (f"{self.W}\\PORTRAIT.json" if os.name == "nt" else f"{self.W}\\portrait.json", None, None), ("", "invalid_parameter", 400)):
            try:
                row = await self.service.resolve(value)
                self.assertIsNone(code)
                self.assertEqual(row["file_path"], f"{self.W}/portrait.json")
            except Exception as error:
                self.assertEqual((error.code, error.status), (code, status))
        os.remove(f"{self.W}/portrait.json")
        with self.assertRaises(Exception) as caught:
            await self.service.read(self.item_row)
        self.assertEqual(caught.exception.code, "not_a_workflow")
        await self.post("settings", {"enable_workflows": False})
        with self.assertRaises(Exception) as caught:
            await self.service.resolve(f"{self.W}/sub/api_flow.json")
        self.assertEqual((str(caught.exception), caught.exception.code, caught.exception.status), ("Workflow management is disabled", "disabled", 400))


if __name__ == "__main__":
    unittest.main()
