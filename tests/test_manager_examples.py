"""The example files, the static route, the root setting, import, delete, rating, opening the folder and the clean-up."""
import json
import os
import re
import shutil
import unittest
from pathlib import Path

import aiohttp

from examples_support import TREE, ExamplesCase, fixture, media

CASES = fixture("endpoint_cases.json")
CLEANUP = fixture("cleanup_cases.json")


def dig(data, path):
    """`civitai.images[1].nsfwLevel` of a parsed sidecar."""
    for key in path.split("."):
        match = re.fullmatch(r"(\w+)\[(\d+)\]", key)
        data = data[match.group(1)][int(match.group(2))] if match else data[key]
    return data


class Case(ExamplesCase):
    """Runs the requests of one fixture case and checks what it states."""

    def form(self, parts):
        form = aiohttp.FormData(default_to_multipart=True)
        for part in parts:
            if "filename" in part:
                form.add_field(part["name"], media(part["media"], part.get("w", 8), part.get("h", 8), text=part.get("text", "")), filename=part["filename"], content_type="application/octet-stream")
            else:
                form.add_field(part["name"], self.sub(part["value"]))
        return form

    async def send(self, request):
        kwargs = {}
        if "multipart" in request:
            parts = request["multipart"]
            if isinstance(parts, str):
                parts = [{"name": "model_hash", "value": "{a64}"}, *[{"name": "files", "filename": f"{i}.png", "media": "png"} for i in range(51)]]
            kwargs["data"] = self.form(parts)
        elif "json" in request:
            kwargs["json"] = self.sub(request["json"])
        return await self.call(request["method"], self.sub(request["path"]), **kwargs)

    def snapshot(self, paths):
        return {path: Path(self.sub(path)).read_bytes() for path in paths}

    def sidecar(self, path):
        return json.loads(Path(self.sub(path)).read_text(encoding="utf-8"))

    def listing(self, folder):
        path = Path(self.sub(folder))
        return None if not path.exists() else sorted(item.name for item in path.iterdir())

    def check_after(self, case):
        for folder, expected in case.get("files_after", {}).items():
            if expected == "absent" or (isinstance(expected, str) and expected.startswith("absent")):
                self.assertFalse(Path(self.sub(folder)).exists(), folder)
            else:
                names = self.listing(folder)
                patterns = [re.escape(name).replace(re.escape("<id8>"), "[0-9a-f]{8}") for name in self.sub(expected)]
                self.assertEqual(len(names), len(patterns), (folder, names))
                for pattern in patterns:
                    self.assertTrue(any(re.fullmatch(pattern, name) for name in names), (folder, pattern, names))
        for path, expected in case.get("sidecar_after", {}).items():
            data = self.sidecar(path)
            for key, value in expected.items():
                if isinstance(value, str) and value.startswith("<"):
                    continue
                self.assertEqual(dig(data, key), self.sub(value), f"{path} {key}")

    async def run_case(self, case):
        before = self.snapshot(case.get("unchanged", []))
        response, body = await self.send(case["request"])
        self.assertEqual(response.status, case["status"], (case["name"], body))
        self.check(case.get("body", {}), body, exact=case.get("exact", False), bound={"prefix": case["name"] == "rate_to_unrated"})
        if case["status"] >= 400 and "body" in case:
            if case["body"].get("code"):
                self.assertEqual(body["error_code"], case["body"]["code"])
        self.assertEqual(self.snapshot(case.get("unchanged", [])), before)
        self.check_after(case)
        return body


def dynamic(base, group, name, runner, **attributes):
    """One test class per fixture case, so every case starts from a fresh tree."""
    async def test_case(self):
        await runner(self)
    cls = type(f"{group}_{name}", (base,), {"test_case": test_case, "__module__": __name__, **attributes})
    globals()[cls.__name__] = cls
    return cls


# ---------------------------------------------------------------------------- X1, X13, the root setting

def prepare_files(case):
    async def setup(self):
        if case["name"] == "files_name_needing_encoding":
            shutil.copy(f"{self.X}/{'a' * 64}/image_0.jpeg", f"{self.X}/{'a' * 64}/my shot #1.jpeg")
        if case["name"] == "files_root_gone":
            os.rename(self.X, self.X + "_away")
    return setup


