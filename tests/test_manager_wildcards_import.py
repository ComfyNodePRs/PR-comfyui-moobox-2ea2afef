"""C7 imports wildcard packs (wildcard_cases.json `import`)."""
import unittest
from pathlib import Path

from filelibs_support import FileLibraryCase, fixture, zip_bytes

CASES = fixture("wildcard_cases.json", "bridge")["import"]["cases"]
BOUNDARY = "moobox-test-boundary"


class Import(FileLibraryCase):
    async def send(self, case):
        """The body a browser sends: the file name as written, in quotes (aiohttp's own client would percent-encode it)."""
        lines = []
        for part in case["parts"]:
            data = zip_bytes(part["zip"]) if "zip" in part else part["text"].encode("utf-8")
            lines += [f"--{BOUNDARY}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{part['filename']}\"\r\nContent-Type: application/octet-stream\r\n\r\n".encode(), data, b"\r\n"]
        if not case["parts"]:
            lines.append(f"--{BOUNDARY}\r\nContent-Disposition: form-data; name=\"note\"\r\n\r\nnothing\r\n".encode())
        lines.append(f"--{BOUNDARY}--\r\n".encode())
        headers = {key: value or "" for key, value in case.get("headers", {}).items()}
        headers["Content-Type"] = f"multipart/form-data; boundary={BOUNDARY}"
        return await self.call("POST", "/api/lm/wildcards/import", data=b"".join(lines), headers=headers)

    async def test_cases(self):
        for case in CASES:
            with self.subTest(case["name"]):
                if "settings" in case:
                    await self.post("settings", case["settings"])
                before = sorted(path.name for path in Path(self.C).iterdir())
                response, body = await self.send(case)
                self.assertEqual(response.status, case["status"], f"{case['name']}: {body}")
                self.contains(case.get("body_exact", case.get("body")), body, case["name"], exact="body_exact" in case)
                for name, text in case.get("stored", {}).items():
                    self.assertEqual(Path(self.C, name).read_text(encoding="utf-8"), text)
                for name in case.get("not_stored", []):
                    self.assertFalse(Path(self.C, name).exists(), name)
                if response.status != 200:
                    self.assertEqual(sorted(path.name for path in Path(self.C).iterdir()), before, case["name"])
                if "total 8" in case.get("then", ""):
                    self.assertEqual((await self.get("wildcards/list"))[1]["total"], 8)
                if "settings" in case:
                    await self.post("settings", {"wildcard_path": self.C})
        self.assertEqual(list(Path(self.context.detail.tmp_dir).iterdir()), [])

    async def test_an_imported_pack_is_inactive_even_where_an_old_activation_was_kept(self):
        await self.post("wildcards/activate", {"file_path": "{C}/comments.txt"})
        Path(self.C, "comments.txt").unlink()
        await self.get("wildcards/scan")
        response, body = await self.send({"parts": [{"filename": "comments.txt", "text": "back\n"}]})
        self.assertEqual(response.status, 200, body)
        self.assertEqual((body["resources"][0]["file_path"], body["resources"][0]["active"]), (f"{self.C}/comments.txt", False))

    async def test_a_file_over_the_limit_is_413(self):
        from manager.http import wildcard_routes
        limit = wildcard_routes.MAX_PACK
        wildcard_routes.MAX_PACK = 4
        self.addCleanup(setattr, wildcard_routes, "MAX_PACK", limit)
        response, body = await self.send({"parts": [{"filename": "big.txt", "text": "a\nb\nc\n"}]})
        self.assertEqual((response.status, body["code"]), (413, "too_large"))
        self.assertFalse(Path(self.C, "big.txt").exists())


if __name__ == "__main__":
    unittest.main()
