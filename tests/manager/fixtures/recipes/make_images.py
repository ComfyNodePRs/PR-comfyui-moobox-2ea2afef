"""Writes the test images of this folder into images/. Run: python tests/manager/fixtures/recipes/make_images.py

Needs Pillow only. Every text below is synthetic; the chunk and tag
layout follows the external formats the recipe import reads. Re-running overwrites the files; their
bytes may differ between Pillow versions, the embedded texts do not. analysis_images.json describes each file.
"""
import json
import struct
from pathlib import Path

from PIL import Image
from PIL.PngImagePlugin import PngInfo

OUT = Path(__file__).parent / "images"
AA, C0 = "aa" * 32, "c0" * 32

A1111 = (
    "a cozy cabin in the snowy woods, <lora:film_grain:0.8>, <lora:Detail-Tweaker:0.5>, <lora:ghost_v3:1.2>\n"
    "Negative prompt: blurry, lowres\n"
    "Steps: 30, Sampler: DPM++ 2M, Schedule type: Karras, CFG scale: 7, Seed: 42, Size: 832x1216, Model hash: c0c0c0c0c0, "
    'Model: base_xl, Clip skip: 2, Denoising strength: 0.4, Lora hashes: "film_grain: a1a1a1a1a1a1, ghost_v3: 0123456789ab", Version: v1.9.4'
)
ITXT = "雪の小屋, masterpiece\nNegative prompt: 低品質\nSteps: 12, Sampler: Euler, CFG scale: 1, Seed: 9007199254740993, Size: 64x96, Version: ComfyUI"
RECIPE = {
    "title": "film_grain-0.80", "base_model": "SDXL 1.0",
    "loras": [{"file_name": "film_grain", "hash": AA, "strength": 0.8, "modelVersionId": 111, "modelName": "Film Grain", "modelVersionName": "v2"}],
    "gen_params": {"prompt": "a lighthouse at dusk", "negative_prompt": "blurry", "steps": 24, "cfg_scale": 4.5, "seed": 1234, "clip_skip": 2,
                   "sampler": "Euler a Karras", "size": "64x96"},
    "tags": [],
    "checkpoint": {"type": "checkpoint", "modelId": 50, "modelVersionId": 5, "name": "Base XL", "version": "v1.0", "modelName": "Base XL",
                   "modelVersionName": "v1.0", "hash": C0, "file_name": "base_xl", "baseModel": "SDXL 1.0"},
}
MOOBOX = (
    "a lighthouse at dusk\nNegative prompt: blurry\n"
    "Steps: 24, Sampler: Euler a Karras, CFG scale: 4.5, Seed: 1234, Size: 64x96, Clip skip: 2, engine: ComfyUI, Model hash: C0C0C0C0C0, "
    'Model: base_xl, Hashes: {"model":"C0C0C0C0C0","LORA:film_grain":"AAAAAAAAAA"}, Version: ComfyUI, '
    'Civitai resources: [{"air":"urn:air:sdxl:checkpoint:civitai:50@5","versionName":"v1.0"},{"weight":0.8,"air":"urn:air:sdxl:lora:civitai:11@111","versionName":"v2"}]'
    f" \n Recipe metadata: {json.dumps(RECIPE)}"
)
RESOURCES = (
    "a red fox in tall grass\nNegative prompt: text\n"
    "Steps: 28, Sampler: Euler a, CFG scale: 6.5, Seed: 77, Size: 64x64, Model hash: C0C0C0C0C0, Model: base_xl, "
    'Hashes: {"model":"C0C0C0C0C0","LORA:film_grain":"AAAAAAAAAA"}, Version: ComfyUI, '
    'Civitai resources: [{"type":"lora","weight":0.7,"modelVersionId":222,"modelVersionName":"v1"},'
    '{"weight":0.8,"air":"urn:air:sdxl:lora:civitai:11@111","versionName":"v2"}]'
)
GRAPH = {
    "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "base_xl.safetensors"}},
    "2": {"class_type": "LoraLoader", "inputs": {"lora_name": "styles\\detail_tweaker.safetensors", "strength_model": 0.6, "strength_clip": 0.6, "model": ["1", 0], "clip": ["1", 1]}},
    "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "castle on a hill", "clip": ["2", 1]}},
    "4": {"class_type": "CLIPTextEncode", "inputs": {"text": "text, watermark", "clip": ["2", 1]}},
    "5": {"class_type": "EmptyLatentImage", "inputs": {"width": 512, "height": 768, "batch_size": 1}},
    "6": {"class_type": "KSampler", "inputs": {"seed": 7, "steps": 20, "cfg": 5.5, "sampler_name": "euler", "scheduler": "normal", "denoise": 1.0,
                                               "model": ["2", 0], "positive": ["3", 0], "negative": ["4", 0], "latent_image": ["5", 0]}},
    "7": {"class_type": "VAEDecode", "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
    "8": {"class_type": "SaveImage", "inputs": {"filename_prefix": "ComfyUI", "images": ["7", 0]}},
}
WORKFLOW = {"last_node_id": 8, "last_link_id": 9, "nodes": [{"id": 8, "type": "SaveImage"}], "links": [], "version": 0.4}


def exif(parameters: str = "", tags: dict[int, str] | None = None, little: bool = False) -> bytes:
    """An EXIF block (the Exif header plus a big-endian TIFF): ASCII tags in IFD0 and, for `parameters`, a UserComment (0x9286) in the Exif IFD.

    `little` only changes the byte order of the UTF-16 text inside the UserComment, not of the TIFF block.
    """
    def ifd(entries, offset):
        start, table, data = offset + 2 + 12 * len(entries) + 4, struct.pack(">H", len(entries)), b""
        for tag, kind, payload in entries:
            count = len(payload) // (4 if kind == 4 else 1)
            if len(payload) <= 4:
                table += struct.pack(">HHI", tag, kind, count) + payload.ljust(4, b"\0")
            else:
                table += struct.pack(">HHII", tag, kind, count, start + len(data))
                data += payload + b"\0" * (len(payload) % 2)
        return table + b"\0\0\0\0" + data

    entries = [(tag, 2, value.encode("utf-8") + b"\0") for tag, value in sorted((tags or {}).items())]
    if not parameters:
        return b"Exif\0\0MM\0\x2a" + struct.pack(">I", 8) + ifd(entries, 8)
    entries.append((0x8769, 4, b"\0\0\0\0"))
    first = ifd(entries, 8)
    entries[-1] = (0x8769, 4, struct.pack(">I", 8 + len(first)))
    comment = b"UNICODE\0" + parameters.encode("utf-16le" if little else "utf-16be")
    return b"Exif\0\0MM\0\x2a" + struct.pack(">I", 8) + ifd(entries, 8) + ifd([(0x9286, 7, comment)], 8 + len(first))


def picture(width: int, height: int, colour) -> Image.Image:
    image = Image.new("RGB", (width, height), colour)
    image.putpixel((0, 0), (255, 255, 255))
    return image


def png(name: str, size, colour, text: dict[str, str], itxt: dict[str, str] | None = None) -> None:
    info = PngInfo()
    for key, value in text.items():
        info.add_text(key, value)
    for key, value in (itxt or {}).items():
        info.add_itxt(key, value)
    picture(*size, colour).save(OUT / name, pnginfo=info)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    png("a1111_text.png", (64, 96), (40, 60, 90), {"parameters": A1111})
    png("a1111_itxt.png", (64, 96), (90, 60, 40), {}, {"parameters": ITXT})
    png("moobox_recipe.png", (64, 96), (30, 30, 60), {"parameters": MOOBOX})
    png("comfy_graph.png", (64, 96), (60, 90, 40), {"prompt": json.dumps(GRAPH), "workflow": json.dumps(WORKFLOW)})
    png("no_metadata.png", (32, 32), (10, 10, 10), {})
    png("foreign_text.png", (32, 32), (20, 20, 20), {"Software": "Some Editor 1.0", "Comment": "holiday 2020"})
    comfy = {0x0110: "prompt:" + json.dumps(GRAPH), 0x010F: "workflow:" + json.dumps(WORKFLOW)}
    picture(64, 96, (60, 40, 90)).save(OUT / "comfy_exif.webp", quality=80, exif=exif(tags=comfy))
    picture(64, 64, (90, 40, 60)).save(OUT / "usercomment_be.jpg", quality=80, exif=exif(RESOURCES))
    picture(64, 64, (90, 40, 60)).save(OUT / "usercomment_le.webp", quality=80, exif=exif(RESOURCES, little=True))
    picture(1200, 800, (120, 120, 120)).save(OUT / "large_plain.jpg", quality=70)
    # Stored recipe media of recipes_tree.json.
    picture(64, 96, (200, 180, 120)).save(OUT / "recipe_r1.webp", quality=85, exif=exif(A1111, {0x010F: "workflow:" + json.dumps(WORKFLOW)}))
    picture(48, 48, (120, 180, 200)).save(OUT / "recipe_r2.webp", quality=85)
    picture(40, 30, (180, 120, 200)).save(OUT / "recipe_r4.webp", quality=85)


if __name__ == "__main__":
    main()
