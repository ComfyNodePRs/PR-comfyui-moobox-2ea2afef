// MooBox LM serves its web app at /lm-ui/. Paths are relative to the ComfyUI root so a reverse-proxy prefix stays.

let probe = null;
let found = false;

// moduleUrl is import.meta.url of a script in this folder, which ComfyUI serves two levels below its root.
export const managerAppUrl = (moduleUrl) => new URL("../../lm-ui/", moduleUrl).href;

// The web app matches ?open= exactly against the library's forward-slash file_path.
export function modernLoraPath(filePath) {
  if (!filePath) return null;
  return `lm-ui/loras?open=${encodeURIComponent(String(filePath).replaceAll("\\", "/"))}`;
}

// One GET of the manager's health route per page load, cached. Only a 2xx answer counts as available.
export function managerProbe(fetchApi) {
  probe ??= Promise.resolve()
    .then(() => fetchApi("/lm/health-check"))
    .then((response) => Boolean(response?.ok), () => false)
    .then((ok) => { found = ok; return ok; });
  return probe;
}

// False until the probe answered.
export const managerFound = () => found;

export function resetManagerProbe() {
  probe = null;
  found = false;
}
