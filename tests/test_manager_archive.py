"""The metadata archive status, the usable check, the provider in the lookup chain, the download from the configured address and the removal.
The transport is the strict fake and every download answer is scripted; no test can reach the network."""
import asyncio
import io
import json
import logging
import os
import sqlite3
import sys
import zipfile
from collections import deque
from pathlib import Path
from unittest import mock

from archive_support import HIT, ROWS, SCHEMA, answer, build_archive
from library_support import fixture, matches
from sync_support import B, SyncCase
from wait_support import until

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from manager.core import archive as archive_module  # noqa: E402
from manager.core.provider import ConnectionFailure  # noqa: E402
from manager.fakes import Reply  # noqa: E402

ENDPOINTS = {case["name"]: case for case in fixture("endpoint_cases.json", "archive")["cases"]}
CHAINS = fixture("chain_cases.json", "archive")["cases"]
DOWNLOADS = {case["name"]: case for case in fixture("download_cases.json", "archive")["cases"]}
URL = "https://mirror.example/civitai.sqlite"
FOREIGN = {"Sec-Fetch-Site": "cross-site", "Origin": "https://evil.example"}


class ArchiveCase(SyncCase):
    """The loras library of SyncCase with `homemade` hashed to the archive's file 0A1B..; download answers come from `self.streams`."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.remember("homemade", HIT)
        await self.rescan()
        self.archive = self.context.sync.archive
        self.folder = Path(self.archive.folder)
        self.A = str(self.folder).replace("\\", "/")
        self.dl = self.context.downloads
        self.dl.sleep = self.clock.sleep
        self.free = 100 << 30
        self.dl.free_space = lambda path: self.free
        self.streams = deque()

        async def stream(method, url, headers, proxy, header_timeout=30):
            self.fake.requests.append({"method": method, "url": url, "headers": dict(headers), "json": None, "timeout": header_timeout, "proxy": proxy})
            assert self.streams, f"unexpected download request: {url}"
            item = self.streams.popleft()
            if isinstance(item, Exception):
                raise item
            return item
        self.fake.stream = stream
        self.valid = build_archive(self.tmp / "valid.sqlite")

    def place(self, data: bytes) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / "civitai.sqlite"
        path.write_bytes(data)
        return path

    def stored_settings(self) -> dict:
        return json.loads((Path(self.archive.folder).parent / "settings.json").read_text(encoding="utf-8"))

    async def status(self) -> dict:
        response, body = await self.call("GET", "/api/lm/metadata-archive-status")
        self.assertEqual(response.status, 200, body)
        return body

    async def download(self, download_id="metadata_archive_1", headers=None):
        path = "/api/lm/download-metadata-archive" + (f"?download_id={download_id}" if download_id else "")
        response = await self.client.request("POST", path, json={}, headers=headers or {"X-LM-Client": "lm-ui"})
        return response, await response.json()

    async def remove(self, headers=None):
        response = await self.client.request("POST", "/api/lm/remove-metadata-archive", json={}, headers=headers or {"X-LM-Client": "lm-ui"})
        return response, await response.json()

    def check(self, expected, actual, name):
        problem = matches(json.loads(json.dumps(expected).replace("{A}", self.A)), actual)
        self.assertIsNone(problem, (name, problem, actual))


class Status(ArchiveCase):
    async def test_endpoint_cases(self):
        body = await self.status()
        self.assertEqual(body, json.loads(json.dumps(ENDPOINTS["status without a file"]["body_exact"]).replace("{A}", self.A)))
        path = self.place(self.valid)
        body = await self.status()
        self.check({**ENDPOINTS["status with a valid file, setting off"]["body"], "databaseSize": len(self.valid)}, body, "valid")
        self.assertEqual(len(self.valid), 20480)
        path.write_bytes(b"not a sqlite")
        self.check(ENDPOINTS["status with a file that is no archive"]["body"], await self.status(), "text")
        path.unlink()
        await self.settings(enable_metadata_archive_db=True)
        before = (self.folder.parent / "settings.json").read_bytes()
        self.check(ENDPOINTS["status with the setting on and no file"]["body"], await self.status(), "on without file")
        self.assertEqual((self.folder.parent / "settings.json").read_bytes(), before)
        self.assertTrue(self.stored_settings()["enable_metadata_archive_db"])
        self.place(self.valid)
        self.assertEqual(((await self.status())["isAvailable"], (await self.status())["isEnabled"]), (True, True))
        await self.settings(metadata_archive_url=URL)
        self.check(ENDPOINTS["status with an address configured"]["body"], await self.status(), "address")

    async def test_usable_check_cases(self):
        variants = {
            "exact tables": {},
            "extra table and extra columns": {"extra": True},
            "model_files missing": {"without_table": "model_files"},
            "a column missing": {"without_column": ("model_versions", "data")},
            "no index on model_files.sha256": {"index": False},
        }
        for item in SCHEMA["usable_check_cases"]:
            if item["name"] in variants:
                data = build_archive(self.tmp / "variant.sqlite", **variants[item["name"]])
            else:
                data = b"" if item["file"] == "0 bytes" else b"some text bytes"
            self.place(data)
            body = await self.status()
            self.assertEqual(body["isAvailable"], item["isAvailable"], item["name"])
            if "problem" in item:
                self.assertEqual(body["problem"], item["problem"], item["name"])
            if item["name"] == "empty file":
                self.assertEqual(body["problem"], "The file is not an SQLite database.")

    async def test_a_copied_file_is_found_and_a_replaced_file_checked_again(self):
        self.assertFalse((await self.status())["isAvailable"])
        path = self.place(self.valid)
        self.assertTrue((await self.status())["isAvailable"])
        broken = build_archive(self.tmp / "broken.sqlite", without_table="models")
        path.write_bytes(broken)
        os.utime(path, (1_700_000_000, 1_700_000_000))
        self.assertEqual((await self.status())["problem"], "The archive has no table models.")
        self.place(self.valid)
        self.assertIsNone((await self.status())["problem"])

    async def test_the_status_writes_nothing(self):
        await self.settings(enable_metadata_archive_db=True)
        path = self.place(self.valid)
        stamp, settings = path.stat().st_mtime_ns, (self.folder.parent / "settings.json").read_bytes()
        await self.status()
        await self.status()
        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), (self.valid, stamp))
        self.assertEqual(sorted(entry.name for entry in self.folder.iterdir()), ["civitai.sqlite"])
        self.assertEqual((self.folder.parent / "settings.json").read_bytes(), settings)

    def test_the_page_does_not_promise_lookups_while_the_gate_is_closed(self):
        messages = (Path(__file__).resolve().parents[1] / "ui" / "src" / "i18n" / "b2bMessages.ts").read_text(encoding="utf-8")
        texts = {key: next(line for line in messages.splitlines() if line.strip().startswith(f"'{key}'"))
                 for key in ("archive.hint", "archive.downloadMessage", "set.enable_metadata_archive_db.hint")}
        self.assertFalse(archive_module.VERIFIED, "the gate is open: restore the texts that promise lookups and drop this test")
        for key, line in texts.items():
            self.assertIn("do not use it yet", line, key)
        self.assertNotIn("enabled", next(line for line in messages.splitlines() if line.strip().startswith("'archive.downloaded'")))


class Lookups(ArchiveCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.place(self.valid)

    def lookup(self, case):
        if "by_hash" in case:
            return self.archive.by_hash(case["by_hash"])
        if "by_version" in case:
            return self.archive.by_version(case["by_version"])
        return self.archive.by_model(case["by_model"])

    def test_records_from_the_rows(self):
        self.archive.state()
        self.archive.by_version(2001)
        for case in ROWS["lookups"]:
            statements = []
            self.archive.connection.set_trace_callback(statements.append)
            found = self.lookup(case)
            if case.get("result") == "not found":
                self.assertIsNone(found, case["name"])
            else:
                self.assertIsNotNone(found, case["name"])
                self.assertIsNone(matches(case["version"], found[0]), (case["name"], found[0]))
                if "model" in case:
                    self.assertIsNone(matches(case["model"], found[1]), (case["name"], found[1]))
            if "queries" in case:
                self.assertEqual(len(statements), case["queries"], case["name"])
            if "probes" in case:
                self.assertIn(f"sha256 IN ('{case['probes'][0]}', '{case['probes'][1]}')", statements[0])
                self.assertNotRegex(" ".join(statements), r"(?i)(lower|upper|like)\s*\(\s*sha256")

    def test_without_an_index_no_hash_query_is_made(self):
        self.place(build_archive(self.tmp / "plain.sqlite", index=False))
        self.archive.state()
        self.assertIsNotNone(self.archive.by_version(2002))
        statements = []
        self.archive.connection.set_trace_callback(statements.append)
        self.assertIsNone(self.archive.by_hash(HIT.lower()))
        self.assertEqual(statements, [])
        self.assertIsNotNone(self.archive.by_version(2002))

    def test_the_connection_is_read_only(self):
        self.archive.by_version(2001)
        with self.assertRaises(sqlite3.OperationalError):
            self.archive.connection.execute("CREATE TABLE written (a)")

    def test_a_slow_query_is_stopped_as_not_found(self):
        path = self.folder / "civitai.sqlite"
        connection = sqlite3.connect(path)
        connection.executemany("INSERT INTO model_versions (id, model_id, name, position, data) VALUES (?, 101, 'filler', ?, '{}')", [(9000 + n, 100 + n) for n in range(5000)])
        connection.commit()
        connection.close()
        with mock.patch.object(archive_module, "QUERY_SECONDS", -1), self.assertLogs(archive_module.log, "WARNING") as logs:
            self.assertIsNone(self.archive.by_model(101))
        self.assertEqual(len(logs.output), 1)
        self.assertIn("interrupted", logs.output[0])
        self.assertEqual(self.archive.by_model(101)[0]["id"], 2002)

    async def test_lookups_never_change_the_file(self):
        path = self.folder / "civitai.sqlite"
        stamp = path.stat().st_mtime_ns
        for case in ROWS["lookups"]:
            self.lookup(case)
        await self.settings(enable_metadata_archive_db=True)
        with mock.patch.object(archive_module, "VERIFIED", True):
            self.fake.expect(Reply(404, {"error": "Model not found"}, url_has=HIT), Reply(404, {}, url_has="civarchive.com"))
            response, body = await self.post("loras/fetch-civitai", {"file_path": self.path("homemade")})
            self.assertTrue(body["success"], body)
        await self.status()
        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), (self.valid, stamp))
        self.assertEqual(sorted(entry.name for entry in self.folder.iterdir()), ["civitai.sqlite"])


class ChainCase(ArchiveCase):
    """chain_cases.json: `homemade` is in the archive, `fennec_style_v1` (hash B) is not."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.place(self.valid)
        real = self.archive.by_hash

        def spy(sha):
            self.fake.requests.append({"method": "SQL", "url": "archive_db", "headers": {}})
            return real(sha)
        self.archive.by_hash = spy

    def asked(self, since):
        names = []
        for request in self.fake.requests[since:]:
            url = request["url"]
            name = "archive_db" if url == "archive_db" else "civarchive" if "civarchive.com" in url else "civitai"
            if not names or names[-1] != name:
                names.append(name)
        return names

    def script(self, providers, sha, url_part):
        civitai = providers.get("civitai")
        if civitai == "hit":
            version = {"id": 5001, "modelId": 5000, "name": "civ", "baseModel": "SDXL 1.0", "model": {"name": "From Civitai", "type": "LORA"},
                       "files": [{"name": "x.safetensors", "hashes": {"SHA256": sha.upper()}}], "images": []}
            self.fake.expect(Reply(200, version, url_has=sha), Reply(200, {"id": 5000, "name": "From Civitai"}, url_has="models/5000"))
        elif civitai == "miss":
            self.fake.expect(Reply(404, {"error": "Model not found"}, url_has=url_part))
        elif civitai == "unavailable":
            self.fake.expect(ConnectionFailure("a"), ConnectionFailure("b"), ConnectionFailure("c"))
        elif civitai == "rate_limited":
            self.fake.expect(Reply(429, {}, {"Retry-After": "17"}, url_has=url_part))
        if "civarchive" in providers and providers["civarchive"] != "skip":
            if providers["civarchive"] == "hit":
                body = {"data": {"version": {"id": 6001, "name": "archived", "files": [{"name": "y.safetensors", "sha256": sha}]}, "model": {"id": 6000, "name": "On CivArchive"}}}
                self.fake.expect(Reply(200, body, url_has="civarchive.com/api/sha256/"))
            else:
                self.fake.expect(Reply(404, {"error": "x"}, url_has="civarchive.com/api/sha256/"))

    async def run_case(self, case):
        providers = case["providers"]
        stem = "homemade" if providers.get("archive_db") == "hit" else "fennec_style_v1"
        sha = HIT.lower() if stem == "homemade" else B
        settings = {"enable_metadata_archive_db": True, "enable_civarchive_api": True, "metadata_provider_order": case.get("order", "civitai_archive_sqlite"), **case.get("settings", {})}
        await self.settings(**settings)
        if case.get("archive") == "missing":
            (self.folder / "civitai.sqlite").unlink()
        if case.get("civitai_deleted") == "unchanged":
            self.write_sidecar(stem, {"file_name": stem, "civitai_deleted": True})
            await self.rescan()
        network = {name: providers[name] for name in ("civitai", *case.get("asked", [])) if name in providers and name != "archive_db"}
        body = case.get("body", {})
        self.script(network, sha, f"model-versions/{body['model_version_id']}" if "model_version_id" in body else f"models/{body['model_id']}" if "route" in case else sha)
        since = len(self.fake.requests)
        with mock.patch.object(archive_module, "VERIFIED", case.get("gate", True)):
            if case.get("route") == "relink-civitai":
                response, body = await self.post("loras/relink-civitai", {"file_path": self.path("homemade"), **case["body"]})
                stem = "homemade"
            else:
                response, body = await self.post("loras/fetch-civitai", {"file_path": self.path(stem)})
        self.assertFalse(self.fake.script, case["name"])
        if "asked" in case:
            self.assertEqual(self.asked(since), case["asked"], case["name"])
        self.assertEqual(response.status, case.get("status", 200), (case["name"], body))
        if "code" in case:
            self.assertEqual(body["code"], case["code"], case["name"])
        if "body" in case and "route" not in case:
            self.assertIsNone(matches(case["body"], body), (case["name"], body))
        sidecar = self.sidecar(stem) if self.sidecar_file(stem).exists() else {}
        if "source" in case:
            self.assertEqual(sidecar["metadata_source"], case["source"], case["name"])
        if case.get("civitai_deleted") is True:
            self.assertTrue(sidecar["civitai_deleted"], case["name"])
        if case.get("civitai_deleted") == "unchanged":
            self.assertTrue(sidecar["civitai_deleted"], case["name"])
        if "version_id_used" in case:
            self.assertEqual(sidecar["civitai"]["id"], case["version_id_used"], case["name"])
        if case.get("route") and "model_version_id" in case["body"]:
            self.assertEqual(sidecar["civitai"]["id"], case["body"]["model_version_id"], case["name"])
        return sidecar


