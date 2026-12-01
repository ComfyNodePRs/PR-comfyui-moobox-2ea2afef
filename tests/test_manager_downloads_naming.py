"""Layer A: every case of naming_cases.json (root, folder, file name, collisions, skips, space) and the version-status routes."""
import errno
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

from download_support import CONTENTS, DIGESTS, DownloadCase, NOW
from library_support import fixture
from manager.fakes import Reply
from wait_support import until

CASES = fixture("naming_cases.json", "downloads")["cases"]
ROWS = fixture("rows.json", "downloads")
SHA_A = DIGESTS["file_a"]
WINDOWS = sys.platform == "win32"


class Naming(DownloadCase):
    def sub(self, text):
        for key, value in (("{L2}", self.L2), ("{L}", self.L), ("{C}", self.C), ("{U}", self.U), ("{E}", self.E), ("{V}", self.V)):
            text = text.replace(key, value)
        return text

    def clone_embedding(self):
        body = json.loads(json.dumps(self.fake.exchanges["GET /model-versions/7002"]["body"]))
        body["id"], body["model"]["type"] = 7900, "TextualInversion"
        self.fake.exchanges["GET /model-versions/7900"] = {"request": {"method": "GET", "url": "https://civitai.com/api/v1/model-versions/7900"}, "status": 200, "body": body}
        self.fake.files.contents[(7900, 9003)] = CONTENTS["file_a"]
        return 7900

    def make_before(self, before):
        made = {}
        for path, description in before.items():
            target = Path(self.sub(path))
            target.parent.mkdir(parents=True, exist_ok=True)
            if description.startswith("listed model with sha256"):
                target.write_bytes(b"old content")
                target.with_suffix(".metadata.json").write_text(json.dumps({"sha256": SHA_A}), encoding="utf-8")
                made[target.with_suffix(".metadata.json")] = target.with_suffix(".metadata.json").read_bytes()
            elif description.startswith("listed model linked to civitai.id"):
                target.write_bytes(b"old content")
                target.with_suffix(".metadata.json").write_text(json.dumps({"civitai": {"id": 7005, "modelId": 7004}}), encoding="utf-8")
            else:
                target.write_bytes(b"other content")
            made[target] = target.read_bytes()
        return made

    async def replay(self, case):
        for key, value in (case.get("settings") or {}).items():
            if key == "download_path_templates":
                value = {"lora": "{base_model}/{first_tag}", "checkpoint": "{base_model}/{first_tag}", "embedding": "{base_model}/{first_tag}", "workflow": "", **value}
            await self.settings(**{key: json.loads(self.sub(json.dumps(value)))})
        if "V}" in json.dumps(case) or case["name"].endswith("other_root"):
            await self.settings(enable_other_models=True)
        for key, value in (case.get("roots") or {}).items():
            self.folders[key] = value
        made = self.make_before(case.get("before") or {})
        for pair in case.get("before_record") or []:
            self.dl.store.remember_version(*pair, NOW)
        if case.get("before"):
            await self.call("GET", "/api/lm/loras/scan?full_rebuild=true")
            await asyncio_idle(self)
        if "free_space" in case:
            self.free = case["free_space"]
        for older in case.get("queue_before") or []:
            self.dl.store.insert({"download_id": older["download_id"], "model_id": 7001, "version_id": older["model_version_id"], "model_name": "", "version_name": "", "thumbnail_url": "",
                                  "source": "civitai", "status": "paused", "priority": 0, "added_at": NOW - 100})
        row = dict(case["row"])
        if isinstance(row.get("model_version_id"), str):
            row["model_version_id"] = self.clone_embedding()
        query = {key: value for key, value in row.items() if key not in ("destination", "file_params")}
        if "file_params" in row:
            query["file_params"] = json.dumps(row["file_params"])
        if "destination" in row:
            destination = json.loads(self.sub(json.dumps(row["destination"])))
            query.update(model_root=destination["model_root"], relative_path=destination["relative_path"], use_default_paths=str(destination["use_default_paths"]).lower())
        answer = await self.add(**query)
        self.assertTrue(answer["queued"], (case["name"], answer))
        if "write_fails_after_bytes" in case:
            self.fail_writes(case["write_fails_after_bytes"])
        if case.get("settings_changed_before_start"):
            self.folders["loras"] = [self.L]
        patch = mock.patch("manager.core.download.os.makedirs", side_effect=PermissionError("denied")) if case.get("folder_create_fails") else None
        if patch:
            patch.start()
            self.addCleanup(patch.stop)
        before_requests = len(self.fake.requests)
        await self.run_worker()
        rows = await self.history()
        expect = case["expect"]
        if "status" in expect:
            self.assertEqual(rows[0]["status"], expect["status"], (case["name"], rows[0]["error"], rows[0]["error_code"]))
        for key in ("error_code", "error", "is_already_exists", "bytes_downloaded"):
            if key in expect:
                self.assertEqual(rows[0][key], expect[key], (case["name"], key, rows[0]))
        if "file_path" in expect:
            self.assertEqual(rows[0]["file_path"], self.sub(expect["file_path"]), case["name"])
        for key, value in (expect.get("row_filled") or {}).items():
            self.assertEqual(rows[0][key], value, (case["name"], key))
        if "download_requests" in expect:
            sent = [request for request in self.fake.requests[before_requests:] if "/api/download/" in request["url"]]
            self.assertEqual(len(sent), expect["download_requests"], case["name"])
        for folder in expect.get("folders_created", []):
            self.assertTrue(Path(self.sub(folder)).is_dir(), (case["name"], folder))
        if expect.get("folders_created") == []:
            self.assertFalse((Path(self.L) / "new").exists())
        for path in expect.get("unchanged", []):
            target = Path(self.sub(path))
            self.assertEqual(target.read_bytes(), made[target], (case["name"], path))
        if "part_file_after" in expect:
            self.assertEqual(bool(list(Path(self.T).rglob("*.part"))), expect["part_file_after"], case["name"])
        if "sidecar" in expect:
            data = json.loads(Path(rows[0]["file_path"]).with_suffix(".metadata.json").read_text(encoding="utf-8"))
            for key, value in expect["sidecar"].items():
                self.assertEqual(data[key], value, (case["name"], key))
        if "library" in expect or "sub_type" in expect:
            found = await self.context.library.read(lambda c: c.execute("SELECT library, sub_type FROM models WHERE file_path = ?", (rows[0]["file_path"],)).fetchone())
            self.assertEqual(found["library"], expect.get("library", found["library"]), case["name"])
            self.assertEqual(found["sub_type"], expect.get("sub_type", found["sub_type"]), case["name"])
        if "downloaded_versions_record_has" in expect:
            self.assertIn(7002, self.dl.store.downloaded_versions([7001])[7001])
        if "then_retry" in case:
            await self.get("/api/lm/downloads/history/retry", download_id=rows[0]["download_id"])
            await self.run_worker()
            self.assertEqual((await self.history())[0]["status"], case["then_retry"]["expect"]["status"])
        if "then_retry_sends_range" in expect:
            self.free = 10 * 1024 ** 3
            self.dl.open_part = open
            await self.get("/api/lm/downloads/history/retry", download_id=rows[0]["download_id"])
            await self.run_worker()
            sent = [request for request in self.fake.requests if "/api/download/" in request["url"]]
            self.assertEqual(sent[-1]["headers"].get("Range"), expect["then_retry_sends_range"])

    def fail_writes(self, limit):
        real = open

        class Limited:
            def __init__(self, path, mode):
                self.file, self.left = real(path, mode), limit

            def write(self, block):
                if self.left <= 0:
                    raise OSError(errno.ENOSPC, "No space left on device")
                self.left -= len(block)
                return self.file.write(block)

            def close(self):
                self.file.close()
        self.dl.open_part = Limited


