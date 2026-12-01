"""The download queue, history and downloaded-versions record in manager.db. Blocking calls: callers use worker threads. No ComfyUI imports."""
from __future__ import annotations

import json
import sqlite3

from .db import Database

HISTORY_KEEP = 5000
QUEUE_LIMIT = 1000
ORDER = "priority DESC, added_at, seq"
QUEUE_FIELDS = ("download_id", "model_id", "version_id", "model_name", "version_name", "thumbnail_url", "source", "file_params", "destination", "status", "priority",
                "bytes_downloaded", "total_bytes", "error", "file_path", "part_path", "etag", "cooldowns", "retried", "added_at", "started_at", "source_params", "replace_targets", "replace_status")
HISTORY_FIELDS = ("download_id", "model_id", "version_id", "model_name", "version_name", "thumbnail_url", "source", "file_params", "destination", "status", "error",
                  "error_code", "file_path", "bytes_downloaded", "total_bytes", "progress", "added_at", "started_at", "completed_at", "is_already_exists", "part_path", "etag", "source_params", "replace_targets", "replace_status")
CARRIED = ("download_id", "model_id", "version_id", "model_name", "version_name", "thumbnail_url", "source", "file_params", "destination", "added_at", "started_at",
           "bytes_downloaded", "total_bytes", "file_path", "part_path", "etag", "source_params", "replace_targets", "replace_status", "engine", "control_path")


