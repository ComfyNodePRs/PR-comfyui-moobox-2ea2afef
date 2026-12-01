"""Wildcard packs: reading a pack file, its keys, their checks and the effective key.
No ComfyUI imports; a ZIP is read in memory and never extracted."""
from __future__ import annotations

import io
import json
import posixpath
import zipfile
from dataclasses import dataclass, field

import yaml

MAX_PACK = 256 * 1024 * 1024
MAX_SOURCE = 16 * 1024 * 1024
MAX_MEMBERS = 20_000
MAX_UNPACKED = 512 * 1024 * 1024
MAX_ERRORS = 50
MAX_UNSUPPORTED = 500
MAX_ENTRIES = 5000
FORMATS = {".txt": "txt", ".yaml": "yaml", ".yml": "yaml", ".json": "json"}
PACK_EXTENSIONS = (*FORMATS, ".zip")


def normal_key(text: str) -> str:
    """`\\` becomes `/`, outer slashes go, lower case (`ui/utils/wildcards.ts`)."""
    return text.replace("\\", "/").strip("/").lower()


def effective_key(key: str, namespace: str, alias: str = "") -> str:
    """The key a prompt writes for a source key under a prefix and an alias (`effectiveWildcardKey` of the UI)."""
    name = alias.strip() or key
    prefix = normal_key(namespace.strip())
    return normal_key(f"{prefix}/{normal_key(name)}" if prefix else name)


def reference_problem(key: str) -> str | None:
    """Why `__<key>__` cannot be written for this key, or None."""
    if "__" in key:
        return "contains __"
    if not (key[:1].isalnum() and key[-1:].isalnum()):
        return "does not start and end with a letter or digit"
    if any(not (char.isalnum() or char in " _-./") for char in key):
        return "has characters outside letters, digits, space, _ - . /"
    return None


@dataclass
class Source:
    key: str
    path: str
    values: list[str]


@dataclass
class Pack:
    sources: list[Source] = field(default_factory=list)
    formats: set[str] = field(default_factory=set)
    errors: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)

    @property
    def format(self) -> str:
        return "" if not self.formats else next(iter(self.formats)) if len(self.formats) == 1 else "mixed"

    def error(self, text: str) -> None:
        if len(self.errors) < MAX_ERRORS:
            self.errors.append(text)

    def skip(self, name: str) -> None:
        if len(self.unsupported) < MAX_UNSUPPORTED:
            self.unsupported.append(name)

    def add(self, key: str, path: str, values: list[str], label: str) -> None:
        key = normal_key(key)
        if any(source.key == key for source in self.sources):
            self.error(f"{label}: the key {key} is defined twice; the first definition is kept.")
            return
        self.sources.append(Source(key, path, values))

    def entries(self) -> list[dict]:
        """The `entries` of the list item without the effective key, sorted by source key."""
        ordered = sorted(self.sources, key=lambda source: source.key)[:MAX_ENTRIES]
        return [{"key": source.key, "source_path": source.path, "values_count": len(source.values), "reference_problem": reference_problem(source.key)} for source in ordered]


def _text_of(value) -> str:
    return ("true" if value else "false") if isinstance(value, bool) else str(value)


def _decode(data: bytes, label: str, pack: Pack) -> str:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        pack.error(f"{label} is not valid UTF-8; the unreadable bytes were replaced.")
        text = data.decode("utf-8", "replace")
    return text.removeprefix("﻿")


def _tree(node, path: list[str], label: str, member: str, pack: Pack) -> None:
    """Mapping keys down to a list (or a scalar, a list of one) give one source each."""
    if isinstance(node, dict):
        for name, child in node.items():
            _tree(child, [*path, _text_of(name)], label, member, pack)
        return
    if not path:
        pack.error(f"{label} holds no mapping of keys.")
        return
    items = node if isinstance(node, list) else [] if node is None else [node]
    values = []
    for item in items:
        if isinstance(item, (dict, list)):
            pack.error(f"{label}: an entry of {'/'.join(path)} is no text and was skipped.")
        elif item is not None:
            values.append(_text_of(item))
    pack.add("/".join(path), member, values, label)


def _source(name: str, member: str, key: str, data: bytes, pack: Pack) -> None:
    """Read one source: a plain file (member "") or a ZIP member. `key` is the source key of a .txt file."""
    kind = FORMATS[posixpath.splitext(name)[1].lower()]
    label = member or name
    text = _decode(data, label, pack)
    if kind == "txt":
        values = [line.strip() for line in text.splitlines()]
        pack.formats.add(kind)
        pack.add(key, member, [value for value in values if value and not value.startswith("#")], label)
        return
    try:
        document = yaml.safe_load(text) if kind == "yaml" else json.loads(text)
    except (yaml.YAMLError, ValueError) as problem:
        pack.error(f"{label} could not be read: {str(problem).splitlines()[0] if str(problem) else 'invalid'}.")
        return
    pack.formats.add(kind)
    _tree(document, [], label, member, pack)


def parse_pack(name: str, data: bytes) -> Pack:
    """The pack of a file named `name` with these bytes."""
    pack = Pack()
    extension = posixpath.splitext(name)[1].lower()
    if extension != ".zip":
        if len(data) > MAX_SOURCE:
            pack.error(f"{name} is larger than 16 MiB and was not read.")
        else:
            _source(name, "", posixpath.splitext(name)[0], data, pack)
        return pack
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        pack.error(f"{name} is not a readable ZIP file.")
        return pack
    with archive:
        members = [member for member in archive.infolist() if not member.is_dir()]
        if len(members) > MAX_MEMBERS:
            pack.error(f"{name} holds more than {MAX_MEMBERS} files; the rest was not read.")
        readable, unpacked = [], 0
        for index, member in enumerate(members):
            path = member.filename
            parts = path.replace("\\", "/").split("/")
            supported = posixpath.splitext(path)[1].lower() in FORMATS
            if index >= MAX_MEMBERS or not supported or member.flag_bits & 1 or member.file_size > MAX_SOURCE or path.startswith(("/", "\\")) or ":" in parts[0] or ".." in parts:
                pack.skip(path)
                continue
            unpacked += member.file_size
            if unpacked > MAX_UNPACKED:
                if unpacked - member.file_size <= MAX_UNPACKED:
                    pack.error(f"{name} unpacks to more than 512 MiB; the rest was not read.")
                pack.skip(path)
                continue
            readable.append(member)
        tops = {member.filename.replace("\\", "/").split("/")[0] for member in readable}
        single_top = len(tops) == 1 and all("/" in member.filename.replace("\\", "/") for member in readable)
        for member in readable:
            inner = member.filename.replace("\\", "/")
            key = posixpath.splitext(inner.split("/", 1)[1] if single_top else inner)[0]
            try:
                content = archive.read(member)
            except (zipfile.BadZipFile, NotImplementedError, OSError, RuntimeError):
                pack.error(f"{member.filename} could not be unpacked.")
                continue
            _source(inner, member.filename, key, content, pack)
    return pack
