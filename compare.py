from __future__ import annotations

from comfy_api.latest import io, ui


def connected(images: io.Autogrow.Type) -> list[str]:
    return sorted(images, key=lambda name: int(name.removeprefix("image")))


def previews(files: list[dict]) -> list[dict]:
    # Not "filename": the assets panel lists every output entry that has one, also without add to assets.
    return [{"name": file["filename"], "subfolder": file["subfolder"], "type": file["type"]} for file in files]


class MooBoxImageCompare(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="MooBoxImageCompare",
            display_name="Image Compare (MooBox)",
            category="MooBox/LoRA",
            is_output_node=True,
            inputs=[
                io.Autogrow.Input("images", template=io.Autogrow.TemplatePrefix(
                    io.Image.Input("image"), prefix="image", min=2, max=100,
                )),
            ],
            outputs=[],
        )

    @classmethod
    def execute(cls, images: io.Autogrow.Type) -> io.NodeOutput:
        saved = [{"name": name, **ui.PreviewImage(images[name][:1], cls=cls).values[0]} for name in connected(images)]
        return io.NodeOutput(ui={"compare": saved})


class MooBoxPreviewImages(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="MooBoxPreviewImages",
            display_name="Preview Images (MooBox)",
            category="MooBox/Utility",
            description="Shows every image of every connected input, one at a time.",
            is_output_node=True,
            inputs=[
                io.Autogrow.Input("images", template=io.Autogrow.TemplatePrefix(
                    io.Image.Input("image"), prefix="image", min=1, max=100,
                )),
                io.Boolean.Input("add_to_assets", display_name="add to assets", default=False, tooltip="Also list the previews in the assets panel."),
            ],
            outputs=[],
        )

    @classmethod
    def execute(cls, images: io.Autogrow.Type, add_to_assets: bool = False) -> io.NodeOutput:
        files = [file for name in connected(images) for file in ui.PreviewImage(images[name], cls=cls).values]
        return io.NodeOutput(ui={"previews": previews(files), "images": files} if add_to_assets else {"previews": previews(files)})


class MooBoxPreviewImage(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="MooBoxPreviewImage",
            display_name="Preview Image (MooBox)",
            category="MooBox/Utility",
            description="Shows the image, or every image of a batch, with its resolution.",
            is_output_node=True,
            inputs=[
                io.Image.Input("images"),
                io.Boolean.Input("add_to_assets", display_name="add to assets", default=False, tooltip="Also list the previews in the assets panel."),
            ],
            outputs=[],
        )

    @classmethod
    def execute(cls, images, add_to_assets: bool = False) -> io.NodeOutput:
        files = ui.PreviewImage(images, cls=cls).values
        return io.NodeOutput(ui={"previews": previews(files), "images": files} if add_to_assets else {"previews": previews(files)})