class DownloadStore:
    def __init__(self, database: Database):
        self.database = database

    def run(self, work):
        connection = self.database.connect()
        try:
            with connection:
                return work(connection)
        finally:
            connection.close()

    # ------------------------------------------------------------------ queue

    def queue(self) -> list[sqlite3.Row]:
        return self.run(lambda c: c.execute(f"SELECT * FROM dl_queue ORDER BY {ORDER}").fetchall())

    def get(self, download_id: str) -> sqlite3.Row | None:
        return self.run(lambda c: c.execute("SELECT * FROM dl_queue WHERE download_id = ?", (download_id,)).fetchone())

    def insert(self, row: dict) -> None:
        marks = ",".join("?" * len(row))
        self.run(lambda c: c.execute(f"INSERT INTO dl_queue ({','.join(row)}) VALUES ({marks})", list(row.values())))

    def update(self, download_id: str, **fields) -> None:
        if fields:
            self.run(lambda c: c.execute(f"UPDATE dl_queue SET {', '.join(f'{key} = ?' for key in fields)} WHERE download_id = ?", [*fields.values(), download_id]))

    def delete(self, download_id: str) -> None:
        self.run(lambda c: c.execute("DELETE FROM dl_queue WHERE download_id = ?", (download_id,)))

    def move_priority(self, download_id: str, top: bool) -> None:
        def work(c):
            edge = c.execute("SELECT MAX(priority) AS high, MIN(priority) AS low FROM dl_queue").fetchone()
            c.execute("UPDATE dl_queue SET priority = ? WHERE download_id = ?", ((edge["high"] + 1) if top else (edge["low"] - 1), download_id))
        self.run(work)

    def requeue_interrupted(self) -> None:
        self.run(lambda c: c.execute("UPDATE dl_queue SET status = 'queued' WHERE status = 'downloading'"))

    def stats(self) -> dict:
        def work(c):
            answer = {name: 0 for name in ("queued", "downloading", "paused", "completed", "failed", "canceled", "skipped")}
            for row in c.execute("SELECT status, COUNT(*) AS n FROM dl_queue GROUP BY status"):
                answer[row["status"]] = row["n"]
            for row in c.execute("SELECT status, COUNT(*) AS n FROM dl_history GROUP BY status"):
                answer[row["status"]] = row["n"]
            return answer
        return self.run(work)

    # ------------------------------------------------------------------ history

    def insert_history(self, connection, fields: dict) -> None:
        connection.execute(f"INSERT INTO dl_history ({','.join(fields)}) VALUES ({','.join('?' * len(fields))})", list(fields.values()))
        connection.execute("DELETE FROM dl_history WHERE id IN (SELECT id FROM dl_history ORDER BY completed_at DESC, id DESC LIMIT -1 OFFSET ?)", (HISTORY_KEEP,))

    def finish(self, download_id: str, **fields) -> None:
        """The row leaves the queue and enters the history in one transaction."""
        def work(c):
            row = c.execute("SELECT * FROM dl_queue WHERE download_id = ?", (download_id,)).fetchone()
            if row is None:
                return
            ended = {key: row[key] for key in CARRIED}
            ended.update(fields)
            c.execute("DELETE FROM dl_queue WHERE download_id = ?", (download_id,))
            self.insert_history(c, ended)
        self.run(work)

    def history(self, limit: int, offset: int, status: str | None) -> tuple[list[sqlite3.Row], int]:
        where, args = ("WHERE status = ?", [status]) if status else ("", [])

        def work(c):
            rows = c.execute(f"SELECT * FROM dl_history {where} ORDER BY completed_at DESC, id DESC LIMIT ? OFFSET ?", [*args, limit, offset]).fetchall()
            return rows, c.execute(f"SELECT COUNT(*) FROM dl_history {where}", args).fetchone()[0]
        return self.run(work)

    def history_get(self, download_id: str | None, number: int | None) -> sqlite3.Row | None:
        if number:
            return self.run(lambda c: c.execute("SELECT * FROM dl_history WHERE id = ?", (number,)).fetchone())
        return self.run(lambda c: c.execute("SELECT * FROM dl_history WHERE download_id = ?", (download_id,)).fetchone())

    def claim_replace(self, download_id: str) -> bool:
        """Pending -> running in one conditional update; true for the one caller that got it."""
        return self.run(lambda c: c.execute("UPDATE dl_history SET replace_status = 'running' WHERE download_id = ? AND status = 'completed' AND replace_status = 'pending'", (download_id,)).rowcount) == 1

    def update_history(self, download_id: str, **fields) -> None:
        self.run(lambda c: c.execute(f"UPDATE dl_history SET {', '.join(f'{key} = ?' for key in fields)} WHERE download_id = ?", [*fields.values(), download_id]))

    def interrupt_replaces(self) -> None:
        """A replace that was pending or running when the process stopped is never resumed."""
        def work(c):
            for row in c.execute("SELECT id, replace_targets FROM dl_history WHERE status = 'completed' AND replace_status IN ('pending', 'running')").fetchall():
                try:
                    targets = json.loads(row["replace_targets"] or "[]")
                except ValueError:
                    targets = []
                for target in targets:
                    if target.get("status") is None:
                        target["status"], target["note"] = "kept", "interrupted"
                c.execute("UPDATE dl_history SET replace_status = 'interrupted', replace_targets = ? WHERE id = ?", (json.dumps(targets), row["id"]))
        self.run(work)

    def history_ids(self, download_id: str) -> bool:
        return self.run(lambda c: c.execute("SELECT 1 FROM dl_history WHERE download_id = ?", (download_id,)).fetchone() is not None)

    def history_delete(self, number: int) -> None:
        self.run(lambda c: c.execute("DELETE FROM dl_history WHERE id = ?", (number,)))

    def history_clear(self, status: str | None) -> list[sqlite3.Row]:
        def work(c):
            rows = c.execute("SELECT * FROM dl_history" + (" WHERE status = ?" if status else ""), [status] if status else []).fetchall()
            c.execute("DELETE FROM dl_history" + (" WHERE status = ?" if status else ""), [status] if status else [])
            return rows
        return self.run(work)

    def retry(self, number: int, queued: dict) -> None:
        """The history row is deleted and a queue row appended in one transaction."""
        def work(c):
            c.execute("DELETE FROM dl_history WHERE id = ?", (number,))
            c.execute(f"INSERT INTO dl_queue ({','.join(queued)}) VALUES ({','.join('?' * len(queued))})", list(queued.values()))
        self.run(work)

    # ------------------------------------------------------------------ downloaded versions and flags

    def remember_version(self, model_id: int, version_id: int, stamp: float) -> None:
        self.run(lambda c: c.execute("INSERT INTO dl_versions (model_id, version_id, first_at, last_at) VALUES (?, ?, ?, ?) ON CONFLICT(model_id, version_id) DO UPDATE SET last_at = excluded.last_at",
                                     (model_id, version_id, stamp, stamp)))

    def downloaded_versions(self, model_ids: list[int]) -> dict[int, list[int]]:
        def work(c):
            found: dict[int, list[int]] = {model_id: [] for model_id in model_ids}
            for model_id, version_id in c.execute(f"SELECT model_id, version_id FROM dl_versions WHERE model_id IN ({','.join('?' * len(model_ids))}) ORDER BY version_id", model_ids):
                found[model_id].append(version_id)
            return found
        return self.run(work) if model_ids else {}

    def version_downloaded(self, version_id: int) -> bool:
        return self.run(lambda c: c.execute("SELECT 1 FROM dl_versions WHERE version_id = ?", (version_id,)).fetchone() is not None)

    def flag(self, name: str) -> bool:
        return self.run(lambda c: (c.execute("SELECT value FROM kv WHERE key = ?", (name,)).fetchone() or ("0",))[0] == "1")

    def set_flag(self, name: str, value: bool) -> None:
        self.run(lambda c: c.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (name, "1" if value else "0")))
