import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from manager.core.settings import MASK, SCHEMA, SettingsError, SettingsStore, defaults, public_view, validate_patch


class ValidationTests(unittest.TestCase):
    def test_defaults_pass_their_own_validators(self):
        for key, value in defaults().items():
            self.assertEqual(SCHEMA[key][1](key, value), value, key)

    def test_unknown_key_and_bad_values_are_refused(self):
        for patch_ in ({"nope": 1}, {"download_queue_max_concurrent": 9}, {"download_queue_max_concurrent": True}, {"civitai_host": "x"},
                       {"proxy_port": "70000"}, {"llm_api_base": "ftp://x"}, {"extra_folder_paths": {"other": []}}, {"blur_mature_content": "yes"}, []):
            with self.assertRaises(SettingsError, msg=str(patch_)):
                validate_patch(patch_)

    def test_values_are_cleaned(self):
        cleaned = validate_patch({"download_skip_base_models": [" a ", ""], "proxy_port": " 8080 ", "allowed_hosts": ["Comfy.LAN"], "download_queue_max_concurrent": 3.0})
        self.assertEqual(cleaned, {"download_skip_base_models": ["a"], "proxy_port": "8080", "allowed_hosts": ["comfy.lan"], "download_queue_max_concurrent": 3})

    def test_delete_marker_only_for_proxy_credentials(self):
        self.assertEqual(validate_patch({"proxy_password": "__DELETE__", "proxy_username": "__DELETE__"}), {"proxy_password": "", "proxy_username": ""})
        self.assertEqual(validate_patch({"llm_model": "__DELETE__"}), {"llm_model": "__DELETE__"})

    def test_masked_secret_keeps_the_stored_one(self):
        self.assertEqual(validate_patch({"civitai_api_key": MASK, "llm_model": "m"}), {"llm_model": "m"})

    def test_public_view_hides_every_secret(self):
        view = public_view({**defaults(), "civitai_api_key": "abc", "proxy_password": "pw"})
        for key in ("civitai_api_key", "huggingface_api_key", "llm_api_key", "proxy_password"):
            self.assertNotIn(key, view)
        self.assertEqual((view["civitai_api_key_set"], view["proxy_password_set"], view["llm_api_key_set"]), (True, True, False))


class StoreTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.path = os.path.join(directory.name, "moobox", "settings.json")

    async def test_defaults_without_a_file(self):
        self.assertEqual(await SettingsStore(self.path).get(), defaults())
        self.assertFalse(os.path.exists(self.path))

    async def test_partial_update_keeps_other_values_and_survives_a_restart(self):
        store = SettingsStore(self.path)
        await store.update({"civitai_host": "civitai.red"})
        await store.update({"trash_retention_days": 7, "civitai_api_key": "secret"})
        reloaded = await SettingsStore(self.path).get()
        self.assertEqual((reloaded["civitai_host"], reloaded["trash_retention_days"], reloaded["civitai_api_key"]), ("civitai.red", 7, "secret"))
        self.assertEqual(reloaded["blur_mature_content"], True)

    async def test_a_rejected_patch_saves_nothing(self):
        store = SettingsStore(self.path)
        with self.assertRaises(SettingsError):
            await store.update({"civitai_host": "civitai.red", "download_queue_max_concurrent": 99})
        self.assertEqual((await store.get())["civitai_host"], "civitai.com")
        self.assertFalse(os.path.exists(self.path))

    async def test_write_is_atomic(self):
        store = SettingsStore(self.path)
        await store.update({"llm_model": "one"})
        with patch("manager.core.settings.os.replace", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                await store.update({"llm_model": "two"})
        with open(self.path, encoding="utf-8") as file:
            self.assertEqual(json.load(file), {"llm_model": "one"})
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["settings.json"])
        self.assertEqual((await store.get())["llm_model"], "one")

    async def test_concurrent_updates_do_not_lose_keys(self):
        store = SettingsStore(self.path)
        await asyncio.gather(*(store.update({key: value}) for key, value in (("llm_model", "m"), ("proxy_host", "h"), ("unsorted_fallback_folder", "u"))))
        result = await SettingsStore(self.path).get()
        self.assertEqual((result["llm_model"], result["proxy_host"], result["unsorted_fallback_folder"]), ("m", "h", "u"))

    async def test_unreadable_file_falls_back_to_defaults(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w", encoding="utf-8") as file:
            file.write("{broken")
        self.assertEqual(await SettingsStore(self.path).get(), defaults())


if __name__ == "__main__":
    unittest.main()
