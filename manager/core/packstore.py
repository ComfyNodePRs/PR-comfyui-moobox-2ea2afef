"""Storage of wildcard packs: keys and values per pack, the activation per pack path and the active revision.
Blocking sqlite3 calls for worker threads; no ComfyUI imports. Keys and values follow the model row (ON DELETE CASCADE); the
activation is user state keyed by path, so a scan, a schema rebuild and a cache reset keep it."""
from __future__ import annotations

import json
import sqlite3
import sys
from collections.abc import Callable, Mapping

from .wildcardpack import Source, effective_key, reference_problem

FOLDED = sys.platform == "win32"
# The models column the activation key equals: paths compare without regard to case on Windows.
PATH_COLUMN = "path_lower" if FOLDED else "file_path"
CHUNK = 500


def activation_key(path: str) -> str:
    return path.casefold() if FOLDED else path


def activation(connection: sqlite3.Connection, path: str) -> tuple[bool, str, dict]:
    """(active, namespace, aliases) of a pack path; inactive with empty settings when nothing is stored."""
    row = connection.execute("SELECT active, namespace, aliases FROM wc_activation WHERE path_key = ?", (activation_key(path),)).fetchone()
    return (bool(row[0]), row[1], json.loads(row[2])) if row else (False, "", {})


def save_pack(connection: sqlite3.Connection, model_id: int, path: str, sources: list[Source]) -> None:
    """Replace the keys and values of a pack; effective keys follow its stored namespace and aliases."""
    _, namespace, aliases = activation(connection, path)
    connection.execute("DELETE FROM wc_keys WHERE model_id = ?", (model_id,))
    connection.execute("DELETE FROM wc_values WHERE model_id = ?", (model_id,))
    connection.executemany("INSERT INTO wc_keys (model_id, source_key, source_path, value_count, problem, effective_key) VALUES (?, ?, ?, ?, ?, ?)",
                           [(model_id, source.key, source.path, len(source.values), reference_problem(source.key), effective_key(source.key, namespace, aliases.get(source.key, ""))) for source in sources])
    connection.executemany("INSERT INTO wc_values (model_id, source_key, position, value) VALUES (?, ?, ?, ?)",
                           [(model_id, source.key, position, value) for source in sources for position, value in enumerate(source.values)])


def bump(connection: sqlite3.Connection) -> None:
    connection.execute("UPDATE kv SET value = CAST(value AS INTEGER) + 1 WHERE key = 'wildcards_revision'")


def revision(connection: sqlite3.Connection) -> int:
    row = connection.execute("SELECT value FROM kv WHERE key = 'wildcards_revision'").fetchone()
    return int(row[0]) if row else 0


def store_activation(connection: sqlite3.Connection, model_id: int, path: str, active: bool, namespace: str, aliases: dict) -> None:
    """Save the activation of a pack, give its keys their effective keys and raise the active revision."""
    connection.execute("INSERT INTO wc_activation (path_key, active, namespace, aliases) VALUES (?, ?, ?, ?) "
                       "ON CONFLICT(path_key) DO UPDATE SET active = excluded.active, namespace = excluded.namespace, aliases = excluded.aliases",
                       (activation_key(path), int(active), namespace, json.dumps(aliases, ensure_ascii=False)))
    keys = [row[0] for row in connection.execute("SELECT source_key FROM wc_keys WHERE model_id = ?", (model_id,))]
    connection.executemany("UPDATE wc_keys SET effective_key = ? WHERE model_id = ? AND source_key = ?",
                           [(effective_key(key, namespace, aliases.get(key, "")), model_id, key) for key in keys])
    bump(connection)


def follow(connection: sqlite3.Connection, removed: list[str], added: list[str]) -> None:
    """After a file operation: a moved pack keeps its activation under the new path (pairs in order); a deleted one loses it."""
    if removed and len(removed) == len(added):
        for old, new in zip(removed, added):
            connection.execute("UPDATE OR REPLACE wc_activation SET path_key = ? WHERE path_key = ?", (activation_key(new), activation_key(old)))
    elif removed and not added:
        connection.executemany("DELETE FROM wc_activation WHERE path_key = ?", [(activation_key(path),) for path in removed])
    else:
        return
    bump(connection)


