"""The route coverage cross-check. Run it for a report:

    python tests/route_coverage.py

It lists the routes the manager registers, compares them with route_coverage.json in both directions, and scans the three clients for every
path literal under /api/lm that they call, showing which of them the manager does not serve.
"""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FIXTURE = ROOT / "tests" / "manager" / "fixtures" / "secondary" / "route_coverage.json"
CLIENTS = {
    "ui": [ROOT / "ui" / "src" / "api"],
    "mb": [ROOT / "web"],
    # The browser extension lives in its own repository: set MOOBOX_EXTENSION_SRC to its src folder to scan it too.
    "ext": [Path(os.environ["MOOBOX_EXTENSION_SRC"])] if os.environ.get("MOOBOX_EXTENSION_SRC") else [],
}
LITERAL = re.compile(r"""['"`]((?:/api)?/lm/[A-Za-z0-9_\-/{}$.?=&:]*)""")
HELPER = re.compile(r"""request(?:Blob)?(?:<[^()]*>)?\(\s*[`'"]([^`'"]+)[`'"]""", re.S)
PARAM = re.compile(r"\$\{[^}]*\}|\{[^}]*\}")


def registered() -> set[tuple[str, str]]:
    from manager.devserver import make_app
    app = make_app(tempfile.mkdtemp(), folders=lambda name: [])
    found = set()
    for resource in app.router.resources():
        info = resource.get_info()
        raw = info.get("formatter") or info.get("path") or ""
        if not raw.startswith("/lm/") or raw.startswith("/lm-ui") or "{tail}" in raw:
            continue
        path = re.sub(r"\{prefix\}", "{prefix}", raw[len("/lm/"):])
        for route in resource:
            if route.method not in ("HEAD", "*"):
                found.add((route.method, path))
    return found


def normal(path: str) -> str:
    path = path.split("?")[0].replace("/api/lm/", "").replace("/lm/", "").rstrip("/")
    path = re.sub(r"^(?:\$\{[^}]*\}|loras|checkpoints|embeddings|other)(?=/)", "{prefix}", path)
    return PARAM.sub("{}", path)


def client_paths() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for client, folders in CLIENTS.items():
        paths = set()
        for folder in folders:
            for file in folder.rglob("*"):
                if file.suffix in (".ts", ".js", ".mjs") and "node_modules" not in file.parts and "tests" not in file.parts:
                    text = file.read_text(encoding="utf-8", errors="replace")
                    for match in LITERAL.finditer(text):
                        paths.add(normal(match.group(1)))
                    if client == "ui":
                        for match in HELPER.finditer(text):
                            paths.add(normal("/lm/" + match.group(1)))
        found[client] = {path for path in paths if path and path not in ("...", "{}") and not path.endswith("...")}
    return found


def compare() -> dict:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    built = {(item["method"], item["path"]) for item in data["routes"] if item["state"] == "built"}
    unbuilt = {(item["method"], item["path"]) for item in data["routes"] if item["state"] != "built"}
    served = registered()
    return {"missing": sorted(built - served), "unexpected": sorted(served - built), "built_but_registered": sorted(unbuilt & served), "registered": len(served), "listed_built": len(built)}


def unmatched(clients: dict[str, set[str]], served: set[tuple[str, str]]) -> dict[str, list[str]]:
    shapes = {normal("/lm/" + path) for _, path in served}
    return {client: sorted(path for path in paths if path not in shapes and not any(shape.startswith(path + "/") or shape.startswith(path.split("${")[0].rstrip("/") + "/") and "${" in path for shape in shapes)) for client, paths in clients.items()}


if __name__ == "__main__":
    result = compare()
    print(f"registered {result['registered']}, built in route_coverage.json {result['listed_built']}")
    for key in ("missing", "unexpected", "built_but_registered"):
        print(f"\n{key}: {len(result[key])}")
        for method, path in result[key]:
            print(f"  {method} {path}")
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    states = {(item["method"], item["path"]): item for item in data["routes"]}
    served = registered()
    print("\nclient path literals not served by manager/ (a literal may be a path prefix or a helper; check against route_coverage.json `state`):")
    for client, paths in unmatched(client_paths(), served).items():
        print(f"\n[{client}] {len(paths)}")
        for path in paths:
            status = sorted({f"{route['method']} {route['state']}" for key, route in states.items() if normal('/lm/' + key[1]) == path})
            print(f"  {path}  ->  {', '.join(status) or 'not listed'}")
