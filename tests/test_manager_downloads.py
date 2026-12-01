"""Layer A: the routes of the download queue and history replayed from endpoint_cases.json, rows, order, pause, restart, cooldown and the guard."""
import asyncio
import json
import os
from pathlib import Path

import unittest

from download_support import CONTENTS, DownloadCase, NOW
from library_support import fixture, matches

CASES = fixture("endpoint_cases.json", "downloads")["cases"]
ROWS = fixture("rows.json", "downloads")
GUARD = fixture("guard_routes.json", "downloads")
SKIP = {"clear_queue_default", "versions_status", "versions_status_cached", "versions_status_refresh", "versions_status_unsupported", "versions_status_not_found",
        "versions_status_rate_limited", "versions_status_stale", "versions_status_bad_id", "check_models_exist_downloaded_before", "check_models_exist_with_local_file",
        "history_delete"}
MIB = 1048576


def queue_row(download_id, version, model=7001, **extra):
    return {"download_id": download_id, "model_id": model, "version_id": version, "model_name": "", "version_name": "", "thumbnail_url": "", "source": "civitai", "status": "queued",
            "priority": 0, "added_at": NOW + len(download_id), **extra}


class Replay(DownloadCase):
    async def setup_state(self, name):
        store = self.dl.store
        for token in name.split("+"):
            if token == "worker_held":
                self.dl.held = True
            elif token == "one_queued":
                store.insert(queue_row("q1", 7002, file_params=json.dumps({"id": 9003}), added_at=NOW))
            elif token == "three_queued":
                for index, (download_id, version) in enumerate((("q1", 7002), ("q2", 7001), ("q3", 7005))):
                    store.insert(queue_row(download_id, version, added_at=NOW + index))
            elif token == "one_paused":
                part = self.tmp / "loras" / "fennec_tail_v2.safetensors.part"
                part.write_bytes(CONTENTS["file_a"][:MIB])
                store.insert(queue_row("q1", 7002, status="paused", bytes_downloaded=MIB, total_bytes=3145851, file_path=str(part)[:-5].replace("\\", "/"), part_path=str(part).replace("\\", "/")))
            elif token == "one_downloading":
                self.fake.files.hold_after = MIB
                store.insert(queue_row("q1", 7002, file_params=json.dumps({"id": 9003}), added_at=NOW,
                                       destination=json.dumps({"model_root": self.L, "relative_path": "", "use_default_paths": False})))
                self.dl.held = False
                self.dl.ensure_loop()
                self.dl.poke()
                await self.eventually(lambda: self.running(MIB))
            elif token == "history":
                def put(c):
                    for number, (download_id, version, status, code) in enumerate((("h1", 7001, "completed", None), ("h2", 7002, "failed", "source_unavailable"),
                                                                                  ("h3", 7005, "canceled", None), ("h4", 7600, "skipped", None)), 1):
                        store.insert_history(c, {"download_id": download_id, "model_id": 7001, "version_id": version, "status": status, "error_code": code, "added_at": NOW, "completed_at": NOW + number})
                store.run(put)
                if "worker_held" not in name:
                    self.dl.held = True

    async def running(self, size):
        live = self.dl.live.get("q1")
        return bool(live and live.bytes >= size)

    def sub(self, value):
        return json.loads(json.dumps(value).replace("{L}", self.L).replace("{C}", self.C).replace("{U}", self.U)) if not isinstance(value, str) else value.replace("{L}", self.L)

    async def replay(self, case):
        await self.setup_state(case["setup"])
        before = len(self.fake.requests)
        response, body = await self.call("GET", self.sub(case["request"]))
        self.assertEqual(response.status, case["status"], (case["name"], body))
        expected = case.get("body")
        if "body_same_as" in case:
            expected = ROWS[case["body_same_as"].split("#")[1]]
        if expected is not None:
            self.assertIsNone(matches(self.sub(expected), body), (case["name"], matches(self.sub(expected), body), body))
        for key in case.get("absent_keys", []):
            self.assertNotIn(key, body)
        if "error_starts_with" in case:
            self.assertTrue(body["error"].startswith(case["error_starts_with"]))
        if "outbound_requests" in case:
            self.assertEqual(len(self.fake.requests) - before, case["outbound_requests"])
        if "queue_ids" in case:
            self.assertEqual([row["download_id"] for row in await self.queue()], case["queue_ids"], case["name"])
        if "history_ids" in case:
            shown = [row["download_id"] for row in body["items"]] if case["request"].startswith("/api/lm/downloads/history?") else [row["download_id"] for row in await self.history()]
            self.assertEqual(shown, case["history_ids"], case["name"])
        if "row_after" in case:
            row = (await self.queue())[0]
            for key, value in case["row_after"].items():
                self.assertEqual(row[key], value, (case["name"], key))
        if "history_after" in case:
            row = (await self.history())[0]
            for key, value in case["history_after"].items():
                self.assertEqual(row[key], value, (case["name"], key))
        if "part_file_exists" in case:
            self.assertEqual((self.tmp / "loras" / "fennec_tail_v2.safetensors.part").exists(), case["part_file_exists"], case["name"])
        if "worker_active" in case:
            self.assertEqual((await self.get("/api/lm/downloads/queue"))["worker"]["active"], case["worker_active"])
        if "then" in case:
            then = case["then"]
            self.assertIsNone(matches(then["body"], await self.get(then["request"])))


