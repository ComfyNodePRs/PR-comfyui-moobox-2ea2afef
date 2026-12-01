"""The usage collector: which models a finished run used, kept in manager.db. No aiohttp or ComfyUI imports."""
from __future__ import annotations

import logging
import re
import sqlite3
import time
from datetime import datetime, timedelta

from .library import MODEL_EXTENSIONS, enabled_libraries
from .sidecar import DetailError

log = logging.getLogger(__name__)

RUN_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
FIELDS = {"loras": "loras", "checkpoints": "checkpoints", "embeddings": "embeddings", "other": "other"}
MAX_NAMES = 256
MAX_NAME_LENGTH = 1024
REMEMBERED_RUNS = 1000
KEEP_DAYS = 400
SHA = re.compile(r"^[0-9a-f]{64}$")


def day_of(epoch: float) -> str:
    return datetime.fromtimestamp(epoch).strftime("%Y-%m-%d")


def invalid(message: str) -> DetailError:
    return DetailError("invalid_parameter", message, 400)


def validate(body) -> tuple[str, dict[str, list[str]]]:
    if not isinstance(body, dict):
        raise invalid("The request body must be a JSON object.")
    run_id = body.get("run_id")
    if not isinstance(run_id, str) or not RUN_ID.match(run_id):
        raise invalid("run_id must be 1 to 128 characters of letters, digits, . _ : and -.")
    names: dict[str, list[str]] = {}
    for key in FIELDS:
        value = body.get(key)
        if value is None:
            names[key] = []
            continue
        if not isinstance(value, list) or len(value) > MAX_NAMES or any(not isinstance(item, str) or len(item) > MAX_NAME_LENGTH for item in value):
            raise invalid(f"{key} must be a list of at most {MAX_NAMES} names of at most {MAX_NAME_LENGTH} characters.")
        names[key] = value
    return run_id, names


def resolve(connection: sqlite3.Connection, library: str, name: str, order: list[str]):
    """The cached model a loader name stands for (all libraries, excluded models included), or None."""
    text = name.strip().replace("\\", "/").lstrip("/")
    if library == "embeddings" and text.casefold().startswith("embedding:"):
        text = text[len("embedding:"):].lstrip("/")
    lower = text.casefold()
    for extension in MODEL_EXTENSIONS:
        if lower.endswith(extension):
            lower = lower[: -len(extension)]
            break
    if not lower:
        return None
    rows = [row for extension in MODEL_EXTENSIONS for row in connection.execute("SELECT * FROM models WHERE library = ? AND rel_lower = ?", (library, lower + extension))]
    if not rows:
        rows = connection.execute("SELECT * FROM models WHERE library = ? AND s_file = ?", (library, lower.rsplit("/", 1)[-1])).fetchall()
    if not rows:
        return None
    rows.sort(key=lambda row: (row["ext"] != ".safetensors", order.index(row["root"]) if row["root"] in order else len(order), row["key_rel"]))
    return rows[0]


def add_use(connection: sqlite3.Connection, library: str, sha: str, day: str, count: int = 1) -> None:
    connection.execute("INSERT INTO usage (library, sha256, count, last_used) VALUES (?, ?, ?, ?) ON CONFLICT(library, sha256) DO UPDATE SET count = count + excluded.count, "
                       "last_used = CASE WHEN last_used IS NULL OR last_used < excluded.last_used THEN excluded.last_used ELSE last_used END", (library, sha, count, day))
    connection.execute("INSERT INTO usage_days (library, sha256, day, count) VALUES (?, ?, ?, ?) ON CONFLICT(library, sha256, day) DO UPDATE SET count = count + excluded.count", (library, sha, day, count))


def counter(connection: sqlite3.Connection) -> int:
    row = connection.execute("SELECT value FROM kv WHERE key = 'usage_runs'").fetchone()
    return int(row[0]) if row else 0


def bump_counter(connection: sqlite3.Connection, amount: int = 1) -> None:
    connection.execute("INSERT INTO kv (key, value) VALUES ('usage_runs', ?) ON CONFLICT(key) DO UPDATE SET value = CAST(value AS INTEGER) + excluded.value", (str(amount),))