class Chain(ChainCase):
    pass


def chain_test(case):
    async def run(self):
        await self.run_case(case)
    return run


for _case in CHAINS:
    setattr(Chain, "test_" + _case["name"].replace(" ", "_").replace(":", "").replace(",", "").replace("(", "").replace(")", ""), chain_test(_case))


class ChainDetails(ChainCase):
    async def test_an_archive_hit_after_a_civitai_miss_is_merged_like_any_record(self):
        await self.settings(enable_metadata_archive_db=True, enable_civarchive_api=False)
        self.fake.expect(Reply(404, {"error": "Model not found"}, url_has=HIT.lower()))
        with mock.patch.object(archive_module, "VERIFIED", True):
            response, body = await self.post("loras/fetch-civitai", {"file_path": self.path("homemade")})
        data = self.sidecar("homemade")
        self.assertEqual((data["model_name"], data["base_model"], data["civitai"]["id"], data["civitai"]["trainedWords"]), ("Sample Style", "SDXL 1.0", 2001, ["smpl style"]))
        self.assertEqual((data["civitai"]["creator"], data["tags"], data["from_civitai"]), ({"username": "sample_author", "image": None}, ["style", "sample"], True))
        self.assertEqual(body["metadata"]["model_name"], "Sample Style")

    async def test_a_5xx_counts_as_an_outage(self):
        await self.settings(enable_metadata_archive_db=True)
        self.fake.expect(*[Reply(502, {}, url_has=HIT.lower())] * 3)
        with mock.patch.object(archive_module, "VERIFIED", True):
            response, body = await self.post("loras/fetch-civitai", {"file_path": self.path("homemade")})
        self.assertEqual((response.status, self.sidecar("homemade")["metadata_source"]), (200, "archive_db"))

    async def test_bulk_fetch_asks_the_archive_in_its_place(self):
        await self.settings(enable_metadata_archive_db=True, enable_civarchive_api=False)
        self.fake.expect(Reply(200, [], url_has="model-versions/by-hash"))
        with mock.patch.object(archive_module, "VERIFIED", True):
            response, body = await self.post("loras/fetch-all-civitai", {})
        self.assertEqual((body["updated"], body["not_found_count"]), (1, 1), body)
        self.assertEqual(self.sidecar("homemade")["metadata_source"], "archive_db")
        self.assertFalse(self.fake.script)

    async def test_relink_keeps_the_model_check(self):
        await self.settings(enable_metadata_archive_db=True)
        self.fake.expect(Reply(404, {"error": "x"}, url_has="model-versions/2001"))
        with mock.patch.object(archive_module, "VERIFIED", True):
            response, body = await self.post("loras/relink-civitai", {"file_path": self.path("homemade"), "model_id": 999, "model_version_id": 2001})
        self.assertEqual((response.status, body["code"]), (400, "version_mismatch"))