def case_test(case):
    async def run(self):
        await self.replay(case)
    return run

for _case in CASES:
    if _case["name"] not in SKIP and _case["setup"].split("+")[0] in ("empty", "one_queued", "three_queued", "one_paused", "one_downloading", "history", "worker_held"):
        setattr(Replay, "test_" + _case["name"], case_test(_case))


class Rows(DownloadCase):
    TYPES = ROWS["_types"]

    def check_types(self, row, spec):
        checks = {"string": lambda v: isinstance(v, str), "int": lambda v: isinstance(v, int) and not isinstance(v, bool), "number": lambda v: isinstance(v, (int, float)),
                  "bool": lambda v: isinstance(v, bool), "null": lambda v: v is None}
        for key, kind in spec.items():
            self.assertIn(key, row)
            options = kind.split("|")
            ok = any((option in checks and checks[option](row[key])) or row[key] == option or (option.isdigit() and row[key] == int(option)) for option in options)
            self.assertTrue(ok, (key, kind, row[key]))

    async def test_all_keys_of_every_row_kind(self):
        await self.add(model_version_id=7002, model_name="A")
        queue = await self.get("/api/lm/downloads/queue")
        self.check_types(queue["queue"][0], self.TYPES["queue_row"])
        self.check_types(queue["stats"], self.TYPES["stats"])
        self.check_types(queue["worker"], self.TYPES["worker"])
        self.dl.store.run(lambda c: self.dl.store.insert_history(c, {"download_id": "x", "status": "failed", "added_at": NOW, "completed_at": NOW}))
        self.check_types((await self.history())[0], self.TYPES["history_row"])
        self.assertTrue(queue["queue_worker"])

    async def test_add_makes_no_outbound_request_and_answers_while_transport_blocks(self):
        self.fake.files.hold_after = 0
        before = len(self.fake.requests)
        await self.add(model_id=7001)
        self.assertEqual(len(self.fake.requests), before)

    async def test_add_validation_queues_nothing(self):
        for query in ({}, {"model_id": "x"}, {"model_id": 1, "download_id": "a b"}, {"model_id": 1, "file_params": "[]"}, {"model_id": 1, "file_params": '{"name": "x"}'},
                      {"model_id": 1, "source": "hf"}, {"model_id": 1, "model_root": "/nowhere"}, {"model_id": 1, "model_root": self.L, "relative_path": "../x"},
                      {"model_id": 1, "relative_path": "a"}, {"model_id": 1, "replace_file_path": "x"}):
            answer = await self.add(**query)
            self.assertFalse(answer["success"], query)
        self.assertEqual(await self.queue(), [])

    async def test_duplicate_rules(self):
        first = await self.add(model_id=7001, model_version_id=7002, file_params='{"id": 9003}')
        for query in ({"model_version_id": 7002}, {"model_version_id": 7002, "file_params": '{"id": 9003}'}, {"download_id": first["item"]["download_id"], "model_id": 5}):
            self.assertTrue((await self.add(**query))["duplicate"], query)
        self.assertFalse((await self.add(model_version_id=7002, file_params='{"id": 9004}'))["duplicate"])
        self.assertTrue((await self.add(model_id=9))["queued"])
        self.assertTrue((await self.add(model_id=9))["duplicate"])

    async def test_order_by_move(self):
        for version in (7001, 7002, 7005):
            await self.add(model_version_id=version, download_id=f"d{version}")
        await self.get("/api/lm/downloads/queue/move-to-top", download_id="d7005")
        await self.get("/api/lm/downloads/queue/move-to-end", download_id="d7001")
        self.assertEqual([row["download_id"] for row in await self.queue()], ["d7005", "d7002", "d7001"])
        await self.get("/api/lm/downloads/queue/move-to-top", download_id="d7001")
        self.assertEqual((await self.queue())[0]["download_id"], "d7001")

    async def test_concurrency_follows_the_setting_live(self):
        self.fake.files.hold_after = 100000
        await self.settings(download_queue_max_concurrent=2)
        for number in range(5):
            self.clone_version(number)
            await self.add(model_version_id=8000 + number, download_id=f"d{number}", model_root=self.L, relative_path=f"f{number}")
        self.dl.held = False
        self.dl.poke()
        await self.eventually(lambda: self.live_count(2))
        await asyncio.sleep(0.1)
        self.assertEqual(len(self.dl.live), 2)
        await self.settings(download_queue_max_concurrent=3)
        self.dl.poke()
        await self.eventually(lambda: self.live_count(3))
        await self.settings(download_queue_max_concurrent=1)
        self.dl.poke()
        await asyncio.sleep(0.1)
        self.assertEqual(len(self.dl.live), 3)

    def clone_version(self, number):
        """Version 8000 + number: the contents and record of version 7002 under other ids."""
        body = json.loads(json.dumps(self.fake.exchanges["GET /model-versions/7002"]["body"]))
        body["id"], body["files"][0]["id"], body["files"][0]["name"] = 8000 + number, 9100 + number, f"clone{number}.safetensors"
        url = f"https://civitai.com/api/v1/model-versions/{8000 + number}"
        self.fake.exchanges[f"GET /model-versions/{8000 + number}"] = {"request": {"method": "GET", "url": url}, "status": 200, "body": body}
        self.fake.files.contents[(8000 + number, 9100 + number)] = CONTENTS["file_a"]

    async def live_count(self, count):
        return len(self.dl.live) >= count

    async def test_global_pause_and_its_persistence(self):
        await self.get("/api/lm/downloads/queue/pause-all")
        await self.add(model_version_id=7002, model_root=self.L, relative_path="a")
        self.dl.held = False
        self.dl.poke()
        await asyncio.sleep(0.2)
        self.assertEqual((await self.queue())[0]["status"], "queued")
        self.assertTrue(self.dl.store.flag("dl_paused"))
        from manager.core.download import DownloadService
        again = DownloadService(self.context.library, self.context.detail, self.context.fileops, self.sync)
        self.assertTrue(again.store.flag("dl_paused"))
        await self.get("/api/lm/downloads/queue/resume-all")
        await self.eventually(lambda: self.done())

    async def done(self):
        return len(await self.history()) == 1

    async def test_restart_requeues_downloading_and_continues_from_part(self):
        part = self.tmp / "loras" / "r" / "fennec_tail_v2.safetensors.part"
        part.parent.mkdir()
        part.write_bytes(CONTENTS["file_a"][:MIB])
        self.dl.store.insert(queue_row("a", 7002, status="downloading", file_path=str(part)[:-5].replace("\\", "/"), part_path=str(part).replace("\\", "/"), bytes_downloaded=MIB,
                                       total_bytes=3145851, etag='"content-v1"', destination=json.dumps({"model_root": self.L, "relative_path": "r", "use_default_paths": False})))
        self.dl.store.insert(queue_row("b", 7001, status="paused"))
        await self.dl.start()
        self.dl.held = True
        self.assertEqual([row["status"] for row in await self.queue()], ["queued", "paused"])
        await self.run_worker()
        sent = [request for request in self.fake.requests if "/api/download/" in request["url"]]
        self.assertEqual(sent[-1]["headers"]["Range"], f"bytes={MIB}-")
        self.assertEqual((await self.history())[0]["status"], "completed")

    async def test_cooldown_from_a_429_and_ten_in_a_row(self):
        from manager.fakes import Reply
        self.fake.files.script.append(Reply(429, {"error": "x"}, {"Retry-After": "17"}))
        shots, real = [], self.clock.sleep

        async def spy(seconds):
            if seconds >= 5 and not shots:
                # the wake timer sleeps before the worker has stored the row's error text
                await self.eventually(lambda: self.has_error())
                shots.append((await self.dl.worker(), self.dl.store.queue()[0]["error"]))
            await real(seconds)
        self.dl.sleep = spy
        await self.add(model_version_id=7002, model_root=self.L, relative_path="a")
        await self.run_worker()
        worker, error = shots[0]
        self.assertEqual((worker["rate_limited"], worker["retry_after"], worker["rate_limit_error"]), (True, 17, "429 Too Many Requests"))
        self.assertEqual(error, "Rate limited by Civitai; retrying automatically.")
        self.assertEqual((await self.history())[0]["status"], "completed")
        self.assertGreaterEqual(self.clock.t, 1000 + 17)
        await self.get("/api/lm/downloads/history/clear")
        for _ in range(10):
            self.fake.files.script.append(Reply(429, {"error": "x"}, {"Retry-After": "1"}))
        await self.add(model_version_id=7001, model_root=self.L, relative_path="b")
        await self.run_worker()
        row = (await self.history())[0]
        self.assertEqual((row["status"], row["error_code"]), ("failed", "rate_limited"))

    async def has_error(self):
        return bool(self.dl.store.queue()[0]["error"])

    async def cooling(self):
        worker = (await self.get("/api/lm/downloads/queue"))["worker"]
        return worker if worker["rate_limited"] else None

    async def test_pause_resume_cancel_remove_in_each_status(self):
        for query in ("pause-download", "resume-download", "cancel-download-get"):
            self.assertEqual((await self.get(f"/api/lm/{query}", download_id="none"))["code"], "not_in_queue")
        await self.add(model_version_id=7002, download_id="a", model_root=self.L, relative_path="a")
        await self.get("/api/lm/pause-download", download_id="a")
        await self.get("/api/lm/pause-download", download_id="a")
        self.assertEqual((await self.queue())[0]["status"], "paused")
        await self.get("/api/lm/resume-download", download_id="a")
        await self.get("/api/lm/resume-download", download_id="a")
        self.fake.files.hold_after = MIB
        self.dl.held = False
        self.dl.poke()
        await self.eventually(lambda: self.running_id("a", MIB))
        await self.get("/api/lm/pause-download", download_id="a")
        row = (await self.queue())[0]
        self.assertEqual((row["status"], row["bytes_downloaded"]), ("paused", MIB))
        self.assertEqual((await self.get("/api/lm/downloads/queue"))["worker"]["active"], 0)
        await self.get("/api/lm/cancel-download-get", download_id="a")
        self.assertEqual(await self.queue(), [])
        self.assertEqual((await self.history())[0]["status"], "canceled")
        self.assertFalse(list(self.tmp.rglob("*.part")))

    async def running_id(self, download_id, size):
        live = self.dl.live.get(download_id)
        return bool(live and live.bytes >= size)

    async def test_queue_status_and_complete_mappings(self):
        await self.add(model_version_id=7002, download_id="a")
        self.assertTrue((await self.get("/api/lm/downloads/queue/status", download_id="a", status="paused"))["success"])
        self.assertEqual((await self.queue())[0]["status"], "paused")
        await self.get("/api/lm/downloads/queue/status", download_id="a", status="downloading")
        self.assertEqual((await self.queue())[0]["status"], "queued")
        self.assertEqual((await self.get("/api/lm/downloads/queue/complete", download_id="a", status="completed"))["code"], "invalid_parameter")
        await self.get("/api/lm/downloads/queue/complete", download_id="a", status="failed")
        row = (await self.history())[0]
        self.assertEqual((row["status"], row["error_code"], row["error"]), ("failed", "interrupted", "Marked as failed."))

    async def test_history_retry_flow_and_record_survives_clear(self):
        await self.run_one("x")
        self.dl.held = True  # the retried row must stay in the queue, not run during the test
        self.assertEqual((await self.get("/api/lm/downloads/history/retry", download_id="x"))["code"], "not_retryable")
        self.dl.store.run(lambda c: self.dl.store.insert_history(c, {"download_id": "f", "model_id": 7001, "version_id": 7002, "status": "failed", "added_at": NOW, "completed_at": NOW + 5,
                                                                     "part_path": str(self.tmp / "loras" / "keep.part")}))
        Path(self.tmp / "loras" / "keep.part").write_bytes(b"1234")
        answer = await self.get("/api/lm/downloads/history/retry", download_id="f", start="false")
        self.assertEqual((answer["item"]["download_id"], answer["item"]["bytes_downloaded"]), ("f", 4))
        again = await self.get("/api/lm/downloads/history/retry-all")
        self.assertEqual(again["retry_count"], 0)
        await self.get("/api/lm/downloads/history/clear")
        self.assertEqual(await self.history(), [])
        self.assertIn(7002, self.dl.store.downloaded_versions([7001])[7001])
        found = await self.get("/api/lm/check-models-exist", modelIds="7001")
        self.assertEqual(found["results"][0]["downloadedVersionIds"], [] if found["results"][0]["versions"] else [7002])

    async def run_one(self, download_id):
        await self.add(model_version_id=7002, download_id=download_id, model_root=self.L, relative_path="one")
        await self.run_worker()

    async def test_atomic_move_to_history(self):
        await self.add(model_version_id=7002, download_id="a")
        real = self.dl.store.insert_history

        def broken(connection, fields):
            raise RuntimeError("injected")
        self.dl.store.insert_history = broken
        with self.assertRaises(RuntimeError):
            self.dl.store.finish("a", status="failed", error="x", error_code="x", progress=0, completed_at=1, is_already_exists=0)
        self.dl.store.insert_history = real
        self.assertEqual([row["download_id"] for row in await self.queue()], ["a"])
        self.assertEqual(await self.history(), [])

    async def test_progress_of_ended_rows(self):
        await self.run_one("p")
        answer = await self.get("/api/lm/download-progress/p")
        self.assertEqual((answer["status"], answer["progress"]), ("completed", 100))
        self.clock.t += 61
        response, body = await self.call("GET", "/api/lm/download-progress/p")
        self.assertEqual((response.status, body["error"]), (404, "Download ID not found"))

    async def test_secrets_stay_out_of_rows_and_logs(self):
        await self.settings(civitai_api_key="key-SECRET-1", proxy_enabled=True, proxy_host="proxy.local", proxy_port="3128", proxy_password="pw-SECRET-2", proxy_username="u")
        with self.assertLogs(level="DEBUG") as logs:
            import logging
            logging.getLogger().debug("probe")
            await self.run_one("s")
            await self.add(model_version_id=9999, download_id="bad")
            await self.run_worker()
        text = json.dumps(await self.history()) + json.dumps(await self.get("/api/lm/download-progress/s")) + "".join(logs.output)
        self.assertNotIn("SECRET", text)
        self.assertEqual(self.fake.requests[-1]["proxy"].split("@")[-1], "proxy.local:3128")


