"""The bulk fetch (E3, E4), candidates (E11), the first-run flag, the licence fill (E7), cancel and join. Fake transport and fake clock throughout."""
import asyncio
import json
import sqlite3
import unittest

from library_support import fixture
from manager.fakes import Reply
from sync_support import A, B, C, SyncCase

CASES = {case["name"]: case for case in fixture("endpoint_cases.json", "civitai")["cases"]}
VERSION_2001 = fixture("civitai_api_responses.json", "civitai")["exchanges"]["version_by_id_2001"]["body"]
LINKED = {"civitai": {"id": 5, "modelId": 6}}


def batch(hashes, versions, **kwargs):
    return Reply(200, versions, url_has="model-versions/by-hash", json=hashes, **kwargs)


class FetchAll(SyncCase):
    async def test_fetch_all_case(self):
        await self.settings(enable_civarchive_api=False)
        self.fake.expect(batch([B, C], [VERSION_2001]), "model_1001")
        self.assertEqual((await self.call("GET", "/api/lm/loras/fetch-progress"))[1]["status"], "idle")
        response, body = await self.post("loras/fetch-all-civitai", {})
        case = CASES["fetch_all"]
        for key, value in case["body"].items():
            self.assertEqual(body[key], value, key)
        progress = (await self.call("GET", "/api/lm/loras/fetch-progress"))[1]
        for key, value in case["progress_after"].items():
            self.assertEqual(progress[key], value, key)
        self.assertEqual(self.sidecar("fennec_style_v1")["civitai"]["id"], 2001)
        self.assertEqual(self.sidecar("fennec_style_v1")["metadata_source"], "civitai_api")
        self.assertFalse(self.sidecar_file("homemade").exists())
        self.assertEqual((await self.call("GET", "/api/lm/metadata-fetch-candidates"))[1]["counts"]["loras"], 0)

    async def test_nothing_to_do(self):
        for stem in ("fennec_style_v1", "homemade"):
            self.write_sidecar(stem, LINKED)
        await self.rescan()
        response, body = await self.post("loras/fetch-all-civitai", {})
        self.assertEqual((body["total"], body["processed"], body["cancelled"]), (0, 0, False))
        self.assertEqual(self.fake.requests, [])

    async def test_archive_fallback_for_unmatched_hashes(self):
        self.fake.expect(batch([B, C], [VERSION_2001]), "model_1001", "civarchive:by_hash_found")
        response, body = await self.post("loras/fetch-all-civitai", {})
        self.assertEqual((body["updated"], body["not_found_count"]), (2, 0))
        self.assertEqual(self.sidecar("homemade")["metadata_source"], "civarchive")

    async def test_pacing_and_batches(self):
        count = 250
        connection = sqlite3.connect(self.context.library.database.path)
        for index in range(count):
            path = self.lib / f"m{index:03d}.safetensors"
            path.write_bytes(bytes(10))
            stat = path.stat()
            connection.execute("INSERT OR REPLACE INTO hashes VALUES (?, ?, ?, ?)", (f"{self.L}/m{index:03d}.safetensors", stat.st_size, stat.st_mtime_ns, f"{index:064x}"))
        connection.commit()
        connection.close()
        (self.lib / "fennec_style_v1.safetensors").unlink()
        (self.lib / "homemade.safetensors").unlink()
        await self.rescan()
        hashes = [f"{index:064x}" for index in range(count)]

        def versions(group):
            return [{"id": 10 + int(h, 16), "modelId": 100 + int(h, 16) % 3, "name": "v", "files": [{"hashes": {"SHA256": h.upper()}}], "images": []} for h in group]
        models = [Reply(200, {"id": 100 + n, "name": "m", "modelVersions": []}, url_has=f"models/{100 + n}") for n in range(3)]
        self.fake.expect(batch(hashes[:100], versions(hashes[:100])), *models[:0], batch(hashes[100:200], versions(hashes[100:200])), batch(hashes[200:], versions(hashes[200:])))
        # the three model lookups come first in the run: one per distinct model id, before any write
        self.fake.script.clear()
        self.fake.expect(batch(hashes[:100], versions(hashes[:100])), batch(hashes[100:200], versions(hashes[100:200])), batch(hashes[200:], versions(hashes[200:])), *models)
        response, body = await self.post("loras/fetch-all-civitai", {})
        self.assertEqual((body["total"], body["processed"], body["updated"], body["not_found_count"], body["skipped_count"]), (250, 250, 250, 0, 1))
        self.assertEqual(len(self.fake.requests), 6)
        starts = self.fake.times
        self.assertTrue(all(later - earlier >= 0.25 - 1e-9 for earlier, later in zip(starts, starts[1:])), starts)

    async def test_429_in_the_middle_waits_and_resumes(self):
        await self.settings(enable_civarchive_api=False)
        shots = []
        real = self.clock.sleep

        async def spy(seconds):
            shots.append(self.sync.progress("loras"))
            await real(seconds)
        self.sync.requester.sleep = spy
        self.fake.expect(Reply(429, {}, {"Retry-After": "3"}, url_has="by-hash"), batch([B, C], [VERSION_2001]), "model_1001")
        response, body = await self.post("loras/fetch-all-civitai", {})
        self.assertEqual((body["updated"], body["not_found_count"]), (1, 1))
        waiting = [shot for shot in shots if shot["status"] == "waiting"]
        self.assertTrue(waiting and waiting[0]["retry_after"] == 3, shots)

    async def test_five_429_in_a_row(self):
        self.fake.expect(*[Reply(429, {}, {"Retry-After": "1"}, url_has="by-hash")] * 5)
        response, body = await self.post("loras/fetch-all-civitai", {})
        self.assertEqual((response.status, body["code"]), (429, "rate_limited"))
        self.fake.script.clear()
        self.fake.expect(batch([B, C], [VERSION_2001]), "model_1001", *[Reply(429, {}, {"Retry-After": "1"}, url_has="civarchive")] * 5)
        response, body = await self.post("loras/fetch-all-civitai", {})
        self.assertEqual((response.status, body["stopped"], body["processed"], body["updated"]), (200, "rate_limited", 1, 1))
        self.assertEqual((await self.call("GET", "/api/lm/loras/fetch-progress"))[1]["status"], "stopped")

    async def test_cancel_task_stops_the_run(self):
        shots = []
        real = self.clock.sleep

        async def spy(seconds):
            if not shots:
                shots.append(self.clock.t)
                await self.post("loras/cancel-task", {})
            await real(seconds)
        self.sync.requester.sleep = spy
        self.fake.expect(Reply(429, {}, {"Retry-After": "100"}, url_has="by-hash"))
        response, body = await self.post("loras/fetch-all-civitai", {})
        self.assertEqual((response.status, body["cancelled"]), (200, True))
        self.assertLessEqual(self.clock.t - shots[0], 1.5)
        self.assertEqual((await self.call("GET", "/api/lm/loras/fetch-progress"))[1]["status"], "cancelled")
        self.assertFalse(self.sidecar_file("fennec_style_v1").exists())

    async def test_second_request_joins_the_run(self):
        pending = []
        real = self.clock.sleep

        async def spy(seconds):
            if not pending:
                pending.append(asyncio.ensure_future(self.post("loras/fetch-all-civitai", {})))
            await real(seconds)
        self.sync.requester.sleep = spy
        await self.settings(enable_civarchive_api=False)
        self.fake.expect(Reply(429, {}, {"Retry-After": "2"}, url_has="by-hash"), batch([B, C], [VERSION_2001]), "model_1001")
        first = (await self.post("loras/fetch-all-civitai", {}))[1]
        second = (await pending[0])[1]
        self.assertNotIn("joined", first)
        self.assertEqual((second["joined"], second["updated"], second["total"]), (True, first["updated"], first["total"]))
        self.assertEqual(len([r for r in self.fake.requests if r["method"] == "POST"]), 2)

    async def test_a_disabled_library(self):
        response, body = await self.post("other/fetch-civitai", {"file_path": self.path("homemade")})
        self.assertEqual((response.status, body["code"]), (404, "not_found"))


