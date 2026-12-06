import { tagList, tagText } from "./autocomplete.js";
import { glyph } from "./icons.js";
import { browseTags, bumpUsage, promptTags, toggleTag } from "./tags.js";
import "./styles.js";

const USAGE_KEY = "moobox.tagUsage";
const USAGE_CAP = 300;
const PAGE = 96;
const MODES = [["popular", "Popular"], ["used", "Most used"]];
const HINTS = "Type to filter · Arrows Move · Enter Add/Remove · Tab Popular/Most used · Esc Close";
// One tag browser at a time, appended to the body; it closes on Escape, its close button, the backdrop or node removal.
let browser;

function element(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
}

function readUsage() {
  try {
    return JSON.parse(localStorage.getItem(USAGE_KEY)) || {};
  } catch {
    return {};
  }
}

// Counts the tags added from the picker and the browser; "Most used" is built from them.
export function recordTag(text) {
  try {
    localStorage.setItem(USAGE_KEY, JSON.stringify(bumpUsage(readUsage(), text, USAGE_CAP)));
  } catch {
    // Usage counts are a convenience; blocked storage only loses them.
  }
}

export function closeTagBrowser(owner) {
  if (browser?.owner === owner) browser.close();
}

export function openTagBrowser(node, area, anchor) {
  browser?.close();
  let mode = "popular", shown = PAGE, hits = [], chips = [], active = 0, entries = [], timer, closed = false, ready = false;
  const backdrop = element("div", "mb-popup mb-quick-backdrop");
  const dialog = element("div", "mb-quick");
  dialog.setAttribute("role", "dialog");
  dialog.setAttribute("aria-modal", "true");
  dialog.setAttribute("aria-label", "Browse tags");
  dialog.tabIndex = -1;
  const heading = element("div", "mb-identity");
  heading.append(element("strong", "mb-quick-title", "Browse tags"), element("span", "mb-muted", `Add to ${node.title || "MooBox Tag Prompt"} (#${node.id})`));
  const closeButton = element("button", "mb-btn mb-icon");
  closeButton.type = "button";
  closeButton.dataset.variant = "ghost";
  closeButton.title = "Close";
  closeButton.setAttribute("aria-label", "Close");
  closeButton.append(glyph("close"));
  const head = element("div", "mb-quick-head");
  head.append(heading, closeButton);
  const tabs = element("div", "mb-tabs");
  tabs.setAttribute("role", "tablist");
  const input = element("input", "mb-input mb-search");
  input.type = "search";
  input.autocomplete = "off";
  input.placeholder = "Filter tags…";
  input.setAttribute("aria-label", "Filter tags");
  const tools = element("div", "mb-quick-tools");
  tools.append(input);
  const grid = element("div", "mb-tag-grid");
  const list = element("div", "mb-quick-list");
  list.append(grid);
  const status = element("span", "mb-status");
  status.setAttribute("role", "status");
  const foot = element("div", "mb-quick-foot");
  foot.append(status, element("span", "mb-quick-hints", HINTS));
  dialog.append(head, tabs, tools, list, foot);
  backdrop.append(dialog);

  const close = () => {
    if (closed) return;
    closed = true;
    browser = undefined;
    clearTimeout(timer);
    backdrop.remove();
    anchor.setAttribute("aria-expanded", "false");
  };

  const updateStatus = () => {
    const total = mode === "popular" && !input.value.trim() ? ` of ${entries.length.toLocaleString("en")}` : "";
    status.textContent = ready ? `${hits.length.toLocaleString("en")}${total} shown · ${promptTags(area.value).length} in prompt` : "Loading tags…";
  };

  const fill = (from) => {
    const current = new Set(promptTags(area.value).map((tag) => tag.toLowerCase()));
    const added = hits.slice(from).map((hit, offset) => {
      const chip = element("button", "mb-btn mb-tag-chip");
      chip.type = "button";
      chip.tabIndex = -1;
      chip.setAttribute("aria-pressed", String(current.has(hit.text.toLowerCase())));
      chip.append(element("span", "mb-quick-name", hit.text), element("span", "mb-muted", hit.count.toLocaleString("en")));
      chip.addEventListener("mousedown", (event) => event.preventDefault());
      chip.addEventListener("click", () => { setActive(from + offset); toggle(from + offset); input.focus(); });
      return chip;
    });
    chips.push(...added);
    grid.append(...added);
  };

  const render = () => {
    shown = PAGE;
    active = 0;
    hits = browseTags(entries, readUsage(), input.value, mode === "used", shown, tagText);
    chips = [];
    grid.replaceChildren();
    if (!hits.length && ready) {
      grid.append(element("p", "mb-muted mb-tag-empty", input.value.trim() ? "No tags match." : mode === "used" ? "Nothing here yet. Tags you add from this window or the Add a tag field show up here." : "No tag list yet. Download one under Settings, MooBox, Tag autocomplete."));
    }
    fill(0);
    setActive(0);
    list.scrollTop = 0;
    updateStatus();
  };

  const more = () => {
    const next = browseTags(entries, readUsage(), input.value, mode === "used", shown + PAGE, tagText);
    if (next.length === hits.length) return false;
    shown += PAGE;
    const from = hits.length;
    hits = next;
    fill(from);
    updateStatus();
    return true;
  };

  function setActive(index) {
    while (index >= chips.length && more());
    index = Math.max(0, Math.min(chips.length - 1, index));
    chips[active]?.classList.remove("mb-selected");
    active = index;
    chips[index]?.classList.add("mb-selected");
    chips[index]?.scrollIntoView({ block: "nearest" });
  }

  function toggle(index) {
    const hit = hits[index];
    if (!hit) return;
    const wasAdded = chips[index].getAttribute("aria-pressed") === "true";
    area.value = toggleTag(area.value, hit.text);
    node.setDirtyCanvas(true, true);
    if (!wasAdded) recordTag(hit.text);
    chips[index].setAttribute("aria-pressed", String(!wasAdded));
    updateStatus();
  }

  const setMode = (name) => {
    mode = name;
    for (const choice of tabs.children) choice.setAttribute("aria-selected", String(choice.dataset.mode === name));
    render();
  };
  for (const [name, text] of MODES) {
    const choice = element("button", "mb-btn", text);
    choice.type = "button";
    choice.dataset.variant = "ghost";
    choice.dataset.mode = name;
    choice.setAttribute("role", "tab");
    choice.addEventListener("click", () => { setMode(name); input.focus(); });
    tabs.append(choice);
  }

  const columns = () => getComputedStyle(grid).gridTemplateColumns.split(" ").length;
  input.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(render, 120);
  });
  input.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: columns(), ArrowUp: -columns() }[event.key];
    if (step) setActive(active + step);
    else if (event.key === "Enter") toggle(active);
    else if (event.key === "Tab") setMode(mode === "popular" ? "used" : "popular");
    else return;
    event.preventDefault();
  });
  list.addEventListener("scroll", () => {
    if (list.scrollTop + list.clientHeight > list.scrollHeight - 200) more();
  });
  // Keys typed in the dialog stay out of ComfyUI's shortcuts.
  dialog.addEventListener("keydown", (event) => {
    event.stopPropagation();
    if (event.key === "Escape") { event.preventDefault(); close(); anchor.focus(); }
  });
  closeButton.addEventListener("click", () => { close(); anchor.focus(); });
  backdrop.addEventListener("pointerdown", (event) => {
    if (event.target === backdrop) close();
  });
  document.body.append(backdrop);
  anchor.setAttribute("aria-expanded", "true");
  browser = { owner: area, close };
  setMode("popular");
  input.focus();
  tagList().then((all) => {
    if (closed) return;
    entries = all;
    ready = true;
    render();
  });
}