def decorate(connection: sqlite3.Connection, items: list[dict]) -> list[dict]:
    """Add the activation fields and the effective keys to list items of the wildcard library."""
    for item in items:
        active, namespace, aliases = activation(connection, item["file_path"])
        item.update(active=active, activation_namespace=namespace, activation_aliases=aliases)
        for entry in item.get("entries", []):
            entry["effective_key"] = effective_key(entry["key"], namespace, aliases.get(entry["key"], ""))
    return items


ACTIVE = (f"FROM wc_keys k JOIN models m ON m.id = k.model_id JOIN wc_activation a ON a.path_key = m.{PATH_COLUMN} "
          "WHERE a.active = 1 AND m.library = ?")


def owners(connection: sqlite3.Connection, library: str, keys: list[str], model_id: int) -> dict[str, list[dict]]:
    """Per effective key the other active packs that own it: [{resource_id, source}]."""
    found: dict[str, list[dict]] = {}
    for start in range(0, len(keys), CHUNK):
        part = keys[start:start + CHUNK]
        rows = connection.execute(f"SELECT k.effective_key, m.file_path, k.source_key {ACTIVE} AND m.id != ? AND k.effective_key IN ({','.join('?' * len(part))})",
                                  [library, model_id, *part])
        for row in rows:
            found.setdefault(row[0], []).append({"resource_id": row[1], "source": row[2]})
    return found


def active_keys(connection: sqlite3.Connection, library: str) -> list[tuple[str, str, int, str]]:
    """(effective key, owner path, model id, source key) of every key of the active packs, packs in owner order (case-folded path)."""
    packs = connection.execute(f"SELECT m.id, m.file_path FROM models m JOIN wc_activation a ON a.path_key = m.{PATH_COLUMN} WHERE a.active = 1 AND m.library = ?", (library,)).fetchall()
    packs.sort(key=lambda pack: (pack[1].casefold(), pack[1]))
    keys: dict[int, list[tuple[str, str]]] = {pack[0]: [] for pack in packs}
    ids = list(keys)
    for start in range(0, len(ids), CHUNK):
        part = ids[start:start + CHUNK]
        for model_id, source, key in connection.execute(f"SELECT model_id, source_key, effective_key FROM wc_keys WHERE model_id IN ({','.join('?' * len(part))})", part):
            keys[model_id].append((key, source))
    return [(key, path, model_id, source) for model_id, path in packs for key, source in keys[model_id]]


def runtime_conflicts(rows: list[tuple[str, str, int, str]]) -> list[dict]:
    """Effective keys that two or more active packs own: {key, owners, kept}; the first owner runs."""
    owners_of: dict[str, list[str]] = {}
    for key, path, _, _ in rows:
        paths = owners_of.setdefault(key, [])
        if path not in paths:
            paths.append(path)
    return [{"key": key, "owners": paths, "kept": paths[0]} for key, paths in sorted(owners_of.items()) if len(paths) > 1]


class ActiveTable(Mapping):
    """Effective key -> values of the active packs. The keys are read at once; the values of a key only when expansion asks for
    it, so a prompt reads the values of the keys it names and no other pack. A key two packs own takes the values of the first."""

    def __init__(self, rows: list[tuple[str, str, int, str]], read: Callable[[int, str], list[str]]):
        self.owners: dict[str, tuple[int, str]] = {}
        for key, _, model_id, source in rows:
            self.owners.setdefault(key, (model_id, source))
        self.read = read
        self.values: dict[str, list[str]] = {}

    def __getitem__(self, key: str) -> list[str]:
        if key not in self.values:
            self.values[key] = self.read(*self.owners[key])
        return self.values[key]

    def __contains__(self, key) -> bool:
        return key in self.owners

    def __iter__(self):
        return iter(self.owners)

    def __len__(self) -> int:
        return len(self.owners)


def values_of(connection: sqlite3.Connection, model_id: int, source: str) -> list[str]:
    return [row[0] for row in connection.execute("SELECT value FROM wc_values WHERE model_id = ? AND source_key = ? ORDER BY position", (model_id, source))]