async def files_case(self, item):
    await prepare_files(item)(self)
    sha = "a" * 64
    expected = item["body"]
    if isinstance(expected.get("files"), str):
        names = ["custom_abc12345.png", "image_0.jpeg", "image_2.mp4", "image_10.jpeg"]
        if "five" in expected["files"]:
            names.append("my shot #1.jpeg")
        response, body = await self.send(item["request"])
        self.assertEqual(response.status, 200)
        self.assertEqual([entry["name"] for entry in body["files"]], names)
        if "five" in expected["files"]:
            self.assertEqual(body["files"][-1]["path"], f"/example_images_static/{sha}/my%20shot%20%231.jpeg")
        self.assertTrue(all(entry["path"].startswith(f"/example_images_static/{sha}/") for entry in body["files"]))
        return
    await self.run_case({key: value for key, value in item.items() if key != "setup"})


for item in CASES["files"]:
    dynamic(Case, "Files", item["name"], lambda self, item=item: files_case(self, item))


async def not_configured(self):
    spec = CASES["not_configured"]
    await self.call("POST", "/api/lm/settings", json=spec["settings"])
    before = self.tree_files()
    for request in spec["requests"]:
        response, body = await self.send(request)
        self.assertEqual(response.status, spec["status"], request)
        self.check(spec["body"], body, exact=True)
    for item in spec["still_fine"]:
        response, body = await self.send(item["request"])
        self.assertEqual(response.status, item["status"], item["request"])
        if body is not None and "body" in item:
            self.check(item["body"], body)
    self.assertEqual(self.tree_files(), before)
dynamic(Case, "Root", "not_configured", not_configured)


async def static_case(self, item):
    sha = "a" * 64
    if item.get("setup", "").startswith("symbolic link"):
        try:
            os.symlink(f"{self.L}/alpha.safetensors", f"{self.X}/{sha}/link.jpeg")
        except OSError:
            self.skipTest("links cannot be made here")
    headers = item.get("request_headers", {})
    response = await self.client.request(item.get("method", "GET"), self.sub(item["path"]), headers=headers)
    body = await response.read()
    self.assertEqual(response.status, item["status"], item["path"])
    for key, value in item.get("headers", {}).items():
        self.assertEqual(response.headers.get(key), value, key)
    if "body_equals_file" in item:
        self.assertEqual(body, Path(self.sub(item["body_equals_file"])).read_bytes())
    if "body_hex" in item:
        self.assertEqual(body.hex(), item["body_hex"])


for index, item in enumerate(CASES["static"]["cases"]):
    dynamic(Case, "Static", str(index), lambda self, item=item: static_case(self, item))


class StaticMore(Case):
    async def test_new_file_and_a_changed_root_are_served_without_restart(self):
        sha = "b" * 64
        Path(self.X, sha, "image_0.jpeg").write_bytes(media("jpeg"))
        response = await self.client.get(f"/example_images_static/{sha}/image_0.jpeg")
        self.assertEqual(response.status, 200)
        other = Path(self.T, "other_root")
        (other / sha).mkdir(parents=True)
        (other / sha / "image_9.png").write_bytes(media("png"))
        response, body = await self.call("POST", "/api/lm/settings", json={"example_images_path": str(other).replace("\\", "/")})
        self.assertEqual(response.status, 200, body)
        response = await self.client.get(f"/example_images_static/{sha}/image_9.png")
        self.assertEqual(response.status, 200)
        response = await self.client.get(f"/example_images_static/{sha}/image_0.jpeg")
        self.assertEqual(response.status, 404)

    async def test_reads_create_nothing(self):
        before = self.tree_files()
        listing_before = sorted(path.name for path in Path(self.X).iterdir())
        await self.call("GET", f"/api/lm/example-image-files?model_hash={'c' * 64}")
        await self.client.get(f"/example_images_static/{'c' * 64}/image_0.jpeg")
        await self.call("GET", "/api/lm/example-images-status")
        self.assertEqual(self.tree_files(), before)
        self.assertEqual(sorted(path.name for path in Path(self.X).iterdir()), listing_before)

    async def test_no_get_twin_of_a_post(self):
        for path in ("download-example-images", "pause-example-images", "resume-example-images", "stop-example-images", "force-download-example-images", "import-example-images", "delete-example-image",
                     "example-images/set-nsfw-level", "open-example-images-folder", "cleanup-example-image-folders", "usage/record"):
            response, _ = await self.call("GET", f"/api/lm/{path}")
            self.assertIn(response.status, (404, 405), path)