class Candidates(SyncCase):
    async def count(self):
        return (await self.call("GET", "/api/lm/metadata-fetch-candidates"))[1]["counts"]

    async def test_rules(self):
        self.assertEqual(await self.count(), {"loras": 2, "checkpoints": 0, "embeddings": 0})
        self.write_sidecar("homemade", {"exclude": True})
        await self.rescan()
        self.assertEqual((await self.count())["loras"], 1)
        self.write_sidecar("homemade", {"skip_metadata_refresh": True})
        await self.rescan()
        self.assertEqual((await self.count())["loras"], 1)
        self.write_sidecar("homemade", {"metadata_source": "openmodeldb"})
        await self.rescan()
        self.assertEqual((await self.count())["loras"], 1)
        self.write_sidecar("homemade", {"metadata_source": "civarchive"})
        await self.rescan()
        self.assertEqual((await self.count())["loras"], 2)
        self.write_sidecar("homemade", {"from_civitai": False, "last_checked_at": self.clock.wall() - 86400})
        await self.rescan()
        self.assertEqual((await self.count())["loras"], 1)
        (self.lib / "homemade.metadata.json").unlink()
        (self.lib / "sub").mkdir()
        (self.lib / "fennec_style_v1.safetensors").replace(self.lib / "sub" / "fennec_style_v1.safetensors")
        await self.rescan()
        self.assertEqual((await self.count())["loras"], 2)
        await self.settings(metadata_refresh_skip_paths=["sub"])
        self.assertEqual((await self.count())["loras"], 1)
        await self.settings(metadata_refresh_skip_paths=[self.L + "/sub/"])
        self.assertEqual((await self.count())["loras"], 1)
        await self.settings(metadata_refresh_skip_paths=["subx"])
        self.assertEqual((await self.count())["loras"], 2)
        await self.settings(enable_other_models=True)
        self.assertIn("other", await self.count())


