import importlib.util
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from comfy_support import add_comfy_to_path


class Output:
    def __init__(self, *result, ui=None):
        self.result = result
        self.ui = ui


root = Path(__file__).resolve().parents[1]
models = tempfile.mkdtemp()
package = types.ModuleType("moobox_loaders_pack")
package.__path__ = [str(root)]
native = types.ModuleType("nodes")
native.NODE_CLASS_MAPPINGS = {}
paths = types.ModuleType("folder_paths")
paths.get_filename_list = Mock()
paths.get_full_path_or_raise = Mock(side_effect=lambda folder, name: os.path.join(models, name))
api = types.ModuleType("comfy_api.latest")
api.io = types.SimpleNamespace(ComfyNode=object, NodeOutput=Output)
utils = types.ModuleType("comfy.utils")
comfy = types.ModuleType("comfy")
comfy.utils = utils
with patch.dict(sys.modules, {"moobox_loaders_pack": package, "nodes": native, "folder_paths": paths, "comfy_api.latest": api, "comfy": comfy, "comfy.utils": utils}):
    spec = importlib.util.spec_from_file_location("moobox_loaders_pack.loaders", root / "loaders.py")
    loaders = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaders)

ADAPTER = "model.diffusion_model.llm_adapter.blocks.0.cross_attn.q_proj.weight"
BLOCK = "model.diffusion_model.blocks.0.mlp.layer1.weight"


def tearDownModule():
    shutil.rmtree(models)


def write_model(name, keys):
    header = json.dumps({key: {"dtype": "BF16", "shape": [4, 4], "data_offsets": [0, 0]} for key in keys}).encode()
    with open(os.path.join(models, name), "wb") as file:
        file.write(len(header).to_bytes(8, "little") + header)


def read_header(path):
    with open(path, "rb") as file:
        return file.read(int.from_bytes(file.read(8), "little"))


class ModelFilesTests(unittest.TestCase):
    def setUp(self):
        write_model("anima.safetensors", [BLOCK, ADAPTER])
        write_model("cosmos.safetensors", [BLOCK])
        with open(os.path.join(models, "broken.safetensors"), "wb") as file:
            file.write(b"\x01")
        with open(os.path.join(models, "old.ckpt"), "wb") as file:
            file.write(b"pickle")
        paths.get_filename_list.return_value = ["anima.safetensors", "cosmos.safetensors", "broken.safetensors", "old.ckpt"]
        loaders._anima.clear()
        header = patch.object(utils, "safetensors_header", Mock(side_effect=read_header), create=True)
        self.header = header.start()
        self.addCleanup(header.stop)

    def test_anima_is_read_from_the_header_and_cached_until_the_file_changes(self):
        self.assertTrue(loaders.anima_model("anima.safetensors"))
        self.assertTrue(loaders.anima_model("anima.safetensors"))
        self.assertEqual(self.header.call_count, 1)
        write_model("anima.safetensors", [BLOCK, "pad.weight", "more.weight"])
        self.assertFalse(loaders.anima_model("anima.safetensors"))
        self.assertEqual(self.header.call_count, 2)

    def test_other_and_unreadable_models_are_not_anima(self):
        self.assertFalse(loaders.anima_model("cosmos.safetensors"))
        self.assertFalse(loaders.anima_model("broken.safetensors"))
        self.assertFalse(loaders.anima_model("old.ckpt"))

    def test_only_listed_names_in_known_folders_resolve(self):
        self.assertEqual(loaders.model_path("diffusion_models", "anima.safetensors"), os.path.join(models, "anima.safetensors"))
        for folder, name in (("loras", "anima.safetensors"), ("unet", "anima.safetensors"), ("diffusion_models", "..\\secret.safetensors"), ("checkpoints", "missing.safetensors")):
            with self.assertRaises(ValueError, msg=(folder, name)):
                loaders.model_path(folder, name)


