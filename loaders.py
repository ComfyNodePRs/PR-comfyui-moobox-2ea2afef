from __future__ import annotations

import json
import os
import struct

import comfy.utils
import folder_paths
import nodes
from comfy_api.latest import io

from .logic import is_anima, listed_name

MODEL_FOLDERS = ("checkpoints", "diffusion_models")


def model_path(folder: str, name: str) -> str:
    if folder not in MODEL_FOLDERS:
        raise ValueError(f"Unknown model folder: {folder}")
    return folder_paths.get_full_path_or_raise(folder, listed_name(name, folder_paths.get_filename_list(folder)))


# Header classifications by path, valid while size and mtime are unchanged; memory only.
_anima: dict[str, tuple[tuple[int, int], bool]] = {}


def anima_model(name: str) -> bool:
    path = model_path("diffusion_models", name)
    if not path.lower().endswith(".safetensors"):
        return False
    stat = os.stat(path)
    key = (stat.st_size, stat.st_mtime_ns)
    cached = _anima.get(path)
    if cached is None or cached[0] != key:
        try:
            header = comfy.utils.safetensors_header(path)
            tensors = json.loads(header) if header else {}
        except (OSError, struct.error, ValueError):
            tensors = {}
        cached = _anima[path] = (key, is_anima(tensors))
    return cached[1]


class MooBoxCheckpointLoader(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="MooBoxCheckpointLoader",
            display_name="Load Checkpoint (MooBox)",
            category="MooBox/Loaders",
            description="Load Checkpoint with a preview of each checkpoint in the list.",
            inputs=[io.Combo.Input("ckpt_name", options=folder_paths.get_filename_list("checkpoints"), tooltip="The name of the checkpoint (model) to load.",
                                   extra_dict={"widgetType": "MOOBOX_MODEL", "modelFolder": "checkpoints"})],
            outputs=[io.Model.Output("MODEL"), io.Clip.Output("CLIP"), io.Vae.Output("VAE")],
        )

    @classmethod
    def execute(cls, ckpt_name):
        return io.NodeOutput(*nodes.CheckpointLoaderSimple().load_checkpoint(ckpt_name))


class MooBoxDiffusionModelLoader(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="MooBoxDiffusionModelLoader",
            display_name="Load Diffusion Model (MooBox)",
            category="MooBox/Loaders",
            description="Load Diffusion Model with a preview of each model in the list.",
            inputs=[
                io.Combo.Input("unet_name", options=folder_paths.get_filename_list("diffusion_models"), extra_dict={"widgetType": "MOOBOX_MODEL", "modelFolder": "diffusion_models"}),
                io.Combo.Input("weight_dtype", options=nodes.UNETLoader.INPUT_TYPES()["required"]["weight_dtype"][0], advanced=True),
            ],
            outputs=[io.Model.Output("MODEL")],
        )

    @classmethod
    def execute(cls, unet_name, weight_dtype):
        return io.NodeOutput(nodes.UNETLoader().load_unet(unet_name, weight_dtype)[0])


class MooBoxCombinedLoader(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="MooBoxCombinedLoader",
            display_name="Load Combined (MooBox)",
            category="MooBox/Loaders",
            description="Load Diffusion Model, Load CLIP and Load VAE in one node. An Anima model also gets Model Sampling AuraFlow with shift and sampling.",
            inputs=[
                io.Combo.Input("unet_name", options=folder_paths.get_filename_list("diffusion_models"), extra_dict={"widgetType": "MOOBOX_MODEL", "modelFolder": "diffusion_models"}),
                io.Combo.Input("weight_dtype", options=nodes.UNETLoader.INPUT_TYPES()["required"]["weight_dtype"][0], advanced=True),
                io.Combo.Input("clip_name", options=folder_paths.get_filename_list("text_encoders")),
                io.Combo.Input("type", options=nodes.CLIPLoader.INPUT_TYPES()["required"]["type"][0], advanced=True),
                io.Combo.Input("vae_name", options=nodes.VAELoader.vae_list(nodes.VAELoader)),
                io.Combo.Input("device", options=["default", "cpu"], optional=True, advanced=True),
                io.Float.Input("shift", default=1.73, min=0.0, max=100.0, step=0.01, optional=True, tooltip="Model Sampling AuraFlow shift. Only shown and used for Anima models."),
                io.Combo.Input("sampling", options=["flow", "img_to_img_velocity"], default="flow", optional=True, advanced=True, tooltip="Model Sampling AuraFlow sampling. Only shown and used for Anima models."),
            ],
            outputs=[io.Model.Output("MODEL"), io.Clip.Output("CLIP"), io.Vae.Output("VAE")],
        )

    # The server reads the model header itself: the editor's hidden shift and sampling never patch a model that is not Anima.
    @classmethod
    def execute(cls, unet_name, weight_dtype, clip_name, type, vae_name, device="default", shift=1.73, sampling="flow"):
        model = nodes.UNETLoader().load_unet(unet_name, weight_dtype)[0]
        if anima_model(unet_name):
            model = nodes.NODE_CLASS_MAPPINGS["ModelSamplingAuraFlow"]().patch_aura(model, shift, sampling)[0]
        clip = nodes.CLIPLoader().load_clip(clip_name, type, device)[0]
        return io.NodeOutput(model, clip, nodes.VAELoader().load_vae(vae_name)[0])