def fold_pending(connection: sqlite3.Connection) -> int:
    """Count the uses that waited for a hash as soon as the hash table holds one for the same path, size and modification time."""
    if connection.execute("SELECT 1 FROM usage_pending LIMIT 1").fetchone() is None:
        return 0
    rows = connection.execute("SELECT p.library, p.path, p.day, p.count, h.sha256 FROM usage_pending p JOIN hashes h ON h.path = p.path AND h.size = p.size AND h.mtime_ns = p.mtime_ns").fetchall()
    if not rows:
        return 0
    connection.execute("BEGIN IMMEDIATE")
    try:
        for row in rows:
            if connection.execute("DELETE FROM usage_pending WHERE library = ? AND path = ? AND day = ?", (row["library"], row["path"], row["day"])).rowcount:
                add_use(connection, row["library"], row["sha256"], row["day"], row["count"])
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    return len(rows)


def prune(connection: sqlite3.Connection, today: str) -> None:
    """Once a day: day counts and pending entries older than 400 days go; totals stay."""
    row = connection.execute("SELECT value FROM kv WHERE key = 'usage_pruned'").fetchone()
    if row and row[0] == today:
        return
    oldest = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    connection.execute("DELETE FROM usage_days WHERE day < ?", (oldest,))
    connection.execute("DELETE FROM usage_pending WHERE day < ?", (oldest,))
    connection.execute("INSERT INTO kv (key, value) VALUES ('usage_pruned', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (today,))


def record_sync(connection: sqlite3.Connection, run_id: str, names: dict[str, list[str]], now: float, enabled: list[str], orders: dict[str, list[str]]) -> dict:
    day = day_of(now)
    counted = {key: 0 for key in FIELDS}
    pending, unresolved = [], []
    connection.execute("BEGIN IMMEDIATE")
    try:
        if connection.execute("SELECT 1 FROM usage_runs WHERE run_id = ?", (run_id,)).fetchone():
            connection.rollback()
            return {"success": True, "recorded": False, "duplicate": True, "run_id": run_id}
        connection.execute("INSERT INTO usage_runs (run_id, at) VALUES (?, ?)", (run_id, now))
        connection.execute("DELETE FROM usage_runs WHERE seq <= (SELECT MAX(seq) FROM usage_runs) - ?", (REMEMBERED_RUNS,))
        bump_counter(connection)
        for library in FIELDS:
            hashes: set[str] = set()
            waiting: dict[str, sqlite3.Row] = {}
            for name in names[library]:
                row = resolve(connection, library, name, orders.get(library, [])) if library in enabled else None
                if row is None:
                    unresolved.append({"library": library, "name": name})
                elif row["sha256"]:
                    hashes.add(row["sha256"])
                elif row["file_path"] not in waiting:
                    waiting[row["file_path"]] = row
                    pending.append({"library": library, "name": name})
            for sha in hashes:
                add_use(connection, library, sha, day)
            for row in waiting.values():
                connection.execute("INSERT INTO usage_pending (library, path, size, mtime_ns, day, count) VALUES (?, ?, ?, ?, ?, 1) ON CONFLICT(library, path, day) DO UPDATE SET count = count + 1, size = excluded.size, mtime_ns = excluded.mtime_ns",
                                   (library, row["file_path"], row["size"], row["mtime_ns"], day))
            counted[library] = len(hashes)
        prune(connection, day)
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    log.info("Usage recorded: %s", ", ".join(f"{key} {value}" for key, value in counted.items()))
    return {"success": True, "recorded": True, "duplicate": False, "run_id": run_id, "day": day, "counted": counted, "pending": pending, "unresolved": unresolved}


def import_legacy(connection: sqlite3.Connection, data) -> dict:
    """Merge the earlier usage file into the usage tables. For the switch-over phase: it runs once, a second call changes nothing."""
    if not isinstance(data, dict):
        raise invalid("The usage file is not a JSON object.")
    if connection.execute("SELECT 1 FROM kv WHERE key = 'usage_legacy_imported'").fetchone():
        return {"imported": False, "hashes": 0, "days": 0, "runs": 0}
    hashes = days = 0
    connection.execute("BEGIN IMMEDIATE")
    try:
        for library in ("loras", "checkpoints", "embeddings"):
            entries = data.get(library)
            for sha, entry in (entries.items() if isinstance(entries, dict) else ()):
                if not isinstance(sha, str) or not SHA.match(sha.lower()) or not isinstance(entry, dict):
                    continue
                sha = sha.lower()
                history = {day: count for day, count in (entry.get("history") or {}).items()
                           if isinstance(day, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) and isinstance(count, int) and not isinstance(count, bool) and count > 0}
                total = entry.get("total")
                total = total if isinstance(total, int) and not isinstance(total, bool) and total >= 0 else sum(history.values())
                last = max(history) if history else None
                connection.execute("INSERT INTO usage (library, sha256, count, last_used) VALUES (?, ?, ?, ?) ON CONFLICT(library, sha256) DO UPDATE SET count = count + excluded.count, "
                                   "last_used = CASE WHEN last_used IS NULL OR last_used < excluded.last_used THEN excluded.last_used ELSE last_used END", (library, sha, total, last))
                for day, count in history.items():
                    connection.execute("INSERT INTO usage_days (library, sha256, day, count) VALUES (?, ?, ?, ?) ON CONFLICT(library, sha256, day) DO UPDATE SET count = count + excluded.count", (library, sha, day, count))
                    days += 1
                hashes += 1
        sent = data.get("last_sent")
        for library, entries in (sent.items() if isinstance(sent, dict) else ()):
            for sha, stamp in (entries.items() if isinstance(entries, dict) else ()):
                if library in ("loras", "checkpoints", "embeddings") and isinstance(sha, str) and SHA.match(sha.lower()) and isinstance(stamp, (int, float)) and not isinstance(stamp, bool):
                    connection.execute("INSERT INTO usage (library, sha256, count, last_sent) VALUES (?, ?, 0, ?) ON CONFLICT(library, sha256) DO UPDATE SET last_sent = excluded.last_sent", (library, sha.lower(), float(stamp)))
        runs = data.get("total_executions")
        runs = runs if isinstance(runs, int) and not isinstance(runs, bool) and runs > 0 else 0
        bump_counter(connection, runs)
        connection.execute("INSERT INTO kv (key, value) VALUES ('usage_legacy_imported', '1')")
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    return {"imported": True, "hashes": hashes, "days": days, "runs": runs}


class UsageService:
    def __init__(self, library, clock=time.time):
        self.library = library
        self.now = clock

    async def record(self, body) -> dict:
        run_id, names = validate(body)
        settings = await self.library.settings.get()
        roots = self.library.roots(settings)
        orders = {name: [root.path for root in group] for name, group in roots.items()}
        enabled = enabled_libraries(settings)
        now = self.now()
        try:
            return await self.library.read(lambda connection: record_sync(connection, run_id, names, now, enabled, orders))
        except sqlite3.Error as error:
            raise DetailError("storage_error", f"The usage could not be stored: {error}", 500) from None

    async def record_sent(self, names: list[str]) -> None:
        """`last sent` = now for every LoRA these loader names resolve to that has a sha256."""
        order = [root.path for root in self.library.roots(await self.library.settings.get())["loras"]]
        now = int(self.now())

        def work(connection: sqlite3.Connection) -> None:
            hashes = {row["sha256"] for row in (resolve(connection, "loras", name, order) for name in names) if row is not None and row["sha256"]}
            connection.executemany("INSERT INTO usage (library, sha256, count, last_sent) VALUES ('loras', ?, 0, ?) ON CONFLICT(library, sha256) DO UPDATE SET last_sent = excluded.last_sent",
                                   [(sha, now) for sha in hashes])
            connection.commit()
        try:
            await self.library.read(work)
        except sqlite3.Error as error:
            raise DetailError("storage_error", f"The send could not be stored: {error}", 500) from None

    async def import_legacy(self, data) -> dict:
        try:
            return await self.library.read(lambda connection: import_legacy(connection, data))
        except sqlite3.Error as error:
            raise DetailError("storage_error", f"The usage could not be stored: {error}", 500) from None
