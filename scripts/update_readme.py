"""Regenerate the marked parts of README.md from the code: `python scripts/update_readme.py [--check]`.

A part sits between `<!-- generated:NAME -->` and `<!-- /generated:NAME -->`; everything outside the markers is hand-written. The
description cells inside the tables are hand-written too: they are kept by node id, page address or variable name, and a new row
starts with the node's schema description, or empty. `--check` writes nothing and exits 1 when a part is stale or a description is
missing. Standard library only: the nodes are read with `ast`, so ComfyUI does not have to be importable.
"""
from __future__ import annotations

import argparse
import ast
import re
import sys
from functools import cache
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent
README = PACK / "README.md"
UI_SRC = PACK / "ui" / "src"


def marker(name: str) -> re.Pattern:
    return re.compile(rf"(<!-- generated:{name} -->\n)(.*?)(<!-- /generated:{name} -->)", re.S)


def cells(row: str) -> list[str]:
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", row.strip())[1:-1]]


def kept(block: str, key_column: int, text_column: int) -> dict[str, str]:
    """The hand-written cells of a generated table, by the first `code` in the key column."""
    found = {}
    for row in block.splitlines():
        row_cells = cells(row) if row.startswith("|") else []
        key = re.search(r"`([^`]+)`", row_cells[key_column]) if len(row_cells) > max(key_column, text_column) else None
        if key:
            found[key.group(1)] = row_cells[text_column]
    return found


def table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    return "\n".join(lines + ["| " + " | ".join(row) + " |" for row in rows]) + "\n"


# ---------------------------------------------------------------- nodes


class Module:
    def __init__(self, path: Path):
        self.tree = ast.parse(path.read_text(encoding="utf-8"))
        self.classes = {node.name: node for node in self.tree.body if isinstance(node, ast.ClassDef)}
        self.functions = {node.name: node for node in self.tree.body if isinstance(node, ast.FunctionDef)}
        self.constants = {target.id: node.value.value for node in self.tree.body if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)
                          for target in node.targets if isinstance(target, ast.Name)}

    def value(self, node: ast.expr) -> int:
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return self.constants[node.id]
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
            left, right = self.value(node.left), self.value(node.right)
            return left + right if isinstance(node.op, ast.Add) else left - right
        raise ValueError(f"cannot evaluate {ast.unparse(node)}")


@cache
def module(path: Path) -> Module:
    return Module(path)


def registered() -> list[tuple[str, Path]]:
    """The node classes of `get_node_list` in `__init__.py`, in order, with the file each is imported from."""
    tree = ast.parse((PACK / "__init__.py").read_text(encoding="utf-8"))
    files = {alias.name: PACK / f"{node.module}.py" for node in tree.body if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module for alias in node.names}
    listing = next(node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "get_node_list")
    returned = next(node.value for node in ast.walk(listing) if isinstance(node, ast.Return))
    return [(element.id, files[element.id]) for element in returned.elts]


def keywords(call: ast.Call) -> dict[str, ast.expr]:
    return {keyword.arg: keyword.value for keyword in call.keywords if keyword.arg}


def flag(value: ast.expr | None) -> bool:
    return isinstance(value, ast.Constant) and value.value is True


def socket(call: ast.Call, source: Module, extra: dict | None = None) -> tuple[str, bool, bool]:
    """(name with `{}` for an f-string value, optional, advanced) of an `io.<Type>.Input/Output(...)` call or a helper returning one."""
    if isinstance(call.func, ast.Name):
        helper = source.functions[call.func.id]
        inner = next(node.value for node in ast.walk(helper) if isinstance(node, ast.Return))
        return socket(inner, source, keywords(call))
    options = keywords(call) | (extra or {})
    kind = call.func.value.attr
    if kind == "Autogrow":
        template = keywords(options["template"])
        return f"{source.value(template['prefix'])}{{}}", False, False
    name = options.get("display_name") or (call.args[0] if call.args else None)
    if isinstance(name, ast.JoinedStr):
        text = "".join(part.value if isinstance(part, ast.Constant) else "{}" for part in name.values)
    elif isinstance(name, ast.Constant):
        text = name.value
    else:
        text = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", kind).upper()
    return text, flag(options.get("optional")), flag(options.get("advanced"))


def sockets(node: ast.expr | None, source: Module) -> list[tuple[str, bool, bool]]:
    """Labels of a schema's inputs or outputs list: a comprehension over `range` becomes `first` … `last`."""
    found = []
    for element in node.elts if isinstance(node, ast.List) else [node] if node else []:
        element = element.value if isinstance(element, ast.Starred) else element
        if isinstance(element, ast.ListComp):
            name, optional, advanced = socket(element.elt, source)
            bounds = [source.value(argument) for argument in element.generators[0].iter.args]
            first, last = (0, bounds[0] - 1) if len(bounds) == 1 else (bounds[0], bounds[1] - 1)
            found.append((f"`{name.format(first)}` … `{name.format(last)}`", optional, advanced))
        else:
            name, optional, advanced = socket(element, source)
            found.append((f"`{name.format(1)}`, `{name.format(2)}`, …" if "{}" in name else f"`{name}`", optional, advanced))
    return found


def socket_text(found: list[tuple[str, bool, bool]]) -> str:
    shown = [label + (" (optional)" if optional else "") for label, optional, advanced in found if not advanced]
    hidden = sum(advanced for _, _, advanced in found)
    return ", ".join(shown + ([f"+ {hidden} advanced"] if hidden else [])) or "none"


