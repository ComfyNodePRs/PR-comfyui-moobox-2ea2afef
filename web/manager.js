import { modernLoraPath } from "./modernui.js";

function modelKey(value) {
  return String(value || "").replaceAll("\\", "/").replace(/\.(safetensors|ckpt|pt|bin)$/i, "").replace(/\/+$/, "");
}

export function managerMatches(models, name) {
  const wanted = modelKey(name).toLowerCase();
  return models.filter((model) => {
    const paths = [model.file_path, [model.folder, model.file_name].filter(Boolean).join("/")];
    return paths.some((path) => {
      const key = modelKey(path).toLowerCase();
      return key === wanted || key.endsWith("/" + wanted);
    });
  });
}

export async function openManagerPage() {
  const base = new URL("../../", import.meta.url);
  const library = new URL("lm-ui/loras", base);
  const name = new URLSearchParams(window.location.search).get("name");
  if (!name) { window.location.replace(library.href); return; }
  const status = document.getElementById("status");
  const choices = document.getElementById("choices");
  document.getElementById("library").href = library.href;
  status.textContent = `Finding ${name} in MooBox…`;
  const navigate = (model) => window.location.replace(new URL(modernLoraPath(model.file_path), base).href);
  try {
    const params = new URLSearchParams({ search: modelKey(name).split("/").pop(), search_modelname: "false", page_size: "100", page: "1" });
    const models = [];
    let pages = 1;
    for (let page = 1; page <= pages; page++) {
      params.set("page", page);
      const response = await fetch(new URL(`api/lm/loras/list?${params}`, base));
      if (!response.ok) throw new Error();
      const data = await response.json();
      models.push(...data.items);
      pages = data.total_pages || 1;
    }
    const matches = managerMatches(models, name);
    if (matches.length === 1) { navigate(matches[0]); return; }
    if (!matches.length) { status.textContent = "This LoRA is not indexed in MooBox yet. Open the library and rescan its model folder."; return; }
    status.textContent = "Several files have this name. Choose the one you want to open:";
    for (const model of matches) {
      const choice = document.createElement("button");
      choice.type = "button";
      choice.textContent = model.file_path || [model.folder, model.file_name].filter(Boolean).join("/");
      choice.addEventListener("click", () => navigate(model));
      choices.append(choice);
    }
  } catch {
    status.textContent = "MooBox LM is not running. Start ComfyUI without MOOBOX_MANAGER=0.";
  }
}
