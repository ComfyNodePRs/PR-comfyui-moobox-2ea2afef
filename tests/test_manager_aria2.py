"""aria2c as a download engine, against an in-process fake of the aria2c child and its JSON-RPC endpoint. No test starts aria2c or opens a socket,
except the optional live test, which runs only when MOOBOX_TEST_ARIA2C names an executable."""
import asyncio
import json
import logging
import os
import re
import sqlite3
import sys
import unittest
from collections import deque
from pathlib import Path

from download_support import CONTENTS, NOW, DownloadCase
from library_support import fixture, matches
from manager.core import aria2
from manager.core.aria2 import OUTCOMES, RpcFailure
from manager.core.download import FreshAttempt, Requeue, Restart, Transient
from manager.core.provider import Stream
from manager.fakes import noop, one, one_chunk

CONF = fixture("conf.json", "aria2")
RPC = fixture("rpc_exchanges.json", "aria2")
ERRORS = fixture("error_map.json", "aria2")
FALLBACK = {case["name"]: case for case in fixture("fallback_cases.json", "aria2")["cases"]}
ENDPOINTS = {case["name"]: case for case in fixture("endpoint_cases.json", "aria2")["cases"]}
SIGNED = "https://files.example/signed/model.safetensors?sig=SIGNED"
DATA = CONTENTS["file_b"]
KEY = "test-key-123"
MIB = 1048576


class FakeProcess:
    def __init__(self, code=None):
        self.code, self.signals = code, []

    def poll(self):
        return self.code

    def terminate(self):
        self.signals.append("terminate")
        self.code = -15

    def kill(self):
        self.signals.append("kill")
        self.code = -9

    def wait(self, timeout=None):
        return self.code


class FakeAria2:
    """The aria2c child and its RPC endpoint: launches follow `plans`, a download writes the bytes of its URL a step per poll and keeps a control file."""

    STEP = 262144

    def __init__(self, contents: dict[str, bytes]):
        self.contents = contents
        self.plans: deque = deque()
        self.errors: deque = deque()
        self.launches, self.calls, self.processes, self.starts = [], [], [], []
        self.downloads: dict[str, dict] = {}
        self.process = None
        self.plan = "ready"
        self.secret = None
        self.hold_at = None
        self.count = 0

    def launch(self, argv, folder):
        conf = Path(argv[1].split("=", 1)[1]).read_text(encoding="utf-8")
        self.launches.append({"argv": list(argv), "folder": folder, "conf": conf})
        self.secret = re.search(r"^rpc-secret=(.+)$", conf, re.M).group(1)
        self.plan = self.plans.popleft() if self.plans else "ready"
        self.process = FakeProcess(28 if self.plan == "exit" else None)
        self.processes.append(self.process)
        return self.process

    def methods(self):
        return [call["method"] for call in self.calls]

    def added(self):
        return [call["params"] for call in self.calls if call["method"] == "aria2.addUri"]

    async def post(self, url, body, timeout):
        self.calls.append(body)
        if self.process is None or self.process.code is not None or self.plan == "never":
            raise RpcFailure("ClientConnectorError")
        if body["method"] == "system.multicall":
            results = []
            for call in body["params"][0]:
                answer = self.answer(call["methodName"], call["params"])
                results.append([answer["result"]] if "result" in answer else answer["error"])
            if self.process.code is not None:
                raise RpcFailure("ServerDisconnectedError")
            return {"jsonrpc": "2.0", "id": body["id"], "result": results}
        return {"jsonrpc": "2.0", "id": body["id"], **self.answer(body["method"], body["params"])}

    def answer(self, method, params):
        if not params or params[0] != f"token:{self.secret}":
            return {"error": {"code": 1, "message": "Unauthorized"}}
        args = params[1:]
        if method == "aria2.getVersion":
            return {"result": {"version": "1.37.0", "enabledFeatures": ["GZip"] if self.plan == "nohttps" else ["Async DNS", "GZip", "HTTPS", "Message Digest"]}}
        if method == "aria2.addUri":
            uris, options = args
            self.count += 1
            gid = f"{self.count:016x}"
            path = Path(options["dir"]) / options["out"]
            control = Path(f"{path}.aria2")
            done = int(control.read_text()) if control.exists() else path.stat().st_size if path.exists() else 0
            path.touch()
            self.starts.append(done)
            control.write_text(str(done))
            self.downloads[gid] = {"uris": uris, "path": path, "control": control, "done": done, "status": "active", "error": self.errors.popleft() if self.errors else None}
            return {"result": gid}
        if method == "aria2.tellStatus":
            item = self.downloads.get(args[0])
            if item is None:
                return {"error": {"code": 1, "message": f"GID {args[0]} is not found"}}
            return {"result": {"status": item["status"]} if args[1] == ["status"] else self.advance(item)}
        if method == "aria2.forceRemove":
            self.downloads[args[0]]["status"] = "removed"
            return {"result": args[0]}
        if method == "aria2.removeDownloadResult":
            self.downloads.pop(args[0], None)
            return {"result": "OK"}
        if method in ("aria2.shutdown", "aria2.forceShutdown"):
            if self.plan != "stays":
                self.process.code = 0
            return {"result": "OK"}
        return {"error": {"code": 1, "message": "No such method"}}

    def advance(self, item):
        data = self.contents[item["uris"][0]]
        total = len(data)
        if item["status"] == "active" and item["error"] is not None:
            item["status"] = "error"
        elif item["status"] == "active" and (self.hold_at is None or item["done"] < self.hold_at):
            end = min(total, item["done"] + self.STEP, self.hold_at or total)
            with open(item["path"], "r+b" if item["path"].exists() else "wb") as file:
                file.seek(item["done"])
                file.write(data[item["done"]:end])
            item["done"] = end
            item["control"].write_text(str(end))
            if end == total:
                item["control"].unlink()
                item["status"] = "complete"
            if self.plan == "dies" and end >= total * 0.4:
                self.process.code = 1
        active = item["status"] == "active"
        return {"status": item["status"], "totalLength": str(total), "completedLength": str(item["done"]), "downloadSpeed": "262144" if active else "0",
                "errorCode": str(item["error"] or 0), "errorMessage": f"Network problem has occurred. cause: {item['uris'][0]}" if item["error"] else ""}


