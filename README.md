# MooBox

MooBox adds two things to ComfyUI. First, a set of nodes: a LoRA loader where you pick trigger words with a click, prompt
helpers with tag suggestions, wildcards, seeds, image compare and image saving. Second, **MooBox LM**: a library for all your
models that opens in its own browser tab. There you can see your LoRAs, checkpoints and embeddings with their pictures, find
new ones, download them, and send one into your ComfyUI workflow with one click.

MooBox LM is on by default. You can switch it off, and the nodes keep working without it.

![MooBox LM showing a library of LoRAs with the base model quick filter and the quick view panel, dark mode in the upper left and light mode in the lower right](docs/screenshots/lm-ui.png)

<sub>Demonstration library. The models and pictures are credited in [docs/screenshot-credits.md](docs/screenshot-credits.md).</sub>

Browsing Civitai? The **MooBox LM Companion** browser extension shows which models you already have and starts downloads in MooBox LM
for you. See [Use the browser extension](#use-the-browser-extension).

## What you can do

### Browse and organise your models

- See your **LoRAs**, **Checkpoints** and **Embeddings** as cards with their preview pictures. You can also switch on **Other
  models** (VAE, upscalers, text encoders, CLIP vision and ControlNet), with one tab per kind.
- A row of **base model** chips (SDXL 1.0, Pony, Anima and so on, with how many models each has) sits above the grid. Click a chip
  to filter by it; the rest are under **More**. Switch the row off in **View**.
- MooBox LM finds the model folders ComfyUI already uses. You can add more folders in Settings.
- Show cards or a list, browse by folder, filter by base model or tag, and sort by name, date, size or how often you use them.
  Press `/` to search all your models at once.
- Click a model and turn on **Quick view** to see its picture, base model, folder, size and how often you used it, next to the
  list. Open the full details to change its name, base model, tags, notes or picture.
- Move, rename and delete models. You can undo a delete, and you can choose to keep deleted files in a trash for a number of days.
  MooBox LM also finds duplicates and can sort files into folders for you.
- The bar at the bottom shows what is going on: a scan, how many models you see, what you selected and your downloads.
- To hide NSFW models, click **NSFW shown** in the bar at the bottom, or switch on **Show only SFW content** in
  **Settings > General > Content**. A model counts as NSFW by its Civitai rating, so a model without Civitai information stays visible.
  The LoRA and model loader nodes follow both settings: hidden models leave their search, Quick Pick and lists (a model already
  chosen in a node stays and still runs), and mature previews are blurred. With MooBox LM off nothing is hidden or blurred.

### Find and download models

- Look up information for a model on Civitai: description, trigger words, base model and pictures. When Civitai has no answer,
  MooBox LM tries CivArchive and OpenModelDB. You can also download a model's example images.
- **Refresh metadata from Civitai** (Tools menu or the selection menu) brings the Civitai information of many models up to date in
  the background, for the selection, one library or all libraries. Names and base models you changed yourself, your notes and tags
  stay as they are.
- Download models from Civitai, Hugging Face, ModelScope and OpenModelDB. They land in tidy folders, for example one folder per
  base model. You can pause, resume and cancel downloads, and they carry on after ComfyUI restarts.
- The **Updates** page shows when Civitai has a newer version of a model you have. Download it, or hide it.
- Want faster downloads? You can use [aria2c](#download-faster-with-aria2c), a separate download program you install yourself.

### Send models to ComfyUI

- Click **Send to ComfyUI** on a LoRA and it appears in the **LoRA Loader (MooBox)** of the workflow you have open. Shift+click
  replaces the LoRAs that are already there. A checkpoint, VAE or upscaler goes into the matching loader node. An embedding goes
  into your prompt.
- The model goes to the ComfyUI tab you used last.
- **Copy LoRA syntax** copies text like `<lora:my_style:0.8>` that you can paste into a prompt elsewhere.
- In ComfyUI you get a **MooBox LM** button in the top bar. The LoRA loader gets an info button for each LoRA, an **Add** button
  to pick LoRAs or recipes, and links to the library.
- Want a prompt sent to one of your own text nodes? Right-click it and choose **Mark as > Send Prompt Target**.
- After each run, MooBox LM counts which models you used, so you can see your favourites.

### Save and reuse recipes

- A recipe is a picture together with how it was made: the LoRAs, the checkpoint, the prompt and the settings.
- Import a recipe from a picture on your computer or from a web address, or import a whole folder of pictures at once. Pictures
  saved with the MooBox save nodes already hold everything a recipe needs.
- A recipe shows which of its LoRAs you have. If one is missing, you can point it to a file you do have.
- Send a recipe's LoRAs to ComfyUI, or open the workflow saved inside the picture in a new ComfyUI tab.

### Use wildcards and saved workflows

- Wildcards put variety into your prompts. Write `__hair_color__` in a prompt and each run picks one of the hair colours from
  your list. Keep your lists in one folder, import new ones, edit or create a list in the editor, and switch them on or off in MooBox LM. The **Wildcards (MooBox)**
  node fills them in.
- Keep your ComfyUI workflows in a **Workflows** library. Open one in ComfyUI with one click, change it, and save the change back
  to the file.

### Keep things healthy and backed up

- The **Diagnostics** page checks your setup: your Civitai key, your folders, duplicate file names and your downloads. It can
  repair its own list of models and make a support file for bug reports. That file never holds your keys.
- MooBox LM backs up its own settings and model list about once a day and keeps the last 5. You can also download a backup
  yourself and restore one later. Your model files, pictures and recipes are not part of these backups.
- Choose where model information and preview pictures are kept: next to each model, or [all together in one folder](#keep-model-information-in-one-folder)
  so your model folders stay clean.
- The **Statistics** page shows how much you have and what you use most.

### Get help from an AI assistant (optional)

You can connect an AI service, for example OpenAI, or Ollama running on your own computer. Then:

- **Enrich metadata (AI)** fills in a missing description, base model, tags and trigger words from the model's web page. For now
  this only works for models that came from OpenModelDB. Models from Hugging Face and ModelScope are skipped until that part is
  checked.
- The **Assistant** page answers questions about your library, such as "which LoRAs have no picture?". It can also suggest changes,
  like adding tags or moving files. Nothing changes until you press **Approve**.

MooBox LM only talks to the AI service you set up, and only while you use one of these two features.

### Use the browser extension

**MooBox LM Companion** is a separate browser extension ([fazed/moobox-lm-companion](https://github.com/fazed/moobox-lm-companion) on GitHub). While you browse
Civitai, it shows which model versions you already have, lets you start a download in MooBox LM, and can send a model to ComfyUI.

## The pages of MooBox LM

Open MooBox LM with its button in ComfyUI's top bar. You can also type the address: your ComfyUI address followed by `/lm-ui/`,
for example `http://127.0.0.1:8188/lm-ui/`. It starts on your LoRAs.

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
outputs on the right). [docs/nodes.md](docs/nodes.md) explains every node in more detail, plus the Jobs panel and the tag
suggestions that come with MooBox.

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
4. The first time, MooBox LM shows the folders it found and asks where to keep model information: next to your models, or in one
   folder. Then press **Start scan**. After that, MooBox LM looks for new files each time ComfyUI starts. Press **Refresh** (or
   `R`) to look again right away.
5. Open **Settings** and fill in what you need:
   - Under **General > Accounts**, paste your Civitai API key, a personal code you create on the Civitai website. MooBox LM uses
     it to look up and download models. If you download from Hugging Face, paste your Hugging Face token there too.
   - Under **Library & folders**, you can add **extra folders** with models that ComfyUI does not know about. Only MooBox LM shows
     these; ComfyUI and its loader nodes do not. Restart ComfyUI after adding one; the page reminds you until you have. Here you
     also switch on Other models, Workflows and Wildcards, and choose their folders.
   - Press **Save changes** or Ctrl+S to keep your edits. Pressing Enter in a field never saves. Cards marked **Applies
     immediately**, such as the theme, work without saving.

Upgrading from a previous installation? If MooBox LM finds its settings on the first start, it copies them and the usage
counts once. The old files are left as they are.

## Step by step

### Load a LoRA in your workflow

This connects a LoRA to your checkpoint and adds its trigger words to your prompt.

1. Add **Load Checkpoint** and **LoRA Loader (MooBox)**. Connect the checkpoint's `MODEL` and `CLIP` to the loader.
2. In the loader, type part of a LoRA's name and press Enter. Or click **Add** to pick from a list with pictures. Set the
   strength.
3. Connect the loader's `trigger_words` to **Trigger Words (MooBox)**. Connect its output to the `trigger_words` plug of
   **Prompt Encode (MooBox)**. Give Prompt Encode the loader's `CLIP`.
4. Connect Prompt Encode's `positive` and `negative`, and the loader's `MODEL`, to your KSampler.

Now click trigger words on or off in the Trigger Words node, and they go into your prompt.

Shorter: use **LoRA Loader + Triggers (MooBox)** instead of the two nodes. It shows the trigger words on each LoRA's card and
its `trigger_words` output goes straight into Prompt Encode.

### Send a LoRA from the quick view

This puts a LoRA into your workflow without leaving MooBox LM.

1. Open your workflow in ComfyUI, with a **LoRA Loader (MooBox)** in it. Click into that ComfyUI tab once.
2. In MooBox LM, open **LoRAs**, turn on **Quick view** in the toolbar and click a LoRA.
3. Set the strength and press **Send to ComfyUI**. The LoRA appears in the loader. If it was already there, it is switched on
   with the new strength. Shift+click replaces all LoRAs in the loader.

### Make a wildcard list

This makes every run pick a different colour or outfit for you.

1. In Settings, under **Library & folders > Workflows and wildcards**, switch on Wildcards and choose a folder for your lists.
2. Make a text file in that folder called `colors.txt`, with one choice per line. A line that starts with `#` is a note. `2::`
   makes a choice twice as likely.

   ```text
   # colors
   red
   2::blue
   {light|dark} green
   ```

3. Lists can also be grouped in one file. This `outfits.yaml` makes a list called `outfit/top`:

   ```yaml
   outfit:
     top:
       - white shirt
       - __colors__ sweater
   ```

4. On the **Wildcards** page, switch both lists on. You can also add files there with **Import files**.
5. In the **Wildcards (MooBox)** node, write:

   ```text
   1girl, __outfit/top__, __colors__ background, {smiling|serious}
   ```

   Connect its output to the text of Prompt Encode. One run might give `1girl, light green sweater, blue background, serious`.
   The same seed always gives the same text. A name that is not in your lists stays as you wrote it.

### Turn your own picture into a recipe

This lets you find a good picture again later, with everything that made it.

1. Make a picture with **LoRA Loader (MooBox)** and save it with **Save Image Advanced (MooBox)**. It saves the recipe and the
   workflow inside the picture by default.
2. In MooBox LM, open **Recipes**, click **Import** and choose the picture. Check the LoRAs it found and save.
3. Later, press **Send to ComfyUI** to put the recipe's LoRAs back in your loader. Or press **Load workflow in ComfyUI** to open
   the whole workflow in a new tab. In ComfyUI itself, the loader's **Add** button has a Recipes tab too.

### Update workflows made with older nodes

MooBox never changes your workflows by itself. This makes an updated copy that uses the current MooBox nodes, and keeps your
original.

1. Export the workflow from ComfyUI.
2. In a terminal in the MooBox folder, run:

   ```powershell
   python migrate_workflow.py "C:\path\to\workflow.json"
   ```

   On Linux or macOS: `python3 migrate_workflow.py /path/to/workflow.json`

3. Open the new file, which ends in `-moobox.json`, in ComfyUI.

You need this for workflows saved before the LoRA loader lost its "loader" setting: without it, the loader's **family** shows a
wrong value. It also swaps some rgthree nodes for MooBox ones. [For advanced users](#convert-old-workflows) has the details and a
command that converts a whole folder at once.

### Download faster with aria2c

aria2c is a free download program. MooBox LM can use it for your downloads.

1. Install aria2c yourself. MooBox never downloads or installs it.
2. In **Settings > Downloads > Queue**, set **Download engine** to `aria2`.
3. If your computer cannot find aria2c by itself, fill in **aria2c executable**: the full path to the program, for example
   `C:\Tools\aria2\aria2c.exe`.

If aria2c is missing or does not work, downloads simply use the built-in downloader, and Diagnostics tells you why.

### Keep model information in one folder

By default, each model gets a small information file and a preview picture next to it. This keeps them all in one place instead.

1. In **Settings > Library & folders > Metadata storage**, choose **One central folder**.
2. Choose a folder, or leave it empty to use one inside ComfyUI's user folder. It must not be inside your model folders.
3. Press **Save and continue**, then **Move existing files now**.

To go back, choose **Next to the models** and move the files again.

## Settings at a glance

| Tab | What you set there |
| --- | --- |
| General | Blur pictures for adults, or hide them; your Civitai key and Hugging Face token; where the settings are stored. |
| Interface | Theme and how compact the pages are; how copied LoRA text looks; nodes that should never receive a sent model. |
| Library & folders | Default folders, Other models, Workflows and wildcards, extra folders, where model information is kept, the recipes folder, auto-organize. |
| Downloads | How many downloads at once and aria2c, which downloads to skip, and per model type the folder and file name of new downloads, with a live example from your own library. |
| Example images | Where example images go and whether they download by themselves. |
| Civitai & metadata | Which sites to ask for model information, update checks, the metadata archive. |
| Integrations | Your AI service; a proxy. |
| Backups & maintenance | Automatic backups, download and restore a backup, how long deleted items stay, diagnostics. |
| About | Version, your setup, credits and licences. |

The search box finds a setting in any tab, also one that only shows after you switch on another setting; it then opens that
other setting. Lists such as priority tags and skipped base models suggest the tags and base models of your library as you type.

The Civitai & metadata tab also lets you download a large **metadata archive**, an offline copy of Civitai's model information.
MooBox LM does not use it for look-ups yet: that part is still being checked, so the card is marked **Experimental**.

## What you need

- A recent ComfyUI. MooBox follows ComfyUI 0.46.4 and its frontend 1.59.6; older versions are not tested.
- Windows, Linux or macOS.
- Both node looks in ComfyUI work: the new one (Nodes 2.0) and the classic one.
- Nothing else to install. aria2c and an AI service are optional.
- Your privacy: the nodes do not go online. The only exception is the tag list for the tag suggestions, and only when you click
  its **Download from URL** button. MooBox LM only goes online when you ask for something, such as a look-up or a download, or when you
  switch on a setting that does so. It sends no usage data anywhere.

## When something goes wrong

- **There is no MooBox LM button, or you see "MooBox LM is not running".** MooBox LM is switched off or did not start. Check
  that nobody switched it off (see [For advanced users](#for-advanced-users)), restart ComfyUI and look for an error about
  `comfyui-moobox` in the ComfyUI window.
- **"No LoRA node found in an open ComfyUI workflow".** Open a workflow with a **LoRA Loader (MooBox)** that is not bypassed.
  Click into its tab and send again. Or use **Copy LoRA syntax** instead.
- **A model or folder is missing.** Check your folders in Settings, then press **Refresh**. After adding an extra folder, restart
  ComfyUI. If the list still looks wrong, use **Diagnostics** to repair it.
- **"Host not allowed" when you open ComfyUI through a web address with a name.** MooBox LM only answers to addresses it trusts.
  Add that name as described under [For advanced users](#for-advanced-users).
- **A LoRA name fits several files.** ComfyUI refuses to run and lists them. Pick the right file in the loader; the folder shows
  which one is which.
- **The Wildcards node leaves `__name__` as it is.** That list is not switched on in MooBox LM, or MooBox LM is off.
- **MooBox LM shows a page about building.** Some files are missing. Download MooBox again.
- **Thumbnails are missing.** Select the models and choose **Fetch missing previews** from the selection menu, or use **Tools >
  Fetch missing previews** for the whole library. It downloads only the thumbnails of models linked to Civitai; names and other
  metadata stay as they are.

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

- [docs/nodes.md](docs/nodes.md): every node in detail, the Jobs panel, the tag list and how the LoRA loader works with MooBox LM.
- [docs/verify-in-comfyui.md](docs/verify-in-comfyui.md): a checklist to try everything in ComfyUI.
- [ui/README.md](ui/README.md): the code of the MooBox LM pages.
- [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md): how MooBox is organised, how to add a node and how to run the tests.

## Credits and licence

MooBox is free to use under the MIT licence ([LICENSE](LICENSE)). [THIRD_PARTY.md](THIRD_PARTY.md) lists the parts by others that
come with the MooBox LM pages, such as the fonts and icons, and their licences.

MooBox LM was inspired by ComfyUI-Lora-Manager by willmiao.

The Two-Stage Sampler is based on Auryg's Krea 2 Two-Stage Sampler.
