# MooBox

MooBox adds two things to ComfyUI. First, a set of nodes: a LoRA loader where you pick trigger words with a click, prompt
helpers with tag suggestions, wildcards, seeds, image compare and image saving. Second, **MooBox LM**: a library for all your
models that opens in its own browser tab. There you can see your LoRAs, checkpoints and embeddings with their pictures, find
new ones, download them, and send one into your ComfyUI workflow with one click.

MooBox LM is on by default. You can switch it off, and the nodes keep working without it.

![MooBox LM showing a library of LoRAs with the base model quick filter and the quick view panel, dark mode in the upper left and light mode in the lower right](docs/screenshots/lm-ui.png)

<sub>Demonstration library. The models and pictures are credited in [docs/screenshot-credits.md](docs/screenshot-credits.md).</sub>

Browsing Civitai? The **MooBox LM Companion** browser extension ([fazed/moobox-lm-companion](https://github.com/fazed/moobox-lm-companion))
shows which models you already have and starts downloads in MooBox LM for you.

**Documentation is in the [wiki](https://github.com/fazed/comfyui-moobox/wiki):** [Getting Started](https://github.com/fazed/comfyui-moobox/wiki/Getting-Started), a page for every node, [Example workflows](https://github.com/fazed/comfyui-moobox/wiki/Example-Workflows),
the [MooBox LM web UI](https://github.com/fazed/comfyui-moobox/wiki/MooBox-LM-Web-UI) and [Troubleshooting and FAQ](https://github.com/fazed/comfyui-moobox/wiki/Troubleshooting).

## Get started

1. Open a terminal in ComfyUI's `custom_nodes` folder and download MooBox.

   On Windows (PowerShell):

   ```powershell
   cd ComfyUI\custom_nodes
   git clone https://github.com/fazed/comfyui-moobox
   ```

   On Linux or macOS:

   ```bash
   cd ComfyUI/custom_nodes
   git clone https://github.com/fazed/comfyui-moobox
   ```

2. Restart ComfyUI. You do not need to install anything else.
3. Click the **MooBox LM** button (the box logo) in ComfyUI's top bar. MooBox LM opens in a new browser tab.
4. The first time, MooBox LM shows the folders it found and asks where to keep model information. Press **Start scan**, then
   open **Settings** to add your Civitai API key and any extra folders.

Then follow [Getting Started](https://github.com/fazed/comfyui-moobox/wiki/Getting-Started) for your first workflow. Upgrading from a previous installation? MooBox LM
copies the old settings and usage counts once on its first start and leaves the old files as they are.

## What you need

- A recent ComfyUI. MooBox follows ComfyUI 0.46.4 and its frontend 1.59.6; older versions are not tested.
- Windows, Linux or macOS.
- Both node looks in ComfyUI work: the new one (Nodes 2.0) and the classic one.
- Nothing else to install. aria2c and an AI service are optional.
- Your privacy: the nodes do not go online. The only exception is the tag list for the tag suggestions, and only when you click
  its **Download from URL** button. MooBox LM only goes online when you ask for something, such as a look-up or a download, or when you
  switch on a setting that does so. It sends no usage data anywhere.

## The pages of MooBox LM

Open MooBox LM with its button in ComfyUI's top bar. You can also type the address: your ComfyUI address followed by `/lm-ui/`,
for example `http://127.0.0.1:8188/lm-ui/`. It starts on your LoRAs. The [wiki](https://github.com/fazed/comfyui-moobox/wiki/MooBox-LM-Web-UI) explains each page.

<!-- generated:pages -->
| Page | Address | Shown | What it is for |
| --- | --- | --- | --- |
| LoRAs | `/lm-ui/loras` | always | Browse and manage your LoRAs, and send them to ComfyUI. |
| Checkpoints | `/lm-ui/checkpoints` | always | Your checkpoints and diffusion models. |
| Embeddings | `/lm-ui/embeddings` | always | Your embeddings (textual inversions). |
| Other models | `/lm-ui/other` | after you switch it on in Settings | VAE, upscalers, text encoders, CLIP vision and ControlNet models, one tab per kind. |
| Workflows | `/lm-ui/workflows` | after you switch it on in Settings | Your saved ComfyUI workflows: open them in ComfyUI and save changes back. |
| Wildcards | `/lm-ui/wildcards` | after you switch it on in Settings | Your wildcard lists: import, edit or create them and switch them on or off. |
| Recipes | `/lm-ui/recipes` | always | Pictures with the LoRAs and settings that made them. |
| Search | `/lm-ui/search` | always | Search results from all your models and recipes. |
| Downloads | `/lm-ui/downloads` | always | Your downloads, now and earlier: pause, resume or cancel them. |
| Updates | `/lm-ui/updates` | always | Newer versions on Civitai of models you have. |
| Settings | `/lm-ui/settings` | always | All settings, backups, where model information is kept, and About. |
| Statistics | `/lm-ui/stats` | always | How many models you have and which ones you use most. |
| Assistant | `/lm-ui/assistant` | always | Chat with your AI assistant about your library. |
| Diagnostics | `/lm-ui/doctor` | always | Check your setup, repair the model list, make a support file. |
<!-- /generated:pages -->

## The nodes

You find all nodes under **MooBox** when you add a node in ComfyUI. The table lists the plugs of each node (inputs on the left,
outputs on the right). Every node has its own page in the [wiki](https://github.com/fazed/comfyui-moobox/wiki).

MooBox also adds eight schedulers to the scheduler list of ComfyUI's samplers (when they are not there yet): `bong_tangent`, `beta57`,
`beta_1_1`, `ays`, `ays+`, `ays_30`, `ays_30+` and `gits`. They show up in every sampler node, MooBox's own included.

<!-- generated:nodes -->
**MooBox/LoRA**

| Node | What it does | Inputs | Outputs |
| --- | --- | --- | --- |
| **LoRA Loader (MooBox)**<br>`MooBoxLoraLoader` | Loads as many LoRAs as you like. Search by name, switch each one on or off and set its strength. It also passes on the trigger words of the LoRAs you use. | `model`, `loras`, `clip` (optional), `family` (optional) | `MODEL`, `CLIP`, `trigger_words`, `loaded_loras` |
| **Trigger Words (MooBox)**<br>`MooBoxTriggerWords` | Shows the trigger words of your LoRAs; click to turn words on or off and make them stronger or weaker. | `selection`, `default_active`, `trigger_words` (optional) | `filtered_trigger_words` |
| **LoRA Loader + Triggers (MooBox)**<br>`MooBoxLoraTriggers` | The LoRA loader and the trigger words in one node. Every LoRA shows its own trigger words on its card; click them on or off, give them a weight or type your own. No wire between two nodes needed. | `model`, `loras`, `clip` (optional), `family` (optional), `default_active` (optional) | `MODEL`, `CLIP`, `trigger_words`, `loaded_loras` |
| **Image Compare (MooBox)**<br>`MooBoxImageCompare` | Puts two pictures side by side, under a slider, blended, as a difference, or blinking. | `image0`, `image1`, … | none |

**MooBox/Prompt**

| Node | What it does | Inputs | Outputs |
| --- | --- | --- | --- |
| **Tag Prompt (MooBox)**<br>`MooBoxTagPrompt` | Type tags with suggestions as you type; the result is tidy and has no duplicates. | `tags` | `tags` |
| **Tag + Text Prompt (MooBox)**<br>`MooBoxTagTextPrompt` | Tags plus a normal sentence, in the order you choose. | `tags`, `natural_text`, `order` | `prompt`, `tags`, `natural_language` |
| **Illustrious Tags (MooBox)**<br>`MooBoxIllustriousTags` | Puts your tags in the order Illustrious models like: quality, count, character, series, artist, the rest. | `tags`, `quality_tags`, `trigger_words` (optional) | `tags` |
| **Prompt Encode (MooBox)**<br>`MooBoxPromptEncode` | Turns your prompt and trigger words into the positive and negative input for the sampler. | `clip`, `text`, `trigger_words` (optional), `negative_mode`, `negative_text` | `positive`, `negative`, `prompt` |
| **Wildcards (MooBox)**<br>`MooBoxWildcards` | Fills in `__name__` from your wildcard lists and picks one choice from `{this\|that}`. The same seed gives the same result. | `text`, `seed` | `text` |

**MooBox/Utility**

| Node | What it does | Inputs | Outputs |
| --- | --- | --- | --- |
| **Seeds (MooBox)**<br>`MooBoxSeeds` | Up to 16 seeds. Each one stays fixed, counts up, counts down or is random. | `seeds` | `seed_1` … `seed_16` |
| **Groups Toggle (MooBox)**<br>`MooBoxGroupsToggle` | One switch per group to turn all its nodes off (bypass or mute) and on again, also inside subgraphs. | `action`, `match_title`, `match_colors`, `sort`, `root graph`, `subgraph` | none |
| **Image Switch (MooBox)**<br>`MooBoxImageSwitch` | Passes on one of two pictures. Only the chosen side is made. | `switch`, `on_false` (optional), `on_true` (optional) | `IMAGE` |
| **Img2Img Pass (MooBox)**<br>`MooBoxImg2ImgPass` | Reworks a picture with a sampler in one node. Switch it off to pass the picture through unchanged. | `image`, `model`, `positive`, `negative`, `vae`, `seed`, `steps`, `cfg`, `sampler_name`, `scheduler`, `denoise`, `enabled` | `IMAGE` |
| **Union ControlNet Stack (MooBox)**<br>`MooBoxUnionControlNetStack` | Uses one union ControlNet up to four times, for example for pose and depth. | `positive`, `negative`, `control_net`, `vae` (optional), `lock_1` … `lock_4` | `positive`, `negative` |
| **Upscale Refine (MooBox)**<br>`MooBoxUpscaleRefine` | Makes a picture bigger with an upscale model and can then add detail with a sampler. | `image`, `enabled`, `upscale_model`, `scale_by`, `upscale_method`, `refine`, `model`, `positive`, `negative`, `vae`, `seed`, `steps`, `cfg`, `sampler_name`, `scheduler`, `denoise`, `control_net` (optional), + 4 advanced | `IMAGE` |
| **Krea 2 Model Sampling (MooBox)**<br>`MooBoxKrea2ModelSampling` | The right sampling setting for a Krea 2 model: by picture size, fixed, or your own value. | `model`, `sampling_mode` | `MODEL` |
| **Two-Stage Sampler (MooBox)**<br>`MooBoxTwoStageSampler` | Starts a picture with one model and finishes it with another, for example a slow model and then a fast one. | `stage1_model`, `stage2_model`, `positive`, `negative`, `latent_image`, `seed`, `handoff_percent`, `stage1_steps`, `stage1_cfg`, `stage1_sampler_name`, `stage1_scheduler`, `stage2_steps`, `stage2_cfg`, `stage2_sampler_name`, `stage2_scheduler`, `upscale_by`, `upscale_method`, `stage2_positive` (optional), `stage2_negative` (optional) | `LATENT` |
| **Preview Images (MooBox)**<br>`MooBoxPreviewImages` | Shows all your pictures in the node; click the arrows to go through them. | `image0`, `image1`, …, `add to assets` | none |
| **Preview Image (MooBox)**<br>`MooBoxPreviewImage` | Shows a picture or a whole batch in the node with its resolution; click the arrows to go through a batch. | `images`, `add to assets` | none |
| **Illustrious Resolution (MooBox)**<br>`MooBoxIllustriousResolution` | Pick one of seven picture sizes that suit Illustrious models; gives width and height. | `resolution` | `width`, `height` |
| **Save Image Advanced (MooBox)**<br>`MooBoxSaveImage` | Saves PNG, JPEG or WebP with the prompt, LoRAs and settings inside, so Civitai and MooBox LM can read them. You can preview first and save later. | `images`, `filename_prefix`, `file_format`, `save`, `embed_workflow`, `recipe_metadata`, `add_loras_to_prompt`, `positive` (optional), `negative` (optional), `loras` (optional), `checkpoint` (optional), + 13 advanced | `images`, `parameters` |
| **Save Image (MooBox)**<br>`MooBoxSaveImageSimple` | The simple version: saves the prompt, LoRAs and settings, but not the workflow. | `images`, `filename_prefix`, `file_format` | none |

**MooBox/Loaders**

| Node | What it does | Inputs | Outputs |
| --- | --- | --- | --- |
| **Load Checkpoint (MooBox)**<br>`MooBoxCheckpointLoader` | Loads a checkpoint like ComfyUI's Load Checkpoint, but the list shows a preview picture of each one and you can search it. With MooBox LM on, a button opens a picker with folders and recent picks. | `ckpt_name` | `MODEL`, `CLIP`, `VAE` |
| **Load Diffusion Model (MooBox)**<br>`MooBoxDiffusionModelLoader` | Loads a diffusion model like ComfyUI's Load Diffusion Model, with the same searchable preview list and picker. | `unet_name`, + 1 advanced | `MODEL` |
| **Load Combined (MooBox)**<br>`MooBoxCombinedLoader` | Loads a diffusion model, a text encoder and a VAE in one node. For an Anima model it also shows and applies the AuraFlow sampling shift. | `unet_name`, `clip_name`, `vae_name`, `shift` (optional), + 4 advanced | `MODEL`, `CLIP`, `VAE` |
<!-- /generated:nodes -->

## For advanced users

### Environment variables

You set these before you start ComfyUI.

<!-- generated:environment -->
| Variable | What it does | Read in |
| --- | --- | --- |
| `MOOBOX_ALLOWED_HOSTS` | Extra web address names MooBox LM accepts, separated by commas. Needed when you open ComfyUI through a name instead of `localhost` or an IP address. Same as `allowed_hosts` in the settings file. | `manager/http/hostcheck.py` |
| `MOOBOX_MANAGER` | Set to `0` to switch MooBox LM off. The nodes keep working; the buttons and links that need MooBox LM are hidden, and the Wildcards node passes its text through unchanged. | `manager/__init__.py` |
<!-- /generated:environment -->

### The settings file

MooBox LM keeps its settings in `ComfyUI/user/moobox/settings.json`, next to its model list and backups. Some useful keys:

- `civitai_api_key`, `huggingface_api_key`: your keys.
- `extra_folder_paths`: extra model folders, per kind (`loras`, `checkpoints`, `unet`, `embeddings`).
- `enable_other_models`, `enable_workflows` with `workflow_path`, `enable_wildcards` with `wildcard_path`: the optional libraries.
- `download_backend` (`python` or `aria2`) and `aria2c_path`, for example
  `{ "download_backend": "aria2", "aria2c_path": "C:\\Tools\\aria2\\aria2c.exe" }`. The path must end in `aria2c` or
  `aria2c.exe`. MooBox starts aria2c itself, talks to it only on 127.0.0.1 and stops it with ComfyUI. It falls back to the
  built-in downloader when aria2c is missing, fails to start, has no HTTPS support or a SOCKS proxy is set.
- `sidecar_storage_mode` (`alongside` or `centralized`) and `sidecar_storage_path`: where the `.metadata.json` files and previews
  go. The central folder must be an absolute path outside your model folders, the recipes folder and the example images folder.
- `lora_syntax_format`: `legacy` (file name only) or `full` (folder and file name) for copied LoRA text.
- `allowed_hosts`: the host names MooBox LM accepts besides `localhost` and IP addresses.

On the first start, MooBox LM imports the settings of a previous installation from its settings folder in
`%LOCALAPPDATA%` (Windows), `~/Library/Application Support` (macOS) or `$XDG_CONFIG_HOME`, else `~/.config` (Linux). It only
reads those files.

### Download faster with aria2c

aria2c is a free download program. Install it yourself (MooBox never downloads or installs it), then set **Download engine** to
`aria2` in **Settings > Downloads > Queue**. If your computer cannot find aria2c, fill in **aria2c executable** with the full path.
If aria2c is missing or does not work, downloads use the built-in downloader and Diagnostics tells you why.

### Keep model information in one folder

By default each model gets a small information file and a preview picture next to it. In **Settings > Library & folders >
Metadata storage**, choose **One central folder**, pick a folder outside your model folders (or leave it empty for one inside
ComfyUI's user folder), press **Save and continue**, then **Move existing files now**. To go back, choose **Next to the models**
and move the files again.

### The LoRA loader in API prompts

The loader keeps its LoRAs as JSON text in the `loras` input. `name` may have a folder and extension or not; `clipStrength`
defaults to `strength`:

```json
"2": {
  "class_type": "MooBoxLoraLoader",
  "inputs": {
    "model": ["1", 0],
    "clip": ["1", 1],
    "loras": "[{\"name\": \"styles/alpha\", \"strength\": 0.8, \"active\": true}, {\"name\": \"beta\", \"strength\": 1, \"clipStrength\": 0.5, \"active\": true}]"
  }
}
```

`loaded_loras` then gives `<lora:alpha:0.8> <lora:beta:1:0.5>`: the CLIP strength is added only when it differs. Send to ComfyUI
and Copy LoRA syntax use the same `<lora:name:strength>` and `<lora:name:model:clip>` forms, and the save nodes read them from a
prompt for the picture's information. The loader itself does not load LoRAs from `<lora:...>` text in a prompt.

### Convert old workflows

The LoRA Loader used to save `[loras, loader, family]`. ComfyUI restores widget values by position, so in an old workflow the
former loader value (such as `ComfyUI` or `MooBox`) lands in **family**, which is not a valid family.
`migrate_workflow.py` removes that value (also in subgraphs) and keeps the family; converting a converted file again reports 0
nodes. It writes `<name>-moobox.json` and keeps the connections and selections.

To make a `-moobox` copy of every workflow in ComfyUI's workflows folder, run this from the MooBox folder (the originals are not
touched, existing copies are skipped):

```powershell
Get-ChildItem "C:\path\to\ComfyUI\user\default\workflows" -Recurse -Filter *.json |
  Where-Object { $_.BaseName -notlike "*-moobox" -and -not (Test-Path ($_.FullName -replace '\.json$', '-moobox.json')) } |
  ForEach-Object { python migrate_workflow.py $_.FullName }
```

rgthree's Fast Groups Bypasser and Muter become **Groups Toggle** (those with a connected output are left alone), Seed becomes
**Seeds** (one seed, same value; increment and decrement of the last seed become -1) and Image Comparer becomes **Image Compare**;
rgthree nodes that were not converted are listed. A loader with a connected text or `lora_stack` input, or with a connected input
after its old loader input, is refused and needs manual conversion; nothing is written then, and an existing output file is never
overwritten. rgthree settings without a MooBox equivalent (toggle restriction, navigation, custom sort alphabet, seed range) are
listed.

### Other technical notes

- MooBox needs a ComfyUI with the V3 node API (`comfy_api.latest`), including `DynamicCombo` and `Autogrow` inputs. It uses only
  the Python packages ComfyUI already installs.
- With the classic menu (`Comfy.UseNewMenu` = Disabled), the MooBox LM button sits in the floating menu.
- The loader nodes save the same file name as ComfyUI's own loaders. Their list previews are the picture next to the model file
  (`name.preview.png`, `name.jpg` and so on); previews kept in the one-folder metadata layout are not shown there. The picker
  button needs MooBox LM. Load Combined recognises Anima from the header of a `.safetensors` file; other formats never get the
  AuraFlow shift.
- MooBox LM contacts only the model sites (Civitai, CivArchive, Hugging Face, ModelScope, OpenModelDB) and, for the AI features,
  the address you set. The metadata archive download goes only to the address you enter.
- The web app is served from the committed `ui/dist`; if it is missing, MooBox LM shows how to build it (see
  [ui/README.md](ui/README.md)).

### Development and tests

```bash
python -m unittest discover -s tests -p "test_*.py"
node --experimental-vm-modules --test tests/*.test.mjs
```

For a quick run, `python tests/run_parallel.py` starts one process per test module, several at a
time (`-j N`, optional module names), each with its own temporary folder; the modules whose names
end in `_load` time themselves against a limit, run alone at the end and get one second try.

- `--smoke` runs a short set of fast modules (nodes and logic, HTTP guards, route wiring, settings,
  library listing, metadata sync, the README check, the repository text check) in well under a minute.
- `--changed [BASE]` (default `master`) runs only what covers the files changed since BASE, plus
  uncommitted and untracked files: the matching Python modules, `bun test ./tests/` for `web/`, and
  for `ui/` changes `vitest related`, the type check and the `ui/dist` source-hash check. A shared
  file (database, settings, guards, `nodes.py`, fixtures, lock files, the runner itself) or a file
  it cannot place runs everything. The repository text check runs for every change. It prints the reason
  for each group of files.
- `--dry-run` prints the plan without running it.

The tests that load the real ComfyUI API look for ComfyUI above the pack, also from a git worktree;
set `COMFYUI_ROOT` to point elsewhere.

Without Node.js, `bun test ./tests/` runs the same JavaScript tests. The Python tests need an
interpreter with `aiohttp`, such as ComfyUI's own (for example `.venv\Scripts\python.exe`).

The tables of pages, nodes and environment variables in this README come from the code. After adding, removing or renaming a
node, page or environment variable, run `python scripts/update_readme.py` and write the description cell of a new row by hand, in
plain words. `--check` fails when the README is out of date, and `tests/test_readme_sync.py` runs that check.

Without ComfyUI, `python -m manager.devserver --port 8189 --user-dir <scratch folder> --models-dir <models folder>` serves the same
routes and web app; add `--fake-source <file.json>` to answer model-source requests from a recorded file.

## More documentation

- [Wiki](https://github.com/fazed/comfyui-moobox/wiki): getting started, every node, example workflows, the MooBox LM web UI, troubleshooting.
- [docs/nodes.md](docs/nodes.md): every node in detail, the Jobs panel, the tag list and how the LoRA loader works with MooBox LM.
- [docs/verify-in-comfyui.md](docs/verify-in-comfyui.md): a checklist to try everything in ComfyUI.
- [ui/README.md](ui/README.md): the code of the MooBox LM pages.
- [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md): how MooBox is organised, how to add a node and how to run the tests.

## Credits and licence

MooBox is free to use under the MIT licence ([LICENSE](LICENSE)). [THIRD_PARTY.md](THIRD_PARTY.md) lists the parts by others that
come with the MooBox LM pages, such as the fonts and icons, and their licences.

MooBox LM was inspired by ComfyUI-Lora-Manager by willmiao.

The Two-Stage Sampler is based on Auryg's Krea 2 Two-Stage Sampler.