async def asyncio_idle(case):
    await case.wait_idle() if hasattr(case, "wait_idle") else None

    async def idle():
        return (await case.get("/api/lm/init-status"))["status"] != "initializing"
    await until(idle)


def case_test(case):
    async def run(self):
        await self.replay(case)
    return run

for _case in CASES:
    if _case.get("platform") == "windows" and not WINDOWS:
        continue
    setattr(Naming, "test_" + _case["name"], case_test(_case))


class VersionStatus(DownloadCase):
    async def link_local(self):
        (Path(self.L) / "fennec_tail_v1.safetensors").write_bytes(b"x" * 10)
        (Path(self.L) / "fennec_tail_v1.metadata.json").write_text(json.dumps({"civitai": {"id": 7001, "modelId": 7001, "name": "v1.0"}}), encoding="utf-8")
        await self.call("GET", "/api/lm/loras/scan?full_rebuild=true")
        await asyncio_idle(self)
        self.dl.store.remember_version(7001, 7002, NOW)

    async def test_shape_flags_cache_refresh_and_stale(self):
        await self.link_local()
        first = await self.get("/api/lm/model-versions-status", modelId=7001)
        for key, value in ROWS["versions_status"].items():
            if not key.startswith("_"):
                self.assertEqual(first[key], value, key)
        again = await self.get("/api/lm/model-versions-status", modelId=7001)
        self.assertEqual((again["cached"], again["stale"], again["source"]), (True, False, "cache"))
        before = len(self.fake.requests)
        fresh = await self.get("/api/lm/model-versions-status", modelId=7001, refresh=1)
        self.assertEqual((fresh["cached"], fresh["source"], len(self.fake.requests) - before), (False, "remote", 1))
        self.clock.t += 3700  # the update store answers for an hour, so the stale fallback starts after it
        self.fake.exchanges["GET /models/7001"]["_real"] = dict(self.fake.exchanges["GET /models/7001"])
        self.fake.exchanges["GET /models/7001"].update(status=429, body={"error": "x"})
        stale = await self.get("/api/lm/model-versions-status", modelId=7001)
        self.assertEqual((stale["cached"], stale["stale"], stale["source"]), (True, True, "cache"))

    async def test_unsupported_and_errors(self):
        data = await self.get("/api/lm/model-versions-status", modelId=7700)
        for key, value in ROWS["versions_status_unsupported"].items():
            if not key.startswith("_"):
                self.assertEqual(data[key], value, key)
        response, body = await self.call("GET", "/api/lm/model-versions-status?modelId=9999")
        self.assertEqual((response.status, body["code"]), (404, "source_not_found"))
        response, body = await self.call("GET", "/api/lm/model-versions-status?modelId=0")
        self.assertEqual((response.status, body["code"]), (400, "invalid_parameter"))
        self.fake.exchanges["GET /models/7500"].update(status=429, headers={"Retry-After": "17"}, body={"error": "x"})
        response, body = await self.call("GET", "/api/lm/model-versions-status?modelId=7500")
        self.assertEqual((response.status, response.headers["Retry-After"], body["retryAfter"], body["cached"]), (429, "17", 17, False))

    async def test_check_models_exist_and_versions_after_a_download(self):
        await self.add(model_version_id=7002, model_root=self.L, relative_path="a", download_id="d")
        await self.run_worker()
        found = (await self.get("/api/lm/check-models-exist", modelIds="7001,7500"))["results"]
        self.assertEqual(found[0]["downloadedVersionIds"], [])
        self.assertEqual(found[1]["downloadedVersionIds"], [])
        Path((await self.history())[0]["file_path"]).unlink()
        await self.call("GET", "/api/lm/loras/scan?full_rebuild=true")
        await asyncio_idle(self)
        found = (await self.get("/api/lm/check-models-exist", modelIds="7001"))["results"]
        self.assertEqual(found[0]["downloadedVersionIds"], [7002])
        listed = await self.get("/api/lm/loras/civitai/versions/7001")
        self.assertEqual({item["id"]: item["hasBeenDownloaded"] for item in listed}, {7003: False, 7002: True, 7001: False})


if __name__ == "__main__":
    unittest.main()