def schema(name: str, path: Path) -> dict:
    source = module(path)
    call = next(node for node in ast.walk(source.classes[name]) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "Schema")
    options = keywords(call)
    text = {key: options[key].value for key in ("node_id", "display_name", "category", "description") if key in options}
    return {**text, "inputs": socket_text(sockets(options.get("inputs"), source)), "outputs": socket_text(sockets(options.get("outputs"), source))}


def nodes_part(block: str) -> tuple[str, list[str]]:
    descriptions, missing, groups = kept(block, 0, 1), [], {}
    for name, path in registered():
        node = schema(name, path)
        text = descriptions.get(node["node_id"]) or node.get("description", "").replace("|", "\\|")
        if not text:
            missing.append(f"node {node['node_id']}: write its 'What it does' cell in README.md")
        groups.setdefault(node["category"], []).append([f"**{node['display_name']}**<br>`{node['node_id']}`", text, node["inputs"], node["outputs"]])
    parts = [f"**{category}**\n\n" + table(["Node", "What it does", "Inputs", "Outputs"], rows) for category, rows in groups.items()]
    return "\n".join(parts), missing


# ---------------------------------------------------------------- pages


def labels() -> dict[str, str]:
    found = {}
    for path in sorted((UI_SRC / "i18n").glob("*.ts")):
        for key, value in re.findall(r"^\s*'([\w.]+)':\s*'((?:[^'\\]|\\.)*)'", path.read_text(encoding="utf-8"), re.M):
            found.setdefault(key, value.replace("\\'", "'"))
    return found


def pages_part(block: str) -> tuple[str, list[str]]:
    router = (UI_SRC / "router.ts").read_text(encoding="utf-8")
    libraries = {name: body for name, body in re.findall(r"^  (\w+): \{\n(.*?)^  \},", (UI_SRC / "config" / "libraries.ts").read_text(encoding="utf-8"), re.M | re.S)}
    names, descriptions, missing, rows = labels(), kept(block, 1, 3), [], []
    for match in re.finditer(r"libraryRoute\('(\w+)'\)|path: '([^']+)'[^}]*?title: '([\w.]+)'", router, re.S):
        library, path, title = match.groups()
        opt_in = False
        if library:
            path, title = f"/{library}", re.search(r"title: '([\w.]+)'", libraries[library]).group(1)
            opt_in = "feature: '" in libraries[library]
        address = "/lm-ui" + re.sub(r"/:[^/]*", "", path)
        text = descriptions.get(address, "")
        if not text:
            missing.append(f"page {address}: write its 'What it is for' cell in README.md")
        rows.append([names[title], f"`{address}`", "after you switch it on in Settings" if opt_in else "always", text])
    return table(["Page", "Address", "Shown", "What it is for"], rows), missing


# ---------------------------------------------------------------- environment variables and version


def environment() -> dict[str, str]:
    """Environment variables the pack's runtime code reads (`os.environ.get`, `os.environ[...]`, `os.getenv`), with the first file."""
    found = {}
    for path in sorted([*PACK.glob("*.py"), *(PACK / "manager").rglob("*.py")]):
        source = module(path)
        for node in ast.walk(source.tree):
            if isinstance(node, ast.Call) and ast.unparse(node.func) in ("os.environ.get", "os.getenv") and node.args:
                argument = node.args[0]
            elif isinstance(node, ast.Subscript) and ast.unparse(node.value) == "os.environ":
                argument = node.slice
            else:
                continue
            name = argument.value if isinstance(argument, ast.Constant) else source.constants.get(getattr(argument, "id", ""))
            if isinstance(name, str):
                found.setdefault(name, path.relative_to(PACK).as_posix())
    return found


def environment_part(block: str) -> tuple[str, list[str]]:
    descriptions, missing, rows = kept(block, 0, 1), [], []
    for name, path in sorted(environment().items()):
        if not descriptions.get(name):
            missing.append(f"environment variable {name}: write its 'What it does' cell in README.md")
        rows.append([f"`{name}`", descriptions.get(name, ""), f"`{path}`"])
    return table(["Variable", "What it does", "Read in"], rows), missing


def version_part(block: str) -> tuple[str, list[str]]:
    version = module(PACK / "manager" / "core" / "version.py").constants["VERSION"]
    return f"Version {version}\n", []


PARTS = {"version": version_part, "pages": pages_part, "nodes": nodes_part, "environment": environment_part}


def render(text: str) -> tuple[str, list[str], list[str]]:
    """The README text with every part regenerated, the names of the parts that changed and the problems found."""
    changed, problems = [], []
    for name, build in PARTS.items():
        match = marker(name).search(text)
        if not match:
            problems.append(f"README.md has no <!-- generated:{name} --> ... <!-- /generated:{name} --> part")
            continue
        body, missing = build(match.group(2))
        problems += missing
        if body != match.group(2):
            changed.append(name)
            text = text[:match.start(2)] + body + text[match.end(2):]
    return text, changed, problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="write nothing; exit 1 when README.md is stale")
    args = parser.parse_args()
    with open(README, encoding="utf-8", newline="") as file:
        raw = file.read()
    newline = "\r\n" if "\r\n" in raw else "\n"
    text, changed, problems = render(raw.replace("\r\n", "\n"))
    for problem in problems:
        print(problem)
    if args.check:
        if changed:
            print(f"README.md is stale ({', '.join(changed)}): run python scripts/update_readme.py")
        return 1 if changed or problems else 0
    if changed:
        with open(README, "w", encoding="utf-8", newline="") as file:
            file.write(text.replace("\n", newline))
        print(f"updated: {', '.join(changed)}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