def serve(data: bytes, headers: dict, seen: dict) -> Stream:
    async def chunks(body):
        seen["read"] = True
        async for block in one_chunk(body):
            yield block
    reply = {"accept-ranges": "bytes", "etag": '"content-v1"', "content-type": "application/octet-stream"}
    wanted = re.match(r"bytes=(\d+)-(\d*)$", headers.get("Range", ""))
    if not wanted:
        return Stream(200, {**reply, "content-length": str(len(data))}, chunks(data), noop)
    start = int(wanted.group(1))
    end = int(wanted.group(2)) if wanted.group(2) else len(data) - 1
    body = data[start:end + 1]
    return Stream(206, {**reply, "content-range": f"bytes {start}-{end}/{len(data)}", "content-length": str(len(body))}, chunks(body), noop)


class AriaCase(DownloadCase):
    """Settings download_backend aria2 with a Civitai key; the Civitai download redirects to SIGNED, which serves file_b (1 MiB)."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.aria = FakeAria2({SIGNED: DATA})
        engine = self.engine = self.dl.aria2
        engine.launch, engine.post, engine.free_port, engine.which = self.aria.launch, self.aria.post, lambda: 6801, lambda name: "/usr/bin/aria2c"
        engine.clock, engine.sleep, engine.pid = self.clock, self.clock.sleep, 4242
        self.streams, self.redirect = [], True
        original = self.fake.stream

        async def stream(method, url, headers, proxy, header_timeout=30):
            seen = {"url": url, "headers": dict(headers), "proxy": proxy, "read": False}
            self.streams.append(seen)
            if url == SIGNED:
                return serve(DATA, headers, seen)
            if self.redirect and "/api/download/models/" in url:
                return one(302, b"", {"location": SIGNED})
            return await original(method, url, headers, proxy, header_timeout)
        self.fake.stream = stream
        await self.settings(download_backend="aria2", civitai_api_key=KEY)

    @property
    def part(self) -> Path:
        return Path(self.L) / "fennec_tail_v1.safetensors.part"

    @property
    def control(self) -> Path:
        return Path(f"{self.part}.aria2")

    async def download(self, wait=20.0):
        await self.add(model_version_id=7001, download_id="row", model_root=self.L, relative_path="", use_default_paths="false")
        await self.run_worker(wait=wait)
        return self.final(await self.history())

    def put_row(self, **extra):
        self.dl.store.insert({"download_id": "row", "model_id": 7001, "version_id": 7001, "status": "queued", "priority": 0, "added_at": NOW,
                              "destination": json.dumps({"model_root": self.L, "relative_path": "", "use_default_paths": False}), **extra})

    async def half_way(self):
        queue = await self.queue()
        return queue and queue[0]["bytes_downloaded"] == 524288 and queue[0]["engine"] == "aria2"

    def check_done(self, row, engine="aria2"):
        self.assertEqual((row["status"], row["error_code"], row["engine"]), ("completed", None, engine), row)
        self.assertEqual(Path(row["file_path"]).read_bytes(), DATA)
        self.assertFalse(self.part.exists() or self.control.exists())


class Conf(AriaCase):
    async def start(self):
        await self.engine.ensure(await self.context.settings.get())
        return self.aria.launches[-1]

    async def test_conf_lines_and_command_line(self):
        launch = await self.start()
        lines = launch["conf"].splitlines()
        self.assertEqual(len(lines), len(CONF["lines"]))
        for expected, line in zip(CONF["lines"], lines):
            name, value = expected.split("=", 1)
            self.assertTrue(line.startswith(f"{name}="), (expected, line))
            if not value.startswith("<") and "<" not in value:
                self.assertEqual(line, expected)
        self.assertTrue(6800 <= int(lines[2].split("=")[1]) <= 6999)
        self.assertRegex(lines[3], r"^rpc-secret=[0-9a-f]{32}$")
        self.assertEqual(lines[5], "stop-with-process=4242")
        self.assertRegex(lines[-1], r"^user-agent=MooBox-LM/\S+$")
        for banned in CONF["must_never_appear"]:
            if banned == "log=<any path>":
                self.assertIn("log=", lines)
            else:
                self.assertFalse(any(line.startswith(banned) for line in lines), banned)
        conf = Path(self.engine.conf)
        self.assertEqual(launch["argv"], ["/usr/bin/aria2c", f"--conf-path={conf}"])
        self.assertEqual(conf.parent, Path(self.context.library.home) / "aria2")
        self.assertEqual(launch["folder"], str(conf.parent))
        if os.name != "nt":
            self.assertEqual(conf.stat().st_mode & 0o777, 0o600)
        first = self.aria.secret
        await self.engine.stop()
        self.assertFalse(conf.exists())
        await self.start()
        self.assertNotEqual(self.aria.secret, first)
        self.assertNotIn(self.aria.secret, " ".join(self.aria.launches[-1]["argv"]))

    async def test_ready_check(self):
        await self.start()
        self.assertEqual(self.aria.calls[0], {**RPC["exchanges"][0]["request"], "id": "1", "params": [f"token:{self.aria.secret}"]})

    async def test_never_ready(self):
        self.aria.plans.append("never")
        settings = await self.context.settings.get()
        start = self.clock()
        with self.assertRaises(aria2.Unavailable) as caught:
            await self.engine.ensure(settings)
        self.assertRegex(str(caught.exception), FALLBACK["never becomes ready"]["worker_fallback_matches"])
        self.assertAlmostEqual(self.clock() - start, 5, delta=0.2)
        self.assertEqual(self.aria.processes[0].signals, ["terminate"])
        self.assertFalse(Path(self.engine.conf).exists())
        self.assertEqual((await self.get("/api/lm/downloads/queue"))["worker"]["engine"], "python")

    async def test_exits_at_once_and_no_https(self):
        settings = await self.context.settings.get()
        self.aria.plans.append("exit")
        with self.assertRaises(aria2.Unavailable) as caught:
            await self.engine.ensure(settings)
        self.assertEqual(str(caught.exception), "aria2c could not be started (it exited with code 28); using the built-in downloader.")
        await self.settings(proxy_type="https")
        self.aria.plans.append("nohttps")
        with self.assertRaises(aria2.Unavailable) as caught:
            await self.engine.ensure(await self.context.settings.get())
        self.assertEqual(str(caught.exception), FALLBACK["no HTTPS"]["worker"]["engine_fallback"])
        self.assertIn("aria2.forceShutdown", self.aria.methods())
        self.assertIsNone(self.engine.process)

    async def test_a_script_on_the_path_is_not_aria2c(self):
        self.engine.which = lambda name: "C:/tools/aria2c.cmd"
        self.assertEqual(self.engine.locate(""), (None, aria2.NOT_FOUND))

    async def test_a_conf_that_cannot_be_written_falls_back(self):
        def refuse(port):
            raise PermissionError(13, "denied")
        self.engine.write_conf = refuse
        with self.assertRaises(aria2.Unavailable) as caught:
            await self.engine.ensure(await self.context.settings.get())
        self.assertIn("could not be started", str(caught.exception))
        self.assertEqual(self.aria.launches, [])

    async def test_a_killed_process_is_waited_for(self):
        waits = []

        class Stubborn(FakeProcess):
            def wait(self, timeout=None):
                waits.append(timeout)
                if timeout is not None:
                    raise aria2.subprocess.TimeoutExpired("aria2c", timeout)
                return self.code

            def terminate(self):
                self.signals.append("terminate")
        self.engine.process = process = Stubborn()
        await self.engine.halt()
        self.assertEqual((process.signals, waits), (["terminate", "kill"], [aria2.STOP_SECONDS, None]))

    async def test_a_malformed_poll_answer_ends_the_downloads(self):
        await self.engine.ensure(await self.context.settings.get())
        done = asyncio.get_running_loop().create_future()
        self.engine.watches["g1"] = aria2.Watch(lambda status: None, done)

        async def odd(method, params):
            return {"not": "a list"} if method == "system.multicall" else await original(method, params)
        original, self.engine.request = self.engine.request, odd
        await self.engine.poll()
        self.assertIsInstance(done.exception(), aria2.Crash)
        self.assertEqual(self.engine.watches, {})

    async def test_a_download_cancelled_during_adduri_is_removed(self):
        await self.engine.ensure(await self.context.settings.get())
        gate, entered, removed = asyncio.Event(), asyncio.Event(), []

        async def call(method, *params):
            if method == "aria2.addUri":
                entered.set()
                await gate.wait()
                return "g1"
            if method == "aria2.forceRemove":
                removed.append(params[0])
            return {"status": "removed"} if method == "aria2.tellStatus" else "OK"
        self.engine.call = call
        task = asyncio.create_task(self.engine.download(SIGNED, str(self.tmp), "x.part", None, lambda status: None))
        await entered.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        gate.set()
        await asyncio.gather(*self.engine.removals)
        self.assertEqual((removed, self.engine.watches), (["g1"], {}))

    async def test_numbers_become_integers(self):
        answer = RPC["exchanges"][5]["answer"]["result"][0][0]
        self.assertEqual(aria2.numbers(answer), {**answer, "totalLength": 1048576, "completedLength": 524288, "downloadSpeed": 262144, "errorCode": 0})


class Transfer(AriaCase):
    async def test_full_download(self):
        row = await self.download()
        self.check_done(row)
        civitai = [seen for seen in self.streams if "/api/download/" in seen["url"]]
        signed = [seen for seen in self.streams if seen["url"] == SIGNED]
        self.assertEqual(civitai[0]["headers"]["Authorization"], f"Bearer {KEY}")
        self.assertEqual(len(signed), 1)
        self.assertNotIn("Authorization", signed[0]["headers"])
        self.assertEqual(signed[0]["headers"]["Range"], "bytes=0-0")
        self.assertFalse(signed[0]["read"])
        added = self.aria.added()
        self.assertEqual(len(added), 1)
        self.assertEqual(added[0][1], [SIGNED])
        self.assertEqual(added[0][2], {"dir": os.path.normpath(self.L), "out": "fennec_tail_v1.safetensors.part"})
        multicall = next(call for call in self.aria.calls if call["method"] == "system.multicall")
        self.assertEqual(multicall["params"][0][0]["params"][2], RPC["exchanges"][5]["request"]["params"][0][0]["params"][2])
        self.assertIn("aria2.removeDownloadResult", self.aria.methods())
        self.assertNotIn("aria2.pause", self.aria.methods())
        self.assertEqual((row["bytes_downloaded"], row["total_bytes"]), (MIB, MIB))

    async def result(self):
        row = await self.download()
        with sqlite3.connect(self.context.library.database.path) as connection:
            connection.row_factory = sqlite3.Row
            cache = dict(connection.execute("SELECT * FROM models WHERE file_path = ?", (row["file_path"],)).fetchone())
        cache["item"] = json.loads(cache["item"])
        sidecar = json.loads(Path(row["file_path"][:-len(".safetensors")] + ".metadata.json").read_text(encoding="utf-8"))
        text = json.dumps({"file": Path(row["file_path"]).read_bytes().hex(), "sidecar": sidecar, "cache": cache, "item": cache.pop("item"), "row": row})
        return json.loads(text.replace(self.T, "{T}").replace(self.T.lower(), "{T}"))

    async def test_same_result_as_the_builtin_engine(self):
        through_aria2 = await self.result()
        await self.asyncSetUp()
        await self.settings(download_backend="python")
        builtin = await self.result()
        self.assertEqual(through_aria2["row"].pop("engine"), "aria2")
        self.assertEqual(builtin["row"].pop("engine"), "python")
        self.assertEqual(self.aria.launches, [])
        for part in ("sidecar", "cache", "item", "row"):
            for key in list(through_aria2[part]):
                # Times, and the sidecar size, whose time stamps vary in length.
                if "mtime" in key or key.endswith("_at") or key in ("id", "modified", "date_added", "last_checked", "sc_size"):
                    through_aria2[part].pop(key)
                    builtin[part].pop(key, None)
        self.assertEqual(through_aria2, builtin)

    async def test_nothing_secret_leaks(self):
        self.aria.errors.append(6)
        with self.assertLogs(level="DEBUG") as logs:
            logging.getLogger().debug("probe")
            row = await self.download()
            answers = json.dumps([await self.history(), await self.get("/api/lm/downloads/queue"), await self.get("/api/lm/download-progress/row"), await self.get("/api/lm/settings")])
        self.check_done(row)
        with sqlite3.connect(self.context.library.database.path) as connection:
            stored = json.dumps([list(item) for table in ("dl_queue", "dl_history") for item in connection.execute(f"SELECT * FROM {table}")])
        for text in (answers, "\n".join(logs.output), stored):
            for secret in ("sig=SIGNED", self.aria.secret, "Network problem", KEY):
                self.assertNotIn(secret, text)

    async def test_pause_resume_and_cancel(self):
        self.aria.hold_at = 524288
        await self.add(model_version_id=7001, download_id="row", model_root=self.L, relative_path="", use_default_paths="false")
        self.dl.held = False
        self.dl.poke()
        await self.eventually(self.half_way)
        queue = (await self.get("/api/lm/downloads/queue"))
        self.assertIsNone(matches(ENDPOINTS["row of a running aria2 transfer"]["body"], queue), queue)
        await self.get("/api/lm/downloads/queue/status", download_id="row", status="paused")
        self.assertEqual([m for m in self.aria.methods() if m in ("aria2.forceRemove", "aria2.removeDownloadResult")], ["aria2.forceRemove", "aria2.removeDownloadResult"])
        self.assertTrue(self.part.exists() and self.control.exists())
        progress = await self.get("/api/lm/download-progress/row")
        self.assertIsNone(matches(ENDPOINTS["progress of a paused aria2 row uses the stored count, not the file size"]["body"], progress), progress)
        before = len([seen for seen in self.streams if seen["url"] == SIGNED])
        await self.get("/api/lm/downloads/queue/status", download_id="row", status="queued")
        await self.eventually(lambda: self.added_count(2))
        self.assertEqual(len([seen for seen in self.streams if seen["url"] == SIGNED]), before + 1)
        self.assertEqual(self.aria.added()[1][1], [SIGNED])
        await self.get("/api/lm/downloads/queue/complete", download_id="row", status="canceled")
        self.assertFalse(self.part.exists() or self.control.exists())
        self.assertEqual(self.final(await self.history())["status"], "canceled")

    async def added_count(self, count):
        return len(self.aria.added()) >= count and await self.half_way()

    async def test_paused_progress_reads_the_stored_count(self):
        self.part.write_bytes(DATA)
        self.control.write_text("524288")
        self.put_row(status="paused", bytes_downloaded=524288, aria2_completed=524288, total_bytes=MIB, engine="aria2",
                     file_path=str(self.part)[:-5].replace("\\", "/"), part_path=str(self.part).replace("\\", "/"), control_path=str(self.control).replace("\\", "/"))
        body = await self.get("/api/lm/download-progress/row")
        self.assertIsNone(matches(ENDPOINTS["progress of a paused aria2 row uses the stored count, not the file size"]["body"], body), body)

    async def test_answers_gain_the_engine(self):
        self.put_row()
        queue = await self.get("/api/lm/downloads/queue")
        self.assertIsNone(matches(ENDPOINTS["row that has not started"]["body"], queue))
        self.assertEqual(queue["worker"]["engine"], "aria2")
        self.assertIsNone(queue["worker"]["engine_fallback"])
        await self.run_worker()
        self.assertIsNone(matches(ENDPOINTS["history row"]["body"], await self.get("/api/lm/downloads/history")))

    async def test_restart_of_the_backend(self):
        self.part.write_bytes(DATA[:300000])
        self.control.write_text("300000")
        self.put_row(status="downloading", engine="aria2", bytes_downloaded=300000, aria2_completed=300000, total_bytes=MIB,
                     file_path=str(self.part)[:-5].replace("\\", "/"), part_path=str(self.part).replace("\\", "/"), control_path=str(self.control).replace("\\", "/"))
        await self.dl.start()
        self.assertEqual((await self.queue())[0]["status"], FALLBACK["restart of the backend"]["row_after_start"]["status"])
        await self.run_worker()
        self.check_done(self.final(await self.history()))
        self.assertEqual(self.aria.added()[0][1], [SIGNED])


class Errors(AriaCase):
    def outcome_of(self, problem):
        if isinstance(problem, Transient):
            return {"kind": "transient"}
        if isinstance(problem, Requeue):
            return {"kind": "cooldown"}
        if isinstance(problem, FreshAttempt):
            return {"kind": "fresh_attempt_once", "error_code": problem.error_code}
        if isinstance(problem, Restart):
            return {"kind": "restart_from_zero_once"}
        return {"kind": "final", "status": problem.status, "error_code": problem.code, "text": problem.text}

    async def test_every_code(self):
        self.part.write_bytes(b"x" * 100)
        self.control.write_text("100")
        self.put_row(control_path=str(self.control), part_path=str(self.part))
        row = dict(await asyncio.to_thread(self.dl.store.get, "row"))
        for code, item in ERRORS["codes"].items():
            with self.subTest(code=code):
                self.part.write_bytes(b"x" * 100)
                self.control.write_text("100")
                outcome = self.outcome_of(await self.dl.aria2_failure(row, int(code), str(self.part)))
                self.assertEqual(outcome["kind"], item["kind"])
                if item["kind"] == "final":
                    self.assertEqual((outcome["status"], outcome["error_code"]), (item["status"], item["error_code"]))
                    if item.get("text_names_the_code"):
                        self.assertIn(f"error {code})", outcome["text"])
                if item["kind"] == "fresh_attempt_once":
                    self.assertEqual(outcome["error_code"], item["then"]["error_code"])
                self.assertEqual(self.part.exists() and self.control.exists(), item["keep_files"])
        self.assertEqual(set(OUTCOMES) - {int(code) for code in ERRORS["codes"]}, set())

    async def test_transient_ladder(self):
        self.aria.errors.extend([6] * 5)
        row = await self.download()
        self.assertEqual((row["status"], row["error_code"]), ("failed", "source_unavailable"))
        self.assertEqual([s for s in self.clock.slept if s in ERRORS["transient_ladder_seconds"]][:4], ERRORS["transient_ladder_seconds"][:4])
        self.assertEqual(len(self.aria.added()), ERRORS["attempts_without_a_new_byte"])
        self.assertEqual(len([seen for seen in self.streams if seen["url"] == SIGNED]), 5)
        self.assertTrue(self.part.exists() and self.control.exists())

    async def test_code_3_retried_once(self):
        self.aria.errors.extend([3])
        self.check_done(await self.download())
        self.assertEqual(len(self.aria.added()), 2)

    async def test_code_3_twice_fails(self):
        self.aria.errors.extend([3, 3])
        row = await self.download()
        self.assertEqual((row["status"], row["error_code"]), ("failed", "source_not_found"))
        self.assertNotIn("SIGNED", row["error"])

    async def test_code_8_restarts_from_zero(self):
        self.part.write_bytes(DATA[:400])
        self.put_row(bytes_downloaded=400, total_bytes=MIB, file_path=str(self.part)[:-5].replace("\\", "/"), part_path=str(self.part).replace("\\", "/"))
        self.aria.errors.append(8)
        await self.run_worker()
        self.check_done(self.final(await self.history()))
        self.assertEqual(self.aria.starts, [400, 0])

    async def test_code_9_disk_full(self):
        self.aria.errors.append(9)
        row = await self.download()
        self.assertEqual((row["status"], row["error_code"]), ("failed", "disk_full"))
        self.assertTrue(self.part.exists())

    async def test_code_29_is_a_cooldown(self):
        self.aria.errors.append(29)
        self.check_done(await self.download())
        self.assertEqual(self.dl.rate_text, "429 Too Many Requests")
        self.assertEqual(self.dl.gate.streak, 1)
        self.assertEqual(len(self.aria.added()), 2)


class Fallback(AriaCase):
    async def worker(self):
        return (await self.get("/api/lm/downloads/queue"))["worker"]

    async def test_setting_python(self):
        case = FALLBACK["setting python"]
        await self.settings(**case["settings"])
        self.check_done(await self.download(), "python")
        self.assertIsNone(matches(case["worker"], await self.worker()))
        self.assertEqual(len(self.aria.launches), case["processes_started"])

    async def test_aria2_usable(self):
        self.assertIsNone(matches(FALLBACK["aria2 usable"]["worker"], await self.worker()))
        self.check_done(await self.download())

    async def test_not_on_the_path(self):
        case = FALLBACK["not on the PATH"]
        self.engine.which = lambda name: None
        await self.settings(download_backend="python")
        await self.settings(**case["settings"])
        self.assertIsNone(matches(case["worker"], await self.worker()))
        self.assertIsNone(matches(ENDPOINTS["worker object"]["body"], await self.get("/api/lm/downloads/queue")))
        self.check_done(await self.download(), "python")
        self.assertEqual(self.aria.launches, [])

    async def test_path_is_not_an_aria2c_executable(self):
        store = self.context.settings
        values = {**await store.stored(), **FALLBACK["path is not an aria2c executable"]["settings_file"]}
        Path(store.path).write_text(json.dumps(values), encoding="utf-8")
        store._values = None
        self.assertIsNone(matches(FALLBACK["path is not an aria2c executable"]["worker"], await self.worker()))
        self.check_done(await self.download(), "python")
        self.assertEqual(self.aria.launches, [])

    async def test_never_ready_and_exits_at_once(self):
        for plan in ("never", "exit"):
            with self.subTest(plan=plan):
                await self.asyncSetUp()
                self.aria.plans.append(plan)
                self.check_done(await self.download(), "python")
                self.assertRegex((await self.worker())["engine_fallback"], FALLBACK["never becomes ready"]["worker_fallback_matches"])
                self.assertIsNone(self.engine.process)

    async def test_no_https(self):
        self.aria.plans.append("nohttps")
        self.check_done(await self.download(), "python")
        self.assertIsNone(matches(FALLBACK["no HTTPS"]["worker"], await self.worker()))

    async def test_socks_proxy(self):
        case = FALLBACK["SOCKS proxy"]
        await self.settings(**case["settings"])
        self.assertIsNone(matches(case["worker"], await self.worker()))
        row = await self.download()
        # The built-in engine has no SOCKS support either: the row ends before any transfer, never in aria2c.
        self.assertEqual((row["engine"], row["error_code"]), (None, "source_unavailable"))
        self.assertEqual(self.aria.launches, [])

    async def test_http_proxy_becomes_all_proxy(self):
        case = RPC["exchanges"][4]
        await self.settings(**case["settings"])
        self.check_done(await self.download())
        self.assertEqual(self.aria.added()[0][2]["all-proxy"], case["request_options_include"]["all-proxy"])
        self.assertTrue(all(call["method"] != "aria2.addUri" or "header" not in call["params"][2] for call in self.aria.calls))

    async def test_the_file_needs_the_key_in_a_header(self):
        case = FALLBACK["the file needs the key in a header"]
        self.redirect = False
        self.fake.files.contents[(7001, 9001)] = DATA
        self.check_done(await self.download(), case["engine"])
        self.assertEqual(len(self.aria.added()), case["addUri_calls"])
        self.assertIsNone(matches(case["worker"], await self.worker()))

    async def test_crash_mid_transfer_restarts_once(self):
        case = FALLBACK["crash mid-transfer: one restart"]
        self.aria.plans.extend(["dies", "ready"])
        self.check_done(await self.download())
        self.assertEqual(len(self.aria.launches), case["processes_started"])
        self.assertEqual(len(self.aria.added()), 2)

    async def test_second_crash_disables_until_a_settings_change(self):
        case = FALLBACK["second crash inside 10 minutes disables the engine"]
        self.aria.plans.extend(["dies", "dies"])
        self.check_done(await self.download(), "python")
        self.assertIsNone(matches(case["worker"], await self.worker()))
        python_requests = [seen for seen in self.streams if seen["url"] == SIGNED and seen["read"]]
        self.assertNotIn("Range", python_requests[-1]["headers"])
        then = FALLBACK["a settings change re-enables the check"]
        tool = self.tmp / "tools" / "aria2c"
        tool.parent.mkdir()
        tool.write_bytes(b"")
        await self.settings(aria2c_path=str(tool))
        self.assertIsNone((await self.worker())["engine_fallback"])
        self.assertEqual(then["engine"], "aria2")

    async def test_only_an_aria2_setting_clears_the_check(self):
        base = await self.context.settings.get()
        changes = {"download_backend": "python", "aria2c_path": "/opt/aria2c", "proxy_enabled": not base["proxy_enabled"],
                   "proxy_type": "https" if base["proxy_type"] != "https" else "http"}
        for name, value in [("civitai_api_key", "other-key"), *changes.items()]:
            with self.subTest(setting=name):
                await self.engine.fallback(base)
                self.engine.problem, self.engine.crashes, self.engine.found = aria2.CRASHED, [1.0, 2.0], ("/usr/bin/aria2c", None)
                answer = await self.engine.fallback({**base, name: value})
                kept = name not in changes
                self.assertEqual(answer == aria2.CRASHED, kept)
                self.assertEqual(self.engine.crashes, [1.0, 2.0] if kept else [])

    async def test_fallback_discards_a_partial_aria2_file(self):
        case = FALLBACK["fallback discards a partial aria2 file"]
        self.part.write_bytes(b"\0" * MIB)
        self.control.write_text("524288")
        self.put_row(status="paused", bytes_downloaded=524288, aria2_completed=524288, total_bytes=MIB, engine="aria2", file_path=str(self.part)[:-5].replace("\\", "/"),
                     part_path=str(self.part).replace("\\", "/"), control_path=str(self.control).replace("\\", "/"))
        self.engine.which = lambda name: None
        await self.get("/api/lm/downloads/queue/status", download_id="row", status="queued")
        await self.run_worker()
        self.check_done(self.final(await self.history()), case["engine"])
        first = next(seen for seen in self.streams if seen["url"] == SIGNED)
        self.assertNotIn(case["first_request_has_no_header"], first["headers"])

    async def test_aria2_continues_a_builtin_partial_file(self):
        self.part.write_bytes(DATA[:400])
        self.put_row(bytes_downloaded=400, total_bytes=MIB, file_path=str(self.part)[:-5].replace("\\", "/"), part_path=str(self.part).replace("\\", "/"))
        await self.run_worker()
        self.check_done(self.final(await self.history()))
        self.assertEqual(self.aria.downloads, {})
        self.assertEqual(len(self.aria.added()), 1)

    async def test_idle_stop(self):
        gate = asyncio.Event()

        async def sleep(seconds):
            if seconds == aria2.IDLE_SECONDS:
                await gate.wait()
            await self.clock.sleep(seconds)
        self.engine.sleep = sleep
        self.check_done(await self.download())
        process = self.aria.processes[0]
        self.assertIsNone(process.poll())
        self.assertTrue(Path(self.engine.conf).exists())
        gate.set()
        await self.eventually(self.stopped)
        self.assertIn("aria2.shutdown", self.aria.methods())
        self.assertFalse(Path(self.engine.conf).exists())

    async def stopped(self):
        return self.engine.process is None

    async def test_shutdown(self):
        self.aria.plans.append("stays")
        self.aria.hold_at = 524288
        await self.add(model_version_id=7001, download_id="row", model_root=self.L, relative_path="", use_default_paths="false")
        self.dl.held = False
        self.dl.poke()
        await self.eventually(self.half_way)
        start = self.clock()
        await self.dl.close()
        methods = self.aria.methods()
        self.assertLess(methods.index("aria2.forceRemove"), methods.index("aria2.shutdown"))
        self.assertEqual(self.aria.processes[0].signals, ["terminate"])
        self.assertGreaterEqual(self.clock() - start, aria2.STOP_SECONDS - 0.01)
        self.assertFalse(Path(self.engine.conf).exists())
        self.assertTrue(self.part.exists() and self.control.exists())
        row = await asyncio.to_thread(self.dl.store.get, "row")
        self.assertEqual((row["bytes_downloaded"], row["aria2_completed"]), (524288, 524288))



class Settings(AriaCase):
    def sub(self, value):
        return json.loads(json.dumps(value).replace("{H}", str(self.tmp / "home").replace("\\", "/")))

    async def test_endpoint_cases(self):
        (self.tmp / "home" / "tools").mkdir(parents=True)
        for name in ("save the engine", "unknown engine", "relative aria2c path", "a path to another program", "a path that does not exist", "a valid path",
                     "either key from a foreign page"):
            case = ENDPOINTS[name]
            with self.subTest(name=name):
                setup = case.get("setup", "")
                if "run.bat exists" in setup:
                    (self.tmp / "home" / "tools" / "run.bat").write_bytes(b"")
                if "aria2c exists" in setup:
                    (self.tmp / "home" / "tools" / "aria2c").write_bytes(b"")
                before = Path(self.context.settings.path).read_text(encoding="utf-8")
                response, body = await self.call("POST", "/api/lm/settings", json=self.sub(case["request"]["body"]), headers=case["request"].get("headers", {}))
                self.assertEqual(response.status, case["status"], body)
                if "body" in case:
                    self.assertIsNone(matches(case["body"], body))
                if "afterwards" in case:
                    self.assertEqual(Path(self.context.settings.path).read_text(encoding="utf-8"), before)

    async def test_refused_paths(self):
        folder = self.tmp / "folder" / "aria2c"
        folder.mkdir(parents=True)
        other = self.tmp / "curl"
        other.write_bytes(b"")
        link = self.tmp / "aria2c.exe.lnk"
        link.write_bytes(b"")
        for path in ("aria2c", str(folder), str(other), str(link), str(self.tmp / "missing" / "aria2c")):
            with self.subTest(path=path):
                response, body = await self.call("POST", "/api/lm/settings", json={"aria2c_path": path})
                self.assertEqual((response.status, body["code"]), (400, "invalid_parameter"))
        if sys.platform == "win32":
            upper = self.tmp / "ARIA2C.EXE"
            upper.write_bytes(b"")
            response, _ = await self.call("POST", "/api/lm/settings", json={"aria2c_path": str(upper)})
            self.assertEqual(response.status, 200)


@unittest.skipUnless(os.environ.get("MOOBOX_TEST_ARIA2C"), "set MOOBOX_TEST_ARIA2C to an aria2c executable to run the live test")
class Live(DownloadCase):
    """The real aria2c against the loopback file server of tests/loopback_server.py."""

    async def test_download_through_aria2c(self):
        from loopback_server import Server
        from manager.core.provider import AiohttpTransport
        server = Server()
        await server.start()
        self.addAsyncCleanup(server.stop)
        self.sync.transport = AiohttpTransport()
        self.sync.civitai.base = f"{server.api}/api/v1"
        self.dl.base_url, self.dl.allow_loopback = server.api, True
        engine = self.dl.aria2
        engine.clock, engine.sleep = asyncio.get_running_loop().time, asyncio.sleep
        await self.settings(download_backend="aria2", aria2c_path=os.environ["MOOBOX_TEST_ARIA2C"])
        await self.add(model_version_id=7002, download_id="row", model_root=self.L, relative_path="", use_default_paths="false")
        await self.run_worker(wait=60)
        row = self.final(await self.history(), "completed")
        self.assertEqual(row["engine"], "aria2")
        self.assertEqual(Path(row["file_path"]).read_bytes(), CONTENTS["file_a"])
        await engine.close()


if __name__ == "__main__":
    unittest.main()