class Downloads(ArchiveCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await self.settings(metadata_archive_url=URL)

    def files(self):
        return sorted(entry.name for entry in self.folder.iterdir()) if self.folder.exists() else []

    async def test_no_address_and_bad_ids(self):
        await self.settings(metadata_archive_url="")
        case = DOWNLOADS["no address configured"]
        response, body = await self.download()
        self.assertEqual(response.status, case["status"])
        self.assertIsNone(matches(case["body"], body), body)
        self.assertIn(self.A, body["error"])
        await self.settings(metadata_archive_url=URL)
        for download_id in ("", "a/b", "x" * 81):
            response, body = await self.download(download_id)
            self.assertEqual((response.status, body["code"]), (400, "invalid_parameter"), download_id)
        self.assertEqual(self.fake.requests, [])

    async def test_a_bare_sqlite_file(self):
        case = DOWNLOADS["a bare SQLite file"]
        self.streams.append(answer(200, self.valid, {"Content-Length": str(len(self.valid))}))
        response, body = await self.download()
        self.assertEqual(response.status, 200, body)
        self.assertIsNone(matches(case["body"], body), body)
        self.assertEqual(self.files(), ["civitai.sqlite"])
        self.assertEqual((self.folder / "civitai.sqlite").read_bytes(), self.valid)
        self.assertTrue(self.stored_settings()["enable_metadata_archive_db"])
        headers = self.fake.requests[-1]["headers"]
        for name in case["request_headers_absent"]:
            self.assertNotIn(name, headers)
        self.assertEqual(headers["Accept-Encoding"], "identity")
        self.assertTrue(headers["User-Agent"].startswith("MooBox-LM/"))
        status = await self.status()
        self.assertEqual((status["isAvailable"], status["isEnabled"]), (True, True))

    async def test_the_api_key_is_never_sent(self):
        await self.settings(civitai_api_key="secret-key", huggingface_api_key="hf-key")
        self.streams.append(answer(302, headers={"Location": "https://cdn.example/f/civitai.sqlite?sig=SIGNED"}))
        self.streams.append(answer(200, self.valid))
        response, body = await self.download()
        self.assertEqual(response.status, 200, body)
        self.assertTrue(all("Authorization" not in request["headers"] and "Cookie" not in request["headers"] for request in self.fake.requests))

    def zipped(self, members):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
            for name, data in members:
                bundle.writestr(name, data)
        return buffer.getvalue()

    async def test_zip_files(self):
        self.streams.append(answer(200, self.zipped([("civitai/civitai.sqlite", self.valid), ("README.txt", b"read me")])))
        response, body = await self.download()
        self.assertEqual(response.status, 200, body)
        self.assertEqual(self.files(), ["civitai.sqlite"])
        self.assertEqual((self.folder / "civitai.sqlite").read_bytes(), self.valid)
        (self.folder / "civitai.sqlite").unlink()
        self.streams.append(answer(200, self.zipped([("../../evil.sqlite", self.valid)])))
        response, body = await self.download("metadata_archive_2")
        self.assertEqual(response.status, 200, body)
        self.assertEqual(self.files(), ["civitai.sqlite"])
        self.assertEqual([*self.tmp.rglob("evil.sqlite"), *self.folder.parent.parent.rglob("evil.sqlite")], [])
        for members in ([("notes.txt", b"notes")], [("a.db", self.valid), ("b.sqlite3", self.valid)]):
            self.streams.append(answer(200, self.zipped(members)))
            response, body = await self.download("metadata_archive_3")
            self.assertEqual((response.status, body["code"]), (502, "invalid_archive"), members[0][0])
            self.assertEqual(self.files(), ["civitai.sqlite"])
        self.streams.append(answer(200, b"PK\x03\x04 broken zip"))
        response, body = await self.download("metadata_archive_4")
        self.assertEqual((response.status, body["code"]), (502, "invalid_archive"))

    async def test_a_zip_larger_than_the_free_space_is_refused(self):
        self.streams.append(answer(200, self.zipped([("civitai.sqlite", self.valid)])))
        self.free = (1 << 30) + len(self.valid) - 1
        response, body = await self.download()
        self.assertEqual((response.status, body["code"]), (507, "disk_full"))
        self.assertEqual(self.files(), ["civitai.sqlite.part"])

    async def test_invalid_answers_leave_the_old_archive(self):
        self.place(self.valid)
        await self.settings(enable_metadata_archive_db=False)
        case = DOWNLOADS["an invalid file leaves the old archive and the setting"]
        self.streams.append(answer(200, build_archive(self.tmp / "partial.sqlite", without_table="model_files")))
        response, body = await self.download()
        self.assertEqual(response.status, case["status"])
        self.assertIsNone(matches(case["body"], body), body)
        self.assertEqual((self.folder / "civitai.sqlite").read_bytes(), self.valid)
        self.assertFalse(self.stored_settings()["enable_metadata_archive_db"])
        case = DOWNLOADS["an HTML page"]
        self.streams.append(answer(200, b"<!doctype html><title>Sign in</title>", case["transport"][0]["headers"]))
        response, body = await self.download("metadata_archive_2")
        self.assertEqual((response.status, body["code"]), (502, "invalid_archive"))
        self.assertEqual(self.files(), ["civitai.sqlite"])

    async def test_resume_after_a_broken_connection(self):
        size = len(self.valid)
        self.streams.append(answer(200, self.valid, {"Content-Length": str(size), "ETag": '"v1"'}, cut=400))
        self.streams.append(answer(206, self.valid[400:], {"Content-Range": f"bytes 400-{size - 1}/{size}", "Content-Length": str(size - 400)}))
        response, body = await self.download()
        self.assertEqual(response.status, 200, body)
        self.assertEqual((self.fake.requests[-1]["headers"]["Range"], self.fake.requests[-1]["headers"]["If-Range"]), ("bytes=400-", '"v1"'))
        self.assertEqual((self.folder / "civitai.sqlite").read_bytes(), self.valid)

    async def test_a_part_of_an_earlier_attempt_is_resumed(self):
        self.streams.append(answer(200, self.valid, {"Content-Length": str(len(self.valid)), "ETag": '"v1"'}, cut=1000))
        self.streams.extend(ConnectionFailure("down") for _ in range(5))
        response, body = await self.download()
        self.assertEqual((response.status, body["code"]), (503, "source_unavailable"), body)
        self.assertEqual(self.files(), ["civitai.sqlite.part", "civitai.sqlite.part.etag"])
        self.assertEqual((self.folder / "civitai.sqlite.part").stat().st_size, 1000)
        self.streams.append(answer(206, self.valid[1000:], {"Content-Range": f"bytes 1000-{len(self.valid) - 1}/{len(self.valid)}"}))
        response, body = await self.download("metadata_archive_2")
        self.assertEqual(response.status, 200, body)
        self.assertEqual((self.fake.requests[-1]["headers"]["Range"], self.fake.requests[-1]["headers"]["If-Range"]), ("bytes=1000-", '"v1"'))
        self.assertEqual(self.files(), ["civitai.sqlite"])

    async def test_a_kept_part_without_an_etag_starts_again(self):
        self.streams.append(answer(200, self.valid, {"Content-Length": str(len(self.valid))}, cut=1000))
        self.streams.extend(ConnectionFailure("down") for _ in range(5))
        response, body = await self.download()
        self.assertEqual((response.status, body["code"]), (503, "source_unavailable"), body)
        self.assertEqual(self.files(), ["civitai.sqlite.part"])
        self.streams.append(answer(200, self.valid, {"Content-Length": str(len(self.valid))}))
        response, body = await self.download("metadata_archive_2")
        self.assertEqual(response.status, 200, body)
        self.assertNotIn("Range", self.fake.requests[-1]["headers"])
        self.assertEqual((self.folder / "civitai.sqlite").read_bytes(), self.valid)

    async def test_redirects(self):
        records = []
        handler = logging.Handler(logging.DEBUG)
        handler.emit = records.append
        logging.getLogger().addHandler(handler)
        self.addCleanup(logging.getLogger().removeHandler, handler)
        self.streams.append(answer(302, headers={"Location": "https://cdn.example/f/civitai.sqlite?sig=SIGNED"}))
        self.streams.append(answer(200, self.valid))
        response, body = await self.download()
        self.assertEqual(response.status, 200, body)
        self.assertEqual(self.fake.requests[-1]["url"], "https://cdn.example/f/civitai.sqlite?sig=SIGNED")
        self.assertFalse([record for record in records if "SIGNED" in record.getMessage()])
        self.assertNotIn("SIGNED", json.dumps(body))
        self.streams.append(answer(302, headers={"Location": "http://cdn.example/civitai.sqlite"}))
        response, body = await self.download("metadata_archive_2")
        self.assertEqual((response.status, body["code"]), (502, "source_error"))
        await self.settings(metadata_archive_url="http://192.168.1.10:8000/civitai.sqlite")
        self.streams.append(answer(302, headers={"Location": "https://cdn.example/civitai.sqlite"}))
        self.streams.append(answer(200, self.valid))
        response, body = await self.download("metadata_archive_3")
        self.assertEqual(response.status, 200, body)
        self.assertEqual(self.fake.requests[-2]["url"], "http://192.168.1.10:8000/civitai.sqlite")

    async def test_errors_of_the_address(self):
        self.streams.append(answer(404))
        response, body = await self.download()
        self.assertEqual((response.status, body["code"]), (404, "source_not_found"))
        self.streams.append(answer(401))
        response, body = await self.download("metadata_archive_2")
        self.assertEqual((response.status, body["code"]), (401, "source_unauthorized"))
        self.streams.append(answer(429, headers={"Retry-After": "30"}))
        response, body = await self.download("metadata_archive_3")
        self.assertEqual((response.status, body["code"]), (429, "rate_limited"))
        self.assertEqual(self.dl.gate.remaining(), 0)
        self.free = 1_000_000
        response, body = await self.download("metadata_archive_4")
        self.assertEqual((response.status, body["code"]), (507, "disk_full"))
        self.free = 2 << 30
        self.streams.append(answer(200, b"", {"Content-Length": "5000000000"}))
        response, body = await self.download("metadata_archive_5")
        self.assertEqual((response.status, body["code"]), (507, "disk_full"))
        self.assertFalse(self.streams)

    async def test_a_running_download_holds_the_other_requests(self):
        release = asyncio.Event()
        self.streams.append(answer(200, bytes(1000), {"Content-Length": "1000"}, hold=(400, release)))
        first = asyncio.create_task(self.download())
        await until(lambda: (self.dl.progress("metadata_archive_1") or {}).get("bytes_downloaded") == 400)
        response, body = await self.call("GET", "/api/lm/download-progress/metadata_archive_1")
        self.check(DOWNLOADS["progress while it runs"]["body"], body, "progress")
        self.assertNotIn("stage", body)
        response, body = await self.download("metadata_archive_2")
        self.assertEqual((response.status, body["code"]), (409, "busy"))
        response, body = await self.remove()
        self.assertEqual((response.status, body["code"]), (409, "busy"))
        self.assertEqual(self.dl.live, {})
        release.set()
        response, body = await first
        self.assertEqual((response.status, body["code"]), (502, "invalid_archive"))
        response, body = await self.call("GET", "/api/lm/download-progress/metadata_archive_1")
        self.assertEqual((body["status"], body["bytes_downloaded"]), ("failed", 1000))
        self.assertEqual(self.files(), [])

    async def test_the_address_is_checked_when_saved(self):
        case = DOWNLOADS["address with credentials is refused when saved"]
        for value in (case["request"]["body"]["metadata_archive_url"], "https://user@mirror.example/x", "ftp://mirror.example/x", "https://" + "a" * 2000, "https://[bad/x"):
            response, body = await self.call("POST", "/api/lm/settings", json={"metadata_archive_url": value})
            self.assertEqual((response.status, body["code"]), (case["status"], case["body"]["code"]), value)
        response, body = await self.call("GET", "/api/lm/settings")
        self.assertEqual(body["settings"]["metadata_archive_url"], URL)

    async def test_foreign_pages_are_refused(self):
        for name, run in (("download from a foreign page", lambda: self.download("x", FOREIGN)), ("remove from a foreign page", lambda: self.remove(FOREIGN))):
            response, body = await run()
            self.assertEqual(response.status, 403, name)
            self.assertIsNone(matches(ENDPOINTS[name]["body"], body), body)
        self.assertEqual(self.fake.requests, [])


class Remove(ArchiveCase):
    async def test_remove(self):
        self.place(self.valid)
        (self.folder / "civitai.sqlite.part").write_bytes(b"part")
        (self.folder / "civitai.sqlite.part.etag").write_text('"v1"')
        (self.folder / "civitai.sqlite.unpack").write_bytes(b"unpack")
        (self.folder / "notes.txt").write_text("mine")
        await self.settings(enable_metadata_archive_db=True)
        response, body = await self.remove()
        self.assertEqual(response.status, 200)
        self.assertIsNone(matches(ENDPOINTS["remove"]["body"], body), body)
        self.assertEqual(sorted(entry.name for entry in self.folder.iterdir()), ["notes.txt"])
        self.assertFalse(self.stored_settings()["enable_metadata_archive_db"])
        response, body = await self.remove()
        self.assertEqual((response.status, body["success"]), (200, True))

    async def test_remove_while_the_provider_has_the_file_open(self):
        self.place(self.valid)
        self.assertIsNotNone(await asyncio.to_thread(self.archive.by_version, 2001))
        self.assertIsNotNone(self.archive.connection)
        response, body = await self.remove()
        self.assertEqual(response.status, 200, body)
        self.assertEqual((self.archive.connection, list(self.folder.iterdir())), (None, []))
        self.assertFalse((await self.status())["isAvailable"])
