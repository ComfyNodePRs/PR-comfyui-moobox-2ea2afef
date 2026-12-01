"""Model updates: the update store, the check (U4), the snapshot of lines and candidates, and the answers U1 to U3, U5, U6. No aiohttp or ComfyUI imports."""
from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
import time
from datetime import datetime, timezone

from .library import enabled_libraries, path_key
from .listing import ParamError, valid_folder
from .natural import natural_key
from .provider import BULK, CONTROL, Cancelled, Control, ProviderError
from .recipes import preview_link
from .sidecar import DetailError
from .update_logic import DAY, description_text, newer, newest, signature, classify

LIBRARIES = {"loras": "lora", "checkpoints": "checkpoint", "embeddings": "embedding"}
FRESH_OK, FRESH_MISSING, PRUNE = DAY, 30 * DAY, 30 * DAY
WEIGHT_TYPES = ("Model", "Pruned Model", "Diffusion Model", "Negative")
TIERS = ("likely", "possible", "hidden")
RANK = {"likely": 0, "possible": 1, "variant": 2}
GATES = ("ignored", "other_base", "not_downloadable", "no_files", "early_access", "paid", "already_downloaded")


def iso(value) -> str | None:
    return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if value is not None else None


def parse_time(value) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def positive(value, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise DetailError("invalid_parameter", f"{name} must be a positive whole number.", 400)
    return value


def store_model(connection: sqlite3.Connection, body: dict, now: float) -> bool:
    """One transaction: the model and its version list, replaced. False when the record is unusable."""
    model_id = body.get("id")
    versions = body.get("modelVersions")
    if isinstance(model_id, bool) or not isinstance(model_id, int) or model_id <= 0 or not isinstance(versions, list):
        return False
    with connection:
        old = {row["version_id"]: row for row in connection.execute("SELECT version_id, description, files FROM remote_versions WHERE model_id = ?", (model_id,))}
        connection.execute("INSERT INTO remote_models (model_id, name, type, status, checked_at) VALUES (?, ?, ?, 'ok', ?) ON CONFLICT(model_id) DO UPDATE SET name = excluded.name, type = excluded.type, status = 'ok', checked_at = excluded.checked_at",
                           (model_id, body.get("name") if isinstance(body.get("name"), str) else None, body.get("type") if isinstance(body.get("type"), str) else None, now))
        connection.execute("DELETE FROM remote_versions WHERE model_id = ?", (model_id,))
        for position, entry in enumerate(versions):
            version_id = entry.get("id") if isinstance(entry, dict) else None
            if isinstance(version_id, bool) or not isinstance(version_id, int) or version_id <= 0:
                continue
            files = entry.get("files") if isinstance(entry.get("files"), list) else None
            weights = [file for file in files if isinstance(file, dict) and file.get("type") in WEIGHT_TYPES] if files is not None else []
            primary = next((file for file in weights if file.get("primary")), weights[0] if weights else None)
            images = [image for image in entry.get("images") or [] if isinstance(image, dict) and isinstance(image.get("url"), str)]
            preview = next((image["url"] for image in images if image.get("type") == "image" and image["url"].startswith("https://")), None)
            description = entry["description"][:20000] if isinstance(entry.get("description"), str) else (old[version_id]["description"] if version_id in old else None)
            if files is not None:
                kept = ([primary] if primary else []) + [file for file in weights if file is not primary]
                stored_files = json.dumps([{"type": file.get("type"), "format": (file.get("metadata") or {}).get("format") if isinstance(file.get("metadata"), dict) else None,
                                            "precision": (file.get("metadata") or {}).get("fp") if isinstance(file.get("metadata"), dict) else None,
                                            "size": (file.get("metadata") or {}).get("size") if isinstance(file.get("metadata"), dict) else None,
                                            "sizeBytes": round(file["sizeKB"] * 1024) if isinstance(file.get("sizeKB"), (int, float)) else None, "primary": file is primary} for file in kept[:12]])
            else:
                stored_files = old[version_id]["files"] if version_id in old else None
            base = entry.get("baseModel").strip() if isinstance(entry.get("baseModel"), str) and entry["baseModel"].strip() else None
            connection.execute("INSERT INTO remote_versions (model_id, version_id, position, name, base_model, released_at, file_count, size_bytes, usage_control, availability, early_access_ends_at, paid_access, "
                               "preview_url, thumbnail_url, description, files) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                               (model_id, version_id, position, entry.get("name") if isinstance(entry.get("name"), str) else None, base, parse_time(entry.get("publishedAt")) or parse_time(entry.get("createdAt")),
                                len(weights) if files is not None else None, round(primary["sizeKB"] * 1024) if primary and isinstance(primary.get("sizeKB"), (int, float)) else None,
                                entry.get("usageControl") if isinstance(entry.get("usageControl"), str) else None, entry.get("availability") if isinstance(entry.get("availability"), str) else None,
                                parse_time(entry.get("earlyAccessEndsAt")), json.dumps(entry["paidAccess"]) if isinstance(entry.get("paidAccess"), dict) else None, preview, images[0]["url"] if images else None,
                                description, stored_files))
    return True