class PromptFlag(SyncCase):
    async def flag(self):
        return (await self.call("GET", "/api/lm/settings"))[1]["settings"]["bulk_fetch_prompt_pending"]

    async def test_set_after_first_scan_and_sticks_when_cleared(self):
        self.assertTrue(await self.flag())
        await self.settings(bulk_fetch_prompt_pending=False)
        await self.rescan()
        await self.call("POST", "/api/lm/first-scan/start", json={})
        await self.wait_idle()
        self.assertFalse(await self.flag())


class NoCandidatesFlag(SyncCase):
    extra_sidecars = {"fennec_style_v1": LINKED, "homemade": LINKED}

    async def test_flag_stays_off(self):
        self.assertFalse((await self.call("GET", "/api/lm/settings"))[1]["settings"]["bulk_fetch_prompt_pending"])


class Licences(SyncCase):
    extra_sidecars = {"homemade": {"civitai": {"id": 77, "modelId": 9999}, "model_name": "Edited", "last_checked_at": 5.0}}

    async def test_licence_fill(self):
        before = self.sidecar("fennec_style_v2")
        self.fake.expect("model_1001", "model_404")
        response, body = await self.post("loras/updates/fetch-missing-license", {})
        expected = CASES["licences"]["body"]
        self.assertEqual(body["updated"], [{"modelId": 1001, "filePath": self.path("fennec_style_v2")}])
        self.assertEqual((body["missingModelIds"], body["errors"]), (expected["missingModelIds"], []))
        after = self.sidecar("fennec_style_v2")
        self.assertEqual(after["civitai"]["model"], {"allowNoCredit": True, "allowCommercialUse": ["Image", "RentCivit"], "allowDerivatives": True, "allowDifferentLicense": False})
        self.assertEqual({k: v for k, v in after.items() if k != "civitai"}, {k: v for k, v in before.items() if k != "civitai"})
        self.assertEqual(self.sidecar("homemade")["last_checked_at"], 5.0)
        self.fake.requests.clear()
        self.fake.expect("model_404")
        again = (await self.post("loras/updates/fetch-missing-license", {}))[1]
        self.assertEqual(again["updated"], [])
        self.assertEqual([r["url"] for r in self.fake.requests], ["https://civitai.com/api/v1/models/9999"])

    async def test_two_files_of_one_model_cost_one_request(self):
        self.write_sidecar("homemade", {"civitai": {"id": 2001, "modelId": 1001}})
        await self.rescan()
        self.fake.expect("model_1001")
        body = (await self.post("loras/updates/fetch-missing-license", {}))[1]
        self.assertEqual(len(body["updated"]), 2)
        self.assertEqual(len(self.fake.requests), 1)

    async def test_stops_with_an_error_when_nothing_was_updated(self):
        self.fake.expect(*["rate_limited_429_with_header@models/"] * 5)
        response, body = await self.post("loras/updates/fetch-missing-license", {})
        self.assertEqual((response.status, body["code"]), (429, "rate_limited"))


if __name__ == "__main__":
    unittest.main()