class ExecuteTests(unittest.TestCase):
    def setUp(self):
        native.CheckpointLoaderSimple = Mock()
        native.CheckpointLoaderSimple.return_value.load_checkpoint = Mock(return_value=("model", "clip", "vae"))
        native.UNETLoader = Mock()
        native.UNETLoader.return_value.load_unet = Mock(return_value=("unet",))
        native.CLIPLoader = Mock()
        native.CLIPLoader.return_value.load_clip = Mock(return_value=("clip",))
        native.VAELoader = Mock()
        native.VAELoader.return_value.load_vae = Mock(return_value=("vae",))
        aura = Mock()
        aura.return_value.patch_aura = Mock(return_value=("patched",))
        native.NODE_CLASS_MAPPINGS["ModelSamplingAuraFlow"] = aura
        self.aura = aura.return_value.patch_aura

    def test_checkpoint_and_diffusion_model_delegate_to_the_native_loaders(self):
        self.assertEqual(loaders.MooBoxCheckpointLoader.execute("a.safetensors").result, ("model", "clip", "vae"))
        native.CheckpointLoaderSimple.return_value.load_checkpoint.assert_called_once_with("a.safetensors")
        self.assertEqual(loaders.MooBoxDiffusionModelLoader.execute("u.safetensors", "fp8_e4m3fn").result, ("unet",))
        native.UNETLoader.return_value.load_unet.assert_called_once_with("u.safetensors", "fp8_e4m3fn")

    def test_combined_patches_only_what_the_server_reads_as_anima(self):
        with patch.object(loaders, "anima_model", Mock(return_value=True)):
            output = loaders.MooBoxCombinedLoader.execute("anima.safetensors", "default", "qwen.safetensors", "stable_diffusion", "vae.safetensors", "cpu", 2.5, "img_to_img_velocity")
        self.assertEqual(output.result, ("patched", "clip", "vae"))
        self.aura.assert_called_once_with("unet", 2.5, "img_to_img_velocity")
        native.CLIPLoader.return_value.load_clip.assert_called_once_with("qwen.safetensors", "stable_diffusion", "cpu")
        native.VAELoader.return_value.load_vae.assert_called_once_with("vae.safetensors")

    def test_combined_ignores_shift_and_sampling_for_other_models_and_api_defaults(self):
        with patch.object(loaders, "anima_model", Mock(return_value=False)):
            output = loaders.MooBoxCombinedLoader.execute("flux.safetensors", "default", "t5.safetensors", "flux2", "ae.safetensors", shift=9.0)
        self.assertEqual(output.result, ("unet", "clip", "vae"))
        self.aura.assert_not_called()
        native.CLIPLoader.return_value.load_clip.assert_called_once_with("t5.safetensors", "flux2", "default")
        with patch.object(loaders, "anima_model", Mock(return_value=True)):
            loaders.MooBoxCombinedLoader.execute("anima.safetensors", "default", "qwen.safetensors", "stable_diffusion", "vae.safetensors")
        self.aura.assert_called_once_with("unet", 1.73, "flow")


class SchemaTests(unittest.TestCase):
    # Loads loaders.py against the real ComfyUI API: the model fields stay COMBO inputs, so ComfyUI validates them as usual.
    @classmethod
    def setUpClass(cls):
        add_comfy_to_path()
        real_package = types.ModuleType("moobox_real_pack")
        real_package.__path__ = [str(root)]
        with patch.dict(sys.modules, {"moobox_real_pack": real_package}):
            spec = importlib.util.spec_from_file_location("moobox_real_pack.loaders", root / "loaders.py")
            cls.loaders = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.loaders)

    def test_inputs_types_and_advanced_fields(self):
        info = {}
        for node in (self.loaders.MooBoxCheckpointLoader, self.loaders.MooBoxDiffusionModelLoader, self.loaders.MooBoxCombinedLoader):
            schema = node.define_schema()
            info[schema.node_id] = {item.id: item for item in schema.inputs}
            self.assertEqual(schema.category, "MooBox/Loaders")
        combined = info["MooBoxCombinedLoader"]
        self.assertEqual(list(combined), ["unet_name", "weight_dtype", "clip_name", "type", "vae_name", "device", "shift", "sampling"])
        for node_id, field in (("MooBoxCheckpointLoader", "ckpt_name"), ("MooBoxDiffusionModelLoader", "unet_name"), ("MooBoxCombinedLoader", "unet_name")):
            item = info[node_id][field]
            self.assertEqual(item.get_io_type(), "COMBO", node_id)
            self.assertEqual(item.as_dict()["widgetType"], "MOOBOX_MODEL")
        self.assertEqual(info["MooBoxCheckpointLoader"]["ckpt_name"].as_dict()["modelFolder"], "checkpoints")
        self.assertEqual({name for name, item in combined.items() if item.advanced}, {"weight_dtype", "type", "device", "sampling"})
        self.assertTrue(info["MooBoxDiffusionModelLoader"]["weight_dtype"].advanced)
        self.assertEqual((combined["shift"].default, combined["sampling"].default, combined["sampling"].options), (1.73, "flow", ["flow", "img_to_img_velocity"]))


if __name__ == "__main__":
    unittest.main()