class UpdateService:
    def __init__(self, library, downloads_store=None, clock=time.time):
        self.library = library
        self.dl_store = downloads_store
        self.now = clock
        self.generation = 0
        self.cache: dict[str, tuple] = {}
        self.locks: dict[str, asyncio.Lock] = {}
        self.runs: dict[str, Control] = {}
        self.tasks: set[asyncio.Task] = set()
        self.build_lock = threading.Lock()
        library.updates = self

    # ------------------------------------------------------------------ helpers

    def check(self, prefix: str) -> str:
        if prefix not in LIBRARIES:
            raise DetailError("not_found", "Updates are not tracked for this library.", 404)
        return prefix

    def sync_read(self, work):
        connection = self.library.database.connect()
        try:
            return work(connection)
        finally:
            connection.close()

    async def run_db(self, work):
        await self.library.ensure()
        try:
            return await asyncio.to_thread(self.sync_read, work)
        except sqlite3.Error as error:
            raise DetailError("storage_error", f"The update store failed: {error}", 500) from None

    def input_key(self, connection, library: str, settings: dict) -> tuple:
        aggregate = connection.execute("SELECT COUNT(*), TOTAL(sc_mtime_ns), TOTAL(sc_size), TOTAL(mtime_ns), TOTAL(exclude), TOTAL(civ_id), TOTAL(nsfw) FROM models WHERE library = ?", (library,)).fetchone()
        stores = [connection.execute(f"SELECT COUNT(*), COALESCE(SUM(checked_at), 0) FROM {table}").fetchone() for table in ("remote_models", "ignored_models", "ignored_versions")]
        versions = connection.execute("SELECT COUNT(*) FROM remote_versions").fetchone()[0]
        downloaded = connection.execute("SELECT COUNT(*) FROM dl_versions").fetchone()[0]
        return (tuple(aggregate), tuple(tuple(row) for row in stores), versions, downloaded, self.generation, settings.get("version_grouping"), bool(settings.get("hide_early_access_updates")), bool(settings.get("hide_paid_updates")))

    # ------------------------------------------------------------------ snapshot

    def snapshot_sync(self, connection, library: str, settings: dict, now: float) -> dict:
        rows = connection.execute("SELECT file_path, folder, size, mtime_ns, exclude, civ_model_id, civ_id, base_model, model_name, preview_path, preview_mtime_ns, nsfw, published, path_lower, "
                                  "json_extract(item, '$.civitai.name') AS version_name, json_extract(item, '$.civitai.model.name') AS civ_model_name, stem "
                                  "FROM models WHERE library = ? AND civ_model_id IS NOT NULL AND civ_id IS NOT NULL ORDER BY path_lower", (library,)).fetchall()
        remote_models = {row["model_id"]: row for row in connection.execute("SELECT * FROM remote_models")}
        remote: dict[int, list] = {}
        for row in connection.execute("SELECT * FROM remote_versions ORDER BY model_id, position"):
            remote.setdefault(row["model_id"], []).append(row)
        ignored_models = {row[0] for row in connection.execute("SELECT model_id FROM ignored_models")}
        ignored_versions = {(row[0], row[1]) for row in connection.execute("SELECT model_id, version_id FROM ignored_versions")}
        downloaded = {(row[0], row[1]) for row in connection.execute("SELECT model_id, version_id FROM dl_versions")}
        by_model: dict[int, list] = {}
        for row in rows:
            by_model.setdefault(row["civ_model_id"], []).append(row)
        lines, flagged, upto, expiries = [], set(), 0, []
        group_any = settings.get("version_grouping") == "any"
        for model_id, files in by_model.items():
            record = remote_models.get(model_id)
            versions = {row["version_id"]: row for row in remote.get(model_id, [])}
            stored_bases = [row["base_model"] for row in versions.values() if row["base_model"]]

            def base_of(row) -> str:
                value = (row["base_model"] or "").strip()
                return value or ((versions[row["civ_id"]]["base_model"] or "") if row["civ_id"] in versions else "")

            def released_of(row):
                stored = versions.get(row["civ_id"])
                return stored["released_at"] if stored is not None and stored["released_at"] is not None else parse_time(row["published"]) if isinstance(row["published"], str) else None
            listed = [row for row in files if not row["exclude"]]
            keys: dict[str, list] = {}
            for row in listed:
                keys.setdefault(base_of(row).casefold(), []).append(row)
            owned_all = {row["civ_id"] for row in files}
            line_data = {}
            for base_key, group in keys.items():
                owned_rows = [row for row in files if base_of(row).casefold() == base_key]
                owned = {}
                for row in owned_rows:
                    owned.setdefault(row["civ_id"], {"id": row["civ_id"], "name": (versions[row["civ_id"]]["name"] if row["civ_id"] in versions else None) or row["version_name"] or "", "released": released_of(row), "size":
                                                     (versions[row["civ_id"]]["size_bytes"] if row["civ_id"] in versions and versions[row["civ_id"]]["size_bytes"] is not None else row["size"]), "row": row})
                line_data[base_key] = {"group": group, "owned": list(owned.values()), "base": base_of(group[0])}
            model_name = (record["name"] if record and record["name"] else None) or next((row["civ_model_name"] for row in listed if row["civ_model_name"]), None) or next((row["model_name"] for row in listed if row["model_name"]), None)
            all_owned = [item for data in line_data.values() for item in data["owned"]]
            whole_newest = newest(all_owned) if all_owned else None
            model_lines = []
            for base_key, data in line_data.items():
                candidates = []
                if record is not None and record["status"] == "ok" and data["owned"]:
                    reference = newest(data["owned"])
                    remote_items = [{"id": v["version_id"], "name": v["name"] or "", "released": v["released_at"], "size": v["size_bytes"], "base": (v["base_model"] or ""), "row": v} for v in versions.values() if v["version_id"] not in owned_all]
                    if base_key:
                        mine = [item for item in remote_items if item["base"].casefold() == base_key and newer(item, reference)]
                    else:
                        mine = [item for item in remote_items if newer(item, reference)]
                    verdicts = classify(data["base"], data["owned"], mine, stored_bases)
                    candidates = [{**item, "confidence": verdicts[item["id"]][0], "reason": verdicts[item["id"]][1]} for item in mine if item["id"] in verdicts]
                model_lines.append({"key": f"{model_id}:{base_key}", "base_key": base_key, "data": data, "candidates": candidates})
            if record is not None and record["status"] == "ok" and not any(not line["base_key"] for line in model_lines) and whole_newest is not None:
                known = {line["base_key"] for line in model_lines}
                best: dict[str, dict] = {}
                for v in versions.values():
                    base = (v["base_model"] or "").strip().casefold()
                    item = {"id": v["version_id"], "name": v["name"] or "", "released": v["released_at"], "size": v["size_bytes"], "base": v["base_model"] or "", "row": v}
                    if v["version_id"] in owned_all or base in known or not newer(item, whole_newest):
                        continue
                    if base not in best or newer(item, best[base]):
                        best[base] = item
                holder = min((line for line in model_lines if whole_newest in line["data"]["owned"]), key=lambda line: line["key"], default=model_lines[0] if model_lines else None)
                if holder:
                    holder["candidates"] += [{**item, "confidence": "possible", "reason": "other_base"} for item in best.values()]
            for line in model_lines:
                for candidate in line["candidates"]:
                    v = candidate["row"]
                    # Unverified against live Civitai: the early-access and paid fields are read from the documented names only.
                    ends = v["early_access_ends_at"]
                    early = ends > now if ends is not None else (v["availability"] or "").casefold() == "earlyaccess"
                    if ends is not None and ends > now:
                        expiries.append(ends)
                    paid = False
                    if v["paid_access"]:
                        access = json.loads(v["paid_access"])
                        until = parse_time(access.get("endsAt"))
                        paid = access.get("permanent") is True or (until is not None and until > now)
                        if until is not None and until > now:
                            expiries.append(until)
                    gates = []
                    if model_id in ignored_models or (model_id, candidate["id"]) in ignored_versions:
                        gates.append("ignored")
                    if candidate["reason"] == "other_base":
                        gates.append("other_base")
                    if v["usage_control"] and v["usage_control"].casefold() != "download":
                        gates.append("not_downloadable")
                    if v["file_count"] == 0:
                        gates.append("no_files")
                    if early and settings.get("hide_early_access_updates"):
                        gates.append("early_access")
                    if paid and settings.get("hide_paid_updates"):
                        gates.append("paid")
                    if (model_id, candidate["id"]) in downloaded:
                        gates.append("already_downloaded")
                    candidate.update(gates=gates, early=early, paid=paid, downloaded=(model_id, candidate["id"]) in downloaded)
                line["candidates"].sort(key=lambda c: (bool(c["gates"]), RANK[c["confidence"]], -(c["released"] if c["released"] is not None else float("-inf")) if c["released"] is not None else float("inf"), -c["id"]))
                visible = [c for c in line["candidates"] if not c["gates"]]
                line["tier"] = "likely" if any(c["confidence"] == "likely" for c in visible) else "possible" if any(c["confidence"] == "possible" for c in visible) else "hidden"
                line["model_id"], line["model_name"], line["record"] = model_id, model_name, record
                if record is not None and record["status"] == "ok" and not line["candidates"]:
                    upto += 1
                lines.append(line) if line["candidates"] else None
            if record is not None and record["status"] == "ok" and model_id not in ignored_models:
                grouping = False
                if group_any and whole_newest is not None:
                    for v in versions.values():
                        item = {"id": v["version_id"], "released": v["released_at"]}
                        if v["version_id"] not in owned_all and newer(item, whole_newest):
                            early = v["early_access_ends_at"] is not None and v["early_access_ends_at"] > now or (v["early_access_ends_at"] is None and (v["availability"] or "").casefold() == "earlyaccess")
                            gate = (v["usage_control"] and v["usage_control"].casefold() != "download") or v["file_count"] == 0 or (model_id, v["version_id"]) in downloaded or (model_id, v["version_id"]) in ignored_versions \
                                or (early and settings.get("hide_early_access_updates"))
                            if not gate:
                                grouping = True
                for line in model_lines:
                    if grouping or any(not c["gates"] for c in line["candidates"]):
                        flagged |= {row["file_path"] for row in line["data"]["group"]}
                        if grouping:
                            flagged |= {row["file_path"] for row in listed}
        return {"lines": lines, "flagged": flagged, "upto": upto, "by_model": by_model, "remote_models": remote_models, "remote": remote, "expiry": min(expiries) if expiries else None,
                "ignored_models": ignored_models, "ignored_versions": ignored_versions, "downloaded": downloaded}

    async def snapshot(self, library: str) -> dict:
        settings = await self.library.settings.get()

        def work(connection):
            now = self.now()
            key = self.input_key(connection, library, settings)
            cached = self.cache.get(library)
            if cached and cached[0] == key and (cached[1]["expiry"] is None or cached[1]["expiry"] > now):
                return cached[1]
            with self.build_lock:
                snap = self.snapshot_sync(connection, library, settings, now)
                self.cache[library] = (key, snap)
                with connection:
                    connection.execute("DELETE FROM update_flags WHERE library = ?", (library,))
                    connection.executemany("INSERT INTO update_flags (library, file_path) VALUES (?, ?)", [(library, path) for path in snap["flagged"]])
                return snap
        return await self.run_db(work)

    async def ensure(self, library: str) -> None:
        if library in LIBRARIES:
            await self.snapshot(library)

    # ------------------------------------------------------------------ answers

    def candidate_answer(self, line: dict, c: dict, now: float) -> dict:
        v = c["row"]
        files = json.loads(v["files"]) if v["files"] else []
        primary = next((file for file in files if file.get("primary")), None)
        return {"versionId": c["id"], "name": v["name"], "baseModel": v["base_model"], "releasedAt": iso(v["released_at"]), "sizeBytes": v["size_bytes"], "fileCount": v["file_count"], "usageControl": v["usage_control"],
                "isEarlyAccess": c["early"], "earlyAccessEndsAt": iso(v["early_access_ends_at"]), "isPaid": c["paid"], "previewUrl": v["preview_url"], "hasBeenDownloaded": c["downloaded"], "isIgnored": "ignored" in c["gates"],
                "confidence": c["confidence"], "reason": c["reason"], "hiddenBecause": [gate for gate in GATES if gate in c["gates"]], "description": description_text(v["description"]),
                "fileFormat": primary.get("format") if primary else None, "precision": primary.get("precision") if primary else None, "files": files}

    async def overview(self, prefix: str) -> dict:
        self.check(prefix)
        snap = await self.snapshot(prefix)
        settings = await self.library.settings.get()
        now = self.now()
        tiers = {name: 0 for name in TIERS}
        groups = []
        for line in sorted(snap["lines"], key=lambda l: (TIERS.index(l["tier"]), -(l["candidates"][0]["released"] or 0) if l["candidates"][0]["released"] is not None else float("inf"), natural_key((l["model_name"] or "").casefold()), l["key"])):
            tiers[line["tier"]] += 1
            data, record = line["data"], line["record"]
            owned = sorted(data["owned"], key=lambda item: (item["released"] is not None, item["released"] or 0, item["id"]), reverse=True)
            top = owned[0]
            cards = sorted(data["group"], key=lambda row: ([item["id"] for item in owned].index(row["civ_id"]), row["file_path"]))
            current = next((row for row in cards if row["civ_id"] == top["id"]), cards[0])
            released = {item["id"]: item["released"] for item in owned}
            groups.append({"key": line["key"], "modelId": line["model_id"], "modelName": line["model_name"], "baseModel": (cards[0]["base_model"] or None) if line["base_key"] else None, "tier": line["tier"],
                           "candidates": [self.candidate_answer(line, c, now) for c in line["candidates"]], "isIgnored": line["model_id"] in snap["ignored_models"], "lastCheckedAt": iso(record["checked_at"]) if record else None,
                           "ownedVersionIds": [item["id"] for item in owned], "newestOwned": {"versionId": top["id"], "name": top["name"] or None, "releasedAt": iso(top["released"]), "sizeBytes": top["size"]},
                           "localCards": [{"filePath": row["file_path"], "fileName": row["stem"], "folder": row["folder"], "baseModel": row["base_model"] or None, "versionId": row["civ_id"], "versionName": row["version_name"],
                                           "releasedAt": iso(released.get(row["civ_id"])), "sizeBytes": row["size"], "previewUrl": preview_link(row["preview_path"], row["preview_mtime_ns"]) or None, "previewNsfwLevel": row["nsfw"]} for row in cards],
                           "previewNsfwLevel": current["nsfw"]})
        listed_ids = [model_id for model_id, rows in snap["by_model"].items() if any(not row["exclude"] for row in rows)]
        records = [snap["remote_models"][model_id] for model_id in listed_ids if model_id in snap["remote_models"]]
        tracked = len(listed_ids)
        checked = sum(1 for record in records if record["checked_at"] is not None)
        times = [record["checked_at"] for record in records if record["checked_at"] is not None]
        return {"modelType": LIBRARIES[prefix], "settings": {"hideEarlyAccessUpdates": bool(settings.get("hide_early_access_updates")), "hidePaidUpdates": bool(settings.get("hide_paid_updates"))},
                "totals": {**tiers, "groups": len(groups), "upToDate": snap["upto"]}, "models": {"local": tracked, "tracked": len(records), "checked": checked, "untracked": tracked - len(records), "neverChecked": len(records) - checked},
                "unchecked": tracked - len(records) + len(records) - checked, "oldestCheckedAt": iso(min(times)) if times else None, "newestCheckedAt": iso(max(times)) if times else None, "groups": groups}

    async def set_ignore(self, prefix: str, table: str, keys: tuple, ignore: bool) -> dict:
        self.check(prefix)

        def work(connection):
            with connection:
                if ignore:
                    connection.execute(f"INSERT OR IGNORE INTO {table} VALUES ({','.join('?' * len(keys))}, ?)", (*keys, self.now()))
                else:
                    connection.execute(f"DELETE FROM {table} WHERE " + " AND ".join(f"{name} = ?" for name in ("model_id", "version_id")[:len(keys)]), keys)
        await self.run_db(work)
        self.generation += 1
        return {"record": await self.record(prefix, keys[0])}

    async def ignore_model(self, prefix: str, body) -> dict:
        body = body if isinstance(body, dict) else {}
        model_id, flag = positive(body.get("modelId"), "modelId"), body.get("shouldIgnore")
        if not isinstance(flag, bool):
            raise DetailError("invalid_parameter", "shouldIgnore must be true or false.", 400)
        return await self.set_ignore(prefix, "ignored_models", (model_id,), flag)

    async def ignore_version(self, prefix: str, body) -> dict:
        body = body if isinstance(body, dict) else {}
        model_id, version_id, flag = positive(body.get("modelId"), "modelId"), positive(body.get("versionId"), "versionId"), body.get("shouldIgnore")
        if not isinstance(flag, bool):
            raise DetailError("invalid_parameter", "shouldIgnore must be true or false.", 400)
        return await self.set_ignore(prefix, "ignored_versions", (model_id, version_id), flag)

    async def record(self, prefix: str, model_id: int) -> dict | None:
        self.check(prefix)
        snap = await self.snapshot(prefix)
        now = self.now()
        rows = snap["by_model"].get(model_id, [])
        record = snap["remote_models"].get(model_id)
        if not rows and record is None:
            return None
        remote = {row["version_id"]: row for row in snap["remote"].get(model_id, [])}
        downloaded = snap["downloaded"]
        entries = {}
        for version_id, v in remote.items():
            entries[version_id] = {"versionId": version_id, "name": v["name"], "baseModel": v["base_model"], "releasedAt": v["released_at"], "sizeBytes": v["size_bytes"], "previewUrl": v["preview_url"], "usageControl": v["usage_control"],
                                   "fileCount": v["file_count"], "early": v["early_access_ends_at"], "availability": v["availability"], "paid": json.loads(v["paid_access"]) if v["paid_access"] else None}
        for row in rows:
            entries.setdefault(row["civ_id"], {"versionId": row["civ_id"], "name": row["version_name"], "baseModel": row["base_model"] or None, "releasedAt": parse_time(row["published"]) if isinstance(row["published"], str) else None,
                                               "sizeBytes": row["size"], "previewUrl": None, "usageControl": None, "fileCount": None, "early": None, "availability": None, "paid": None})
        versions = []
        for version_id, e in sorted(entries.items(), key=lambda item: (item[1]["releasedAt"] is not None, item[1]["releasedAt"] or 0, item[0]), reverse=True):
            local = sorted((row for row in rows if row["civ_id"] == version_id), key=lambda row: row["path_lower"])
            ends = e["early"]
            early = ends > now if ends is not None else (e["availability"] or "").casefold() == "earlyaccess"
            access = e["paid"]
            until = parse_time(access.get("endsAt")) if access else None
            versions.append({"versionId": version_id, "name": e["name"], "baseModel": e["baseModel"], "releasedAt": iso(e["releasedAt"]), "sizeBytes": e["sizeBytes"], "previewUrl": e["previewUrl"], "isInLibrary": bool(local),
                             "hasBeenDownloaded": (model_id, version_id) in downloaded, "shouldIgnore": (model_id, version_id) in snap["ignored_versions"], "isEarlyAccess": early, "earlyAccessEndsAt": iso(ends), "isPaid": bool(access and (access.get("permanent") is True or (until is not None and until > now))),
                             "paidAccess": access, "usageControl": e["usageControl"], "fileCount": e["fileCount"], "filePath": local[0]["file_path"] if local else None, "fileName": local[0]["file_path"].rsplit("/", 1)[-1] if local else None,
                             "localFiles": [{"filePath": row["file_path"], "fileName": row["stem"], "folder": row["folder"], "baseModel": row["base_model"] or None, "sizeBytes": row["size"], "modified": row["mtime_ns"] / 1e9} for row in local]})
        flagged = any(row["file_path"] in snap["flagged"] and not row["exclude"] for row in rows)
        return {"modelId": model_id, "hasUpdate": flagged, "shouldIgnore": model_id in snap["ignored_models"], "lastCheckedAt": record["checked_at"] if record else None, "versions": versions}

    async def versions(self, prefix: str, model_id_text: str) -> dict:
        self.check(prefix)
        if not model_id_text.isascii() or not model_id_text.isdecimal() or int(model_id_text) <= 0:
            raise DetailError("invalid_parameter", "model_id must be a positive whole number.", 400)
        return {"record": await self.record(prefix, int(model_id_text))}

    async def old_versions(self, prefix: str) -> dict:
        self.check(prefix)
        snap = await self.snapshot(prefix)
        groups = []
        for model_id, rows in snap["by_model"].items():
            versions = {row["version_id"]: row for row in snap["remote"].get(model_id, [])}
            listed = [row for row in rows if not row["exclude"]]
            keys: dict[str, list] = {}
            for row in listed:
                base = (row["base_model"] or "").strip() or ((versions[row["civ_id"]]["base_model"] or "") if row["civ_id"] in versions else "")
                keys.setdefault(base.casefold(), []).append(row)
            for base_key, group in keys.items():
                by_version: dict[int, list] = {}
                for row in group:
                    by_version.setdefault(row["civ_id"], []).append(row)
                if len(by_version) < 2:
                    continue

                def released(version_id):
                    stored = versions.get(version_id)
                    return stored["released_at"] if stored is not None and stored["released_at"] is not None else parse_time(by_version[version_id][0]["published"]) if isinstance(by_version[version_id][0]["published"], str) else None

                def entry(version_id):
                    files = sorted(by_version[version_id], key=lambda row: row["path_lower"])
                    return {"versionId": version_id, "name": (versions[version_id]["name"] if version_id in versions else None) or files[0]["version_name"], "releasedAt": iso(released(version_id)), "sizeBytes": sum(row["size"] for row in files),
                            "files": [{"filePath": row["file_path"], "fileName": row["file_path"].rsplit("/", 1)[-1], "folder": row["folder"], "sizeBytes": row["size"], "modified": row["mtime_ns"] / 1e9,
                                       "previewUrl": preview_link(row["preview_path"], row["preview_mtime_ns"]) or None, "previewNsfwLevel": row["nsfw"]} for row in files]}
                order = sorted(by_version, key=lambda version_id: (released(version_id) is not None, released(version_id) or 0, version_id), reverse=True)
                record = snap["remote_models"].get(model_id)
                name = (record["name"] if record and record["name"] else None) or next((row["civ_model_name"] for row in group if row["civ_model_name"]), None) or next((row["model_name"] for row in group if row["model_name"]), None)
                groups.append({"key": f"{model_id}:{base_key}", "modelId": model_id, "modelName": name, "baseModel": (group[0]["base_model"] or None) if base_key else None, "newest": entry(order[0]), "older": [entry(item) for item in order[1:]]})
        groups.sort(key=lambda group: (natural_key((group["modelName"] or "").casefold()), group["key"]))
        older = [version for group in groups for version in group["older"]]
        return {"modelType": LIBRARIES[prefix], "totals": {"groups": len(groups), "olderVersions": len(older), "olderFiles": sum(len(v["files"]) for v in older), "olderBytes": sum(v["sizeBytes"] for v in older)}, "groups": groups}

    # ------------------------------------------------------------------ the check (U4)

    def cancel(self, library: str) -> None:
        control = self.runs.get(library)
        if control:
            control.event.set()

    async def close(self) -> None:
        for control in self.runs.values():
            control.event.set()
        for task in list(self.tasks):
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    def scope_of(self, body) -> tuple[bool, list[int] | None, str | None]:
        if not isinstance(body, dict):
            raise DetailError("invalid_parameter", "The request body is not valid JSON.", 400)
        force = body.get("force", False)
        if not isinstance(force, bool):
            raise DetailError("invalid_parameter", "force must be true or false.", 400)
        ids = body.get("modelIds")
        if ids is not None and (not isinstance(ids, list) or not all(isinstance(item, int) and not isinstance(item, bool) and item > 0 for item in ids)):
            raise DetailError("invalid_parameter", "modelIds must be a list of positive whole numbers.", 400)
        folder = body.get("folder_path")
        if folder is not None:
            if not isinstance(folder, str):
                raise DetailError("invalid_parameter", "folder_path must be text.", 400)
            folder = folder.replace("\\", "/").strip().rstrip("/")
            try:
                folder = valid_folder(folder) if folder else None
            except ParamError as error:
                raise DetailError("invalid_folder", str(error), 400) from None
        return force, (ids or None), folder

    async def refresh(self, prefix: str, body, requester, civitai, convert) -> dict:
        """U4. `requester` sends the requests, `civitai` names the base URL, `convert` maps a ProviderError to the error answer."""
        self.check(prefix)
        force, wanted, folder = self.scope_of(body)
        lock = self.locks.setdefault(prefix, asyncio.Lock())
        async with lock:
            control = self.runs[prefix] = Control(asyncio.Event(), lambda seconds: None)
            task = asyncio.create_task(self.run_check(prefix, force, wanted, folder, requester, civitai, control))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)
            try:
                result = await asyncio.shield(task)
            finally:
                self.runs.pop(prefix, None)
        if isinstance(result, CheckStopped):
            problem = await convert(result.error)
            if problem.code == "rate_limited":
                problem = type(problem)("rate_limited", "Civitai is limiting requests; the check stopped. Models checked so far keep their results.", 429, result.error.retry_after)
            extra = dict(problem.extra or {})
            problem.extra = {**extra, "checked": result.checked}
            raise problem
        return result

    async def run_check(self, prefix, force, wanted, folder, requester, civitai, control):
        CONTROL.set(control)
        now = self.now()
        settings = await self.library.settings.get()
        key = settings.get("civitai_api_key") or ""
        checked = 0

        def prepare(connection):
            with connection:
                connection.execute("DELETE FROM remote_models WHERE checked_at < ? AND model_id NOT IN (SELECT civ_model_id FROM models WHERE civ_model_id IS NOT NULL)", (now - PRUNE,))
            rows = connection.execute("SELECT civ_model_id, folder FROM models WHERE library = ? AND civ_model_id IS NOT NULL AND civ_id IS NOT NULL AND exclude = 0", (prefix,)).fetchall()
            tracked: dict[int, list[str]] = {}
            for row in rows:
                tracked.setdefault(row[0], []).append(row[1])
            records = {row["model_id"]: row for row in connection.execute("SELECT * FROM remote_models")}
            ignored = {row[0] for row in connection.execute("SELECT model_id FROM ignored_models")}
            return tracked, records, ignored
        tracked, records, ignored = await self.run_db(prepare)
        scope = sorted(model_id for model_id in tracked if (not wanted or model_id in wanted) and (folder is None or any(self.inside(path, folder) for path in tracked[model_id])))
        skipped, todo = 0, []
        for model_id in scope:
            record = records.get(model_id)
            if model_id in ignored:
                skipped += 1
            elif not force and record is not None and ((record["status"] == "ok" and now - record["checked_at"] < FRESH_OK) or (record["status"] == "missing" and now - record["checked_at"] < FRESH_MISSING)):
                skipped += 1
            else:
                todo.append(model_id)
        failed, missing = 0, []
        try:
            for start in range(0, len(todo), 100):
                batch = todo[start:start + 100]
                url = f"{civitai.base}/models?ids={','.join(map(str, batch))}&limit=100&nsfw=true"
                status, answer = await requester.send("civitai.com", "GET", url, key=key, priority=BULK)
                items = answer.get("items") if isinstance(answer, dict) else None
                if not isinstance(items, list):
                    raise ProviderError("bad_answer", "The model source did not answer the expected JSON.")
                found = {item["id"]: item for item in items if isinstance(item, dict) and item.get("id") in batch}
                stored = await self.run_db(lambda c: [store_model(c, item, now) for item in found.values()])
                checked += sum(1 for ok in stored if ok)
                failed += sum(1 for ok in stored if not ok)
                for model_id in batch:
                    if model_id in found:
                        continue
                    status, single = await requester.send("civitai.com", "GET", f"{civitai.base}/models/{model_id}", key=key, priority=BULK)
                    if status == 404:
                        def mark(connection, model_id=model_id):
                            with connection:
                                connection.execute("INSERT INTO remote_models (model_id, name, type, status, checked_at) VALUES (?, NULL, NULL, 'missing', ?) ON CONFLICT(model_id) DO UPDATE SET status = 'missing', checked_at = excluded.checked_at", (model_id, now))
                        await self.run_db(mark)
                        checked += 1
                        missing.append(model_id)
                    elif not isinstance(single, dict):
                        raise ProviderError("bad_answer", "The model source did not answer the expected JSON.")
                    else:
                        ok = await self.run_db(lambda c: store_model(c, single, now))
                        checked += 1 if ok else 0
                        failed += 0 if ok else 1
        except Cancelled:
            self.generation += 1
            return {"success": False, "status": "cancelled", "message": "Update check stopped. Models checked so far keep their results.", "checked": checked}
        except ProviderError as error:
            self.generation += 1
            return CheckStopped(error, checked)
        self.generation += 1
        snap = await self.snapshot(prefix)
        flagged_models = sorted({row["civ_model_id"] for line in snap["lines"] for row in line["data"]["group"] if row["file_path"] in snap["flagged"]})
        records = [{"modelId": model_id, "modelName": next((line["model_name"] for line in snap["lines"] if line["model_id"] == model_id), None), "hasUpdate": True, "shouldIgnore": False,
                    "lastCheckedAt": (snap["remote_models"].get(model_id) or {"checked_at": None})["checked_at"]} for model_id in flagged_models if model_id in scope and model_id not in snap["ignored_models"]]
        return {"success": True, "status": "completed", "checked": checked, "skipped": skipped, "failed": failed, "missing": sorted(missing), "records": records}

    @staticmethod
    def inside(path: str, folder: str) -> bool:
        a, b = path_key(path), path_key(folder)
        return a == b or a.startswith(b + "/")

    async def store_record(self, body: dict) -> None:
        """5.5: a model record another endpoint obtained is stored without a request."""
        try:
            await self.run_db(lambda c: store_model(c, body, self.now()))
            self.generation += 1
        except DetailError:
            return


class CheckStopped:
    def __init__(self, error: ProviderError, checked: int):
        self.error, self.checked = error, checked


async def stored_model(service: UpdateService, model_id: int):
    """(status, checked_at, record shaped like a Civitai model answer) of the update store, or None."""
    def work(connection):
        record = connection.execute("SELECT * FROM remote_models WHERE model_id = ?", (model_id,)).fetchone()
        if record is None:
            return None
        versions = connection.execute("SELECT version_id, name, thumbnail_url FROM remote_versions WHERE model_id = ? ORDER BY position", (model_id,)).fetchall()
        return record["status"], record["checked_at"], {"id": model_id, "name": record["name"] or "", "type": record["type"] or "",
                                                         "modelVersions": [{"id": row["version_id"], "name": row["name"] or "", "images": [{"url": row["thumbnail_url"]}] if row["thumbnail_url"] else []} for row in versions]}
    return await service.run_db(work)


async def mark_missing(service: UpdateService, model_id: int) -> None:
    def work(connection):
        with connection:
            connection.execute("UPDATE remote_models SET status = 'missing', checked_at = ? WHERE model_id = ?", (service.now(), model_id))
    await service.run_db(work)
    service.generation += 1