class Settings(Case):
    root_setting = False

    async def test_rows(self):
        for item in CASES["settings_path"]["cases"]:
            value = self.sub(item["value"])
            setup = item.get("setup", "")
            if "readme.txt" in setup:
                Path(self.T, "other").mkdir(exist_ok=True)
                Path(self.T, "other", "readme.txt").write_text("x")
            elif "misc/" in setup:
                shutil.rmtree(Path(self.T, "other"), ignore_errors=True)
                Path(self.T, "other", "misc").mkdir(parents=True)
            elif "{a64}/, " in setup:
                Path(self.T, "fresh", "a" * 64).mkdir(parents=True, exist_ok=True)
                Path(self.T, "fresh", "_deleted").mkdir(exist_ok=True)
                Path(self.T, "fresh", ".hidden").write_text("x")
            elif "empty folder" in setup:
                Path(self.T, "fresh").mkdir(exist_ok=True)
            await self.call("POST", "/api/lm/settings", json={"example_images_path": ""})
            before = (await self.call("GET", "/api/lm/settings"))[1]["settings"]["example_images_path"]
            response, body = await self.call("POST", "/api/lm/settings", json={"example_images_path": value})
            stored = (await self.call("GET", "/api/lm/settings"))[1]["settings"]["example_images_path"]
            if item["ok"]:
                self.assertEqual(response.status, 200, (item, body))
                self.assertEqual(stored, value)
            else:
                self.assertEqual(response.status, 400, (item, body))
                self.assertEqual(body["code"], "invalid_parameter")
                self.assertEqual(stored, before, item)
        self.assertFalse(Path(self.T, "does-not-exist").exists())


class CrossSite(Case):
    async def test_every_post_is_blocked(self):
        spec = CASES["cross_site"]
        before = self.tree_files()
        for entry in spec["requests"]:
            method, path = entry.split(" ", 1)
            response, body = await self.call(method, path, json={}, headers={"X-LM-Client": "", "Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"})
            self.assertEqual(response.status, 403, entry)
            self.assertEqual(body["code"], "csrf_blocked", entry)
        self.assertEqual(self.tree_files(), before)


# ---------------------------------------------------------------------------- X8, X9, X10

async def import_case(self, item):
    if item["name"] == "import_sidecar_unreadable":
        Path(self.L, "alpha.metadata.json").write_text("{not json", encoding="utf-8")
    before_files = self.tree_files()
    body = await self.run_case(item)
    if item["name"] == "import_two":
        regular = self.sidecar("{L}/alpha.metadata.json")["civitai"]
        self.assertEqual(body["regular_images"], regular["images"])
        self.assertEqual(body["custom_images"], regular["customImages"])
        ids = [entry["id"] for entry in body["custom_images"]]
        self.assertEqual(len(set(ids)), 3)
        self.assertEqual(sorted(os.listdir(os.path.join(self.T, "_user", "moobox", "tmp"))) if os.path.isdir(os.path.join(self.T, "_user", "moobox", "tmp")) else [], [])
        stored = [Path(self.X, "a" * 64, entry["name"]) for entry in body["files"]]
        self.assertEqual(stored[0].read_bytes(), media("png", 6, 3))
        self.assertEqual(stored[1].read_bytes(), media("mp4"))
    if item["name"] == "import_to_every_model_of_the_hash":
        copy = self.sidecar("{L}/copies/alpha_copy.metadata.json")["civitai"]["customImages"]
        original = self.sidecar("{L}/alpha.metadata.json")["civitai"]["customImages"]
        self.assertEqual([entry["id"] for entry in original], ["abc12345", copy[0]["id"]])
        self.assertEqual(len(copy), 1)
    if item["status"] != 200 or not item["body"].get("success", True):
        self.assertEqual(self.tree_files(), before_files, "nothing stored")