class Guard(DownloadCase):
    async def test_blocked_and_allowed_sets(self):
        for path in GUARD["guarded"]:
            url = path.replace("/api/lm/", "/api/lm/")
            for blocked in GUARD["blocked"]:
                response, body = await self.call("GET", url + "?download_id=x&model_id=7001", headers={"Sec-Fetch-Site": "", **blocked["headers"], "Host": "127.0.0.1:8188"})
                self.assertEqual((response.status, body["code"]), (403, "csrf_blocked"), (path, blocked["name"]))
            for allowed in GUARD["allowed"]:
                response, body = await self.call("GET", url + "?download_id=x&model_id=7001", headers={"Sec-Fetch-Site": "", **allowed["headers"], "Host": "127.0.0.1:8188"})
                self.assertNotEqual(response.status, 403, (path, allowed["name"]))
        self.assertEqual(await self.queue(), [])
        self.assertEqual(self.fake.requests, [])
        for path in ("/api/lm/downloads/queue", "/api/lm/downloads/history", "/api/lm/download-progress/x", "/api/lm/check-models-exist?modelIds=1"):
            for blocked in GUARD["blocked"]:
                response, _ = await self.call("GET", path, headers={"Sec-Fetch-Site": "", **blocked["headers"]})
                self.assertNotEqual(response.status, 403, path)

    async def test_every_download_route_is_classified(self):
        routes = {item.resource.canonical for item in self.app.router.routes() if item.method == "GET"}
        known = {path.replace("/api/lm", "/api/lm") for path in (*GUARD["guarded"], *GUARD["read_only"])}
        wild = {p for p in routes if p.startswith("/api/lm/") and any(word in p for word in ("downloads/", "-download", "download-", "model-versions-status"))}
        for path in wild:
            self.assertIn(path.replace("{download_id}", "{download_id}"), known, path)

    async def test_no_side_effect_probe(self):
        self.fake.files.hold_after = MIB
        self.dl.store.insert(queue_row("q1", 7002, file_params=json.dumps({"id": 9003}), added_at=NOW))
        self.dl.held = False
        self.dl.poke()
        await self.eventually(lambda: self.alive())
        self.dl.store.run(lambda c: self.dl.store.insert_history(c, {"download_id": "h2", "model_id": 7001, "version_id": 7002, "status": "failed", "added_at": NOW, "completed_at": NOW}))
        for request in GUARD["no_side_effect_probe"]["requests"]:
            response, body = await self.call("GET", request, headers={"Sec-Fetch-Site": "cross-site"})
            self.assertEqual(response.status, 403, request)
        self.assertEqual([row["download_id"] for row in await self.queue()], ["q1"])
        self.assertIn("q1", self.dl.live)
        self.assertEqual([row["download_id"] for row in await self.history()], ["h2"])
        self.assertFalse(self.dl.store.flag("dl_paused"))

    async def alive(self):
        return "q1" in self.dl.live and self.dl.live["q1"].bytes >= MIB

    async def test_head_changes_nothing(self):
        await self.add(model_id=7001, download_id="a")
        response, _ = await self.call("HEAD", "/api/lm/downloads/queue/remove?download_id=a")
        self.assertEqual(len((await self.queue())), 1)


if __name__ == "__main__":
    unittest.main()
