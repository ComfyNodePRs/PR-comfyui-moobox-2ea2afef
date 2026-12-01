"""The one-time import of the earlier manager's settings and usage. Fixtures are built here; no real user folder is read or changed."""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from manager import make_context  # noqa: E402
from manager.core import legacy  # noqa: E402

SHA = hashlib.sha256(b"fixture").hexdigest()
OLD_SETTINGS = {
    "civitai_api_key": "key-from-the-old-manager",
    "default_lora_root": "/old/loras",
    "display_density": "medium",
    "download_queue_max_concurrent": 4,
    "update_channel": "nightly",
    "sidecar_storage_mode": "centralized",
    "not_a_setting": 1,
    "mature_blur_level": "not a level",
    "folder_paths": {"loras": ["/comfy/loras", "/old/extra_loras"], "checkpoints": ["/old/checkpoints"]},
    "extra_folder_paths": {"loras": ["/old/more_loras"], "unet": [], "embeddings": []},
}
OLD_USAGE = {"loras": {SHA: {"total": 7, "history": {"2026-11-01": 3, "2026-11-02": 4}}}, "checkpoints": {}, "embeddings": {}, "total_executions": 11}


def old_folder(root: Path, name: str, settings=OLD_SETTINGS, usage=OLD_USAGE) -> str:
    folder = root / name
    (folder / "stats").mkdir(parents=True)
    if settings is not None:
        (folder / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    if usage is not None:
        (folder / "stats" / "lora_manager_stats.json").write_text(json.dumps(usage), encoding="utf-8")
    return str(folder)


def tree_bytes(folder: str) -> dict:
    return {str(path): path.read_bytes() for path in Path(folder).rglob("*") if path.is_file()}


class Paths(unittest.TestCase):
    def test_folders_per_platform_newest_name_first(self):
        self.assertEqual(legacy.default_dirs({"LOCALAPPDATA": "C:/Users/a/AppData/Local"}, "win32"), [os.path.join("C:/Users/a/AppData/Local", "MooBox-LM"), os.path.join("C:/Users/a/AppData/Local", "ComfyUI-LoRA-Manager")])
        self.assertEqual(legacy.default_dirs({"HOME": "/home/a"}, "linux")[0], os.path.join("/home/a", ".config", "MooBox-LM"))
        self.assertEqual(legacy.default_dirs({"HOME": "/home/a", "XDG_CONFIG_HOME": "/x"}, "linux")[1], os.path.join("/x", "ComfyUI-LoRA-Manager"))
        self.assertEqual(legacy.default_dirs({"HOME": "/Users/a"}, "darwin")[0], os.path.join("/Users/a", "Library", "Application Support", "MooBox-LM"))


class Patch(unittest.TestCase):
    def test_known_valid_unset_settings_only(self):
        patch = legacy.settings_patch(OLD_SETTINGS, {"display_density": "high"}, lambda name: ["/comfy/loras"] if name == "loras" else [])
        self.assertEqual(patch["civitai_api_key"], "key-from-the-old-manager")
        self.assertEqual(patch["update_channel"], "nightly")
        self.assertNotIn("display_density", patch)  # already set by the user
        for dropped in ("sidecar_storage_mode", "not_a_setting", "mature_blur_level"):
            self.assertNotIn(dropped, patch)

    def test_folders_comfyui_does_not_list_become_extra_folders(self):
        patch = legacy.settings_patch(OLD_SETTINGS, {}, lambda name: ["/comfy/loras"] if name == "loras" else [])
        self.assertEqual(patch["extra_folder_paths"], {"loras": ["/old/more_loras", "/old/extra_loras"], "checkpoints": [], "unet": [], "embeddings": []} | {"checkpoints": ["/old/checkpoints"]})

    def test_a_file_that_is_no_object_gives_nothing(self):
        self.assertEqual(legacy.settings_patch([1], {}, lambda name: []), {})


class Import(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)
        self.user = str(self.tmp / "user")
        self.context = make_context(self.user, lambda name: ["/comfy/loras"] if name == "loras" else [])
        self.addAsyncCleanup(self.context.library.close)
        self.folder = os.path.join(self.user, "moobox")

    async def run_import(self, dirs):
        await legacy.import_once(self.folder, dirs, self.context.settings, self.context.usage, self.context.library.folders)

    async def counts(self):
        def work(connection):
            return [tuple(row) for row in connection.execute("SELECT library, sha256, count FROM usage")]
        return await self.context.library.read(work)

    async def test_settings_and_usage_arrive_once_and_the_old_files_stay_as_they_were(self):
        newer = old_folder(self.tmp, "MooBox-LM")
        older = old_folder(self.tmp, "ComfyUI-LoRA-Manager", settings={"civitai_api_key": "other"}, usage={})
        before = {**tree_bytes(newer), **tree_bytes(older)}
        await self.run_import([newer, older])
        settings = await self.context.settings.get()
        self.assertEqual((settings["civitai_api_key"], settings["update_channel"], settings["download_queue_max_concurrent"]), ("key-from-the-old-manager", "nightly", 4))
        self.assertEqual(settings["sidecar_storage_mode"], "alongside")
        self.assertEqual(await self.counts(), [("loras", SHA, 7)])
        self.assertTrue(os.path.exists(os.path.join(self.folder, legacy.MARKER)))
        self.assertEqual({**tree_bytes(newer), **tree_bytes(older)}, before)

    async def test_a_second_run_changes_nothing(self):
        folder = old_folder(self.tmp, "MooBox-LM")
        await self.run_import([folder])
        await self.context.settings.update({"update_channel": "stable"})
        await self.run_import([folder])
        self.assertEqual((await self.context.settings.get())["update_channel"], "stable")
        self.assertEqual(await self.counts(), [("loras", SHA, 7)])

    async def test_usage_is_not_counted_twice_even_without_the_marker(self):
        folder = old_folder(self.tmp, "MooBox-LM")
        await self.run_import([folder])
        os.remove(os.path.join(self.folder, legacy.MARKER))
        await self.run_import([folder])
        self.assertEqual(await self.counts(), [("loras", SHA, 7)])

    async def test_without_an_old_folder_nothing_happens_and_no_marker_is_left(self):
        await self.run_import([str(self.tmp / "missing")])
        self.assertFalse(os.path.exists(os.path.join(self.folder, legacy.MARKER)))
        self.assertEqual((await self.context.settings.get())["update_channel"], "stable")

    async def test_unreadable_files_are_skipped(self):
        folder = old_folder(self.tmp, "MooBox-LM", settings=None, usage=None)
        (Path(folder) / "settings.json").write_text("{broken", encoding="utf-8")
        await self.run_import([folder])
        self.assertEqual(await self.counts(), [])
        self.assertEqual((await self.context.settings.get())["update_channel"], "stable")


if __name__ == "__main__":
    unittest.main()