for item in CASES["import"]:
    dynamic(Case, "Import", item["name"], lambda self, item=item: import_case(self, item), optional=("duplicate",) if item.get("with") == "duplicate" else ())


class ImportMore(Case):
    async def test_extension_follows_the_content_and_the_model_is_untouched(self):
        before = (Path(self.L, "alpha.safetensors").read_bytes(), self.sidecar("{L}/alpha.metadata.json"))
        response, body = await self.call("POST", "/api/lm/import-example-images", data=self.form([{"name": "model_hash", "value": "{a64}"}, {"name": "files", "filename": "x.txt", "media": "png"}]))
        self.assertEqual(response.status, 200)
        after = self.sidecar("{L}/alpha.metadata.json")
        self.assertEqual(Path(self.L, "alpha.safetensors").read_bytes(), before[0])
        self.assertEqual({key: value for key, value in after.items() if key != "civitai"}, {key: value for key, value in before[1].items() if key != "civitai"})

    async def test_oversized_file_is_413_and_leaves_nothing(self):
        from manager.core import examples
        before = self.tree_files()
        old = examples.IMAGE_LIMIT
        examples.IMAGE_LIMIT = 20
        try:
            response, body = await self.call("POST", "/api/lm/import-example-images", data=self.form([{"name": "model_hash", "value": "{a64}"}, {"name": "files", "filename": "big.png", "media": "png", "w": 4, "h": 4}]))
        finally:
            examples.IMAGE_LIMIT = old
        self.assertEqual((response.status, body["code"]), (413, "too_large"))
        self.assertEqual(self.tree_files(), before)
        tmp = os.path.join(self.T + "_user", "moobox", "tmp")
        self.assertEqual(os.listdir(tmp) if os.path.isdir(tmp) else [], [])


async def delete_case(self, item):
    if item["name"] == "delete_entry_without_a_file":
        Path(self.X, "a" * 64, "custom_abc12345.png").unlink()
    body = await self.run_case(item)
    if "then" in item:
        response, again = await self.send(item["then"]["request"])
        self.assertEqual(response.status, item["then"]["status"])
        self.assertEqual(again["code"], item["then"]["body"]["code"])


for item in CASES["delete"]:
    dynamic(Case, "Delete", item["name"], lambda self, item=item: delete_case(self, item))


async def rating_case(self, item):
    sidecar = Path(self.L, "alpha.metadata.json")
    if item["name"] == "rate_same_value_writes_nothing":
        stamp = os.stat(sidecar).st_mtime_ns
        await self.run_case(item)
        self.assertEqual(os.stat(sidecar).st_mtime_ns, stamp)
        return
    await self.run_case(item)


for item in CASES["rating"]:
    dynamic(Case, "Rating", item["name"], lambda self, item=item: rating_case(self, item), optional=("duplicate",) if item.get("with") == "duplicate" else ())


# ---------------------------------------------------------------------------- X11

async def open_case(self, item):
    launched = []
    self.context.detail.locations.launcher = lambda action, path, platform: launched.append(path)
    self.context.detail.locations.can_show = lambda: True
    await self.call("POST", "/api/lm/settings", json=item["settings"])
    headers = {} if item.get("local_request", True) else {"X-Forwarded-For": "10.0.0.5"}
    response, body = await self.call("POST", "/api/lm/open-example-images-folder", json=self.sub(item["json"]), headers=headers)
    self.assertEqual(response.status, item["status"], (item["name"], body))
    self.check(item["body"], body, exact=item.get("exact", False))
    if "launched" in item:
        expected = [] if item["launched"] is None else [self.sub(item["launched"])]
        self.assertEqual([path.replace("\\", "/") for path in launched], expected)
    if item["name"] == "no_folder_yet":
        self.assertFalse(Path(self.X, "c" * 64).exists())


for item in CASES["open_folder"]["cases"]:
    dynamic(Case, "Open", item["name"], lambda self, item=item: open_case(self, item))


# ---------------------------------------------------------------------------- X12

async def cleanup_case(self, item):
    name, sha = item["name"], lambda ch: ch * 64
    X = Path(self.X)
    if name in ("first", "second"):
        (X / "misc").mkdir()
        (X / "misc" / "readme.txt").write_text("x")
    if name == "second":
        await self.call("POST", "/api/lm/cleanup-example-image-folders", json={})
    if name == "folder_with_only_dot_files_is_empty":
        (X / sha("c")).mkdir()
        (X / sha("c") / ".lm-examples-complete").write_text("x")
    if name == "folder_of_an_excluded_model_is_kept":
        (X / sha("d")).mkdir()
        (X / sha("d") / "image_0.jpeg").write_bytes(media("jpeg"))
    if name == "name_taken_in_deleted":
        (X / "_deleted" / sha("9")).mkdir(parents=True)
        (X / "_deleted" / sha("9") / "old.txt").write_text("x")
    if name == "hash_folder_in_upper_case":
        if (X / sha("A")).exists() or sorted(os.listdir(X)).count(sha("a")) and os.path.exists(X / sha("A")):
            self.skipTest("the file system folds case")
        (X / sha("A")).mkdir()
        if not (X / sha("A")).samefile(X / sha("a")):
            (X / sha("A") / "image_0.jpeg").write_bytes(media("jpeg"))
        else:
            self.skipTest("the file system folds case")
    if name == "disabled_other_library_holds_no_models":
        (X / sha("3")).mkdir()
        (X / sha("3") / "image_0.jpeg").write_bytes(media("jpeg"))
    if name == "root_is_gone":
        os.rename(self.X, self.X + "_away")
    if name == "partial":
        real = shutil.move

        def move(source, target):
            if os.path.basename(source) == sha("9"):
                raise PermissionError(13, "Access is denied")
            return real(source, target)
        self.context.examples.mover = move
    if name == "nothing_moved_and_failures":
        def refuse(source, target):
            raise PermissionError(13, "Access is denied")
        self.context.examples.mover = refuse
    count = sum(len(files) for _, _, files in os.walk(self.X)) if name in ("first",) else None
    response, body = await self.call("POST", "/api/lm/cleanup-example-image-folders", json={})
    self.assertEqual(response.status, item["status"], (name, body))
    self.check(item["body"], body, exact=item.get("exact", False))
    if "error_code" in item["body"]:
        self.assertEqual(body["error_code"], item["body"]["code"])
    for folder, expected in item.get("tree_after", {}).items():
        path = Path(self.sub(folder))
        self.assertEqual(sorted(os.listdir(path)), sorted(self.sub(expected)), folder)
    if count is not None:
        self.assertEqual(sum(len(files) for _, _, files in os.walk(self.X)), count)


for item in CLEANUP["cases"]:
    if item["name"] in ("library_never_scanned", "busy_while_downloading"):
        continue
    dynamic(Case, "Cleanup", item["name"], lambda self, item=item: cleanup_case(self, item))


class CleanupMore(Case):
    async def test_never_scanned_library_moves_nothing(self):
        for library in ("loras",):
            connection = self.db()
            connection.execute("UPDATE library_state SET scanned_at = NULL WHERE library = ?", (library,))
            connection.commit()
            connection.close()
        response, body = await self.call("POST", "/api/lm/cleanup-example-image-folders", json={})
        self.assertEqual((response.status, body["code"]), (409, "library_not_scanned"))
        self.assertEqual(sorted(os.listdir(self.X)), [".download_progress.json", "9" * 64, "a" * 64, "b" * 64])

    async def test_busy_while_cleaning(self):
        self.context.examples.cleaning = True
        response, body = await self.call("POST", "/api/lm/cleanup-example-image-folders", json={})
        self.assertEqual((response.status, body["code"], body["error_code"]), (409, "busy", "busy"))

    async def test_failures_of_a_moved_folder_are_forgotten(self):
        connection = self.db()
        connection.execute("INSERT INTO example_failures (sha256, idx, url, reason, at) VALUES (?, 0, 'u', 'HTTP 404', 1)", ("9" * 64,))
        connection.commit()
        connection.close()
        await self.call("POST", "/api/lm/cleanup-example-image-folders", json={})
        connection = self.db()
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM example_failures").fetchone()[0], 0)
        connection.close()


if __name__ == "__main__":
    unittest.main()
