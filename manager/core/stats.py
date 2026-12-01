"""The seven statistics answers, computed in SQL from the cache and the usage tables. Read only. No aiohttp or ComfyUI imports."""
from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import quote

from .filters import _listed
from .natural import natural_key
from .sidecar import DetailError
from .usage import counter

LIBRARIES = ("loras", "checkpoints", "embeddings")
TYPES = {"lora": "loras", "checkpoint": "checkpoints", "embedding": "embeddings"}
TIMELINE_DAYS = 30
TOP = 10
LARGEST = 20
TAGS = 50
DEFAULT_LIMIT, MAX_LIMIT = 50, 1000
LARGE_COLLECTION = 50 * 1024 ** 3
JOIN = "FROM models m LEFT JOIN usage u ON u.library = m.library AND u.sha256 = m.sha256 AND m.sha256 != ''"


def name_columns(settings: dict) -> tuple[str, str]:
    """(display name, its natural key)."""
    return ("m.stem", "m.key_file") if settings.get("model_name_display") == "file_name" else ("m.model_name", "m.key_model")


def item_of(row: sqlite3.Row) -> dict:
    preview = row["preview_path"]
    return {"name": row["name"], "usage_count": row["uses"], "base_model": row["base_model"] or "Unknown",
            "preview_url": f"/api/lm/previews?path={quote(preview, safe='')}&v={row['preview_mtime_ns'] // 1_000_000_000}" if preview else "",
            "folder": row["folder"], "file_path": row["file_path"]}


def models(connection: sqlite3.Connection, library: str, settings: dict, order: str, limit: int | None = None, offset: int = 0, where: str = "") -> list[sqlite3.Row]:
    listed, args = _listed(settings)
    name, key = name_columns(settings)
    query = (f"SELECT {name} AS name, COALESCE(u.count, 0) AS uses, m.base_model, m.preview_path, m.preview_mtime_ns, m.folder, m.file_path, m.size AS size {JOIN} "
             f"WHERE {listed}{where} ORDER BY {order.format(key=key)}")
    if limit is not None:
        query += f" LIMIT {int(limit)} OFFSET {int(offset)}"
    return connection.execute(query, [library, *args]).fetchall()


def overview(connection: sqlite3.Connection, settings: dict) -> dict:
    data = {"total_models": 0, "lora_count": 0, "checkpoint_count": 0, "embedding_count": 0, "total_size": 0, "lora_size": 0, "checkpoint_size": 0, "embedding_size": 0,
            "total_generations": counter(connection), "unused_loras": 0, "unused_checkpoints": 0, "unused_embeddings": 0, "model_types_distribution": {}}
    listed, args = _listed(settings)
    types: Counter = Counter()
    for word, library in TYPES.items():
        count, size, unused = connection.execute(f"SELECT COUNT(*), COALESCE(SUM(m.size), 0), COALESCE(SUM(COALESCE(u.count, 0) = 0), 0) {JOIN} WHERE {listed}", [library, *args]).fetchone()
        data[f"{word}_count"], data[f"{word}_size"], data[f"unused_{library}"] = count, size, unused
        data["total_models"] += count
        data["total_size"] += size
        for sub_type, number in connection.execute(f"SELECT m.sub_type, COUNT(*) FROM models m WHERE {listed} GROUP BY m.sub_type", [library, *args]):
            types[sub_type] += number
    data["model_types_distribution"] = dict(types)
    return data


def timeline(connection: sqlite3.Connection, today: str) -> list[dict]:
    last = datetime.strptime(today, "%Y-%m-%d")
    days = [(last - timedelta(days=offset)).strftime("%Y-%m-%d") for offset in range(TIMELINE_DAYS - 1, -1, -1)]
    sums: dict[str, dict[str, int]] = defaultdict(dict)
    for day, library, total in connection.execute("SELECT day, library, SUM(count) FROM usage_days WHERE day >= ? AND day <= ? GROUP BY day, library", (days[0], days[-1])):
        sums[day][library] = total
    result = []
    for day in days:
        lora, checkpoint, embedding = (sums[day].get(library, 0) for library in LIBRARIES)
        result.append({"date": day, "lora_usage": lora, "checkpoint_usage": checkpoint, "embedding_usage": embedding, "total_usage": lora + checkpoint + embedding})
    return result


def usage_analytics(connection: sqlite3.Connection, settings: dict, today: str) -> dict:
    top = {f"top_{library}": [item_of(row) for row in models(connection, library, settings, "uses DESC, {key} ASC, m.path_lower ASC", TOP, 0, " AND COALESCE(u.count, 0) > 0")] for library in LIBRARIES}
    return {**top, "usage_timeline": timeline(connection, today)}


def model_usage_list(connection: sqlite3.Connection, settings: dict, query) -> dict:
    kind = query.get("type")
    if kind not in TYPES:
        raise DetailError("invalid_parameter", "type must be lora, checkpoint or embedding.", 400)
    sort = query.get("sort", "desc")
    if sort not in ("asc", "desc"):
        raise DetailError("invalid_parameter", "sort must be asc or desc.", 400)
    limit, offset = DEFAULT_LIMIT, 0
    try:
        if "limit" in query:
            limit = min(max(int(query["limit"]), 1), MAX_LIMIT)
        if "offset" in query:
            offset = int(query["offset"])
    except ValueError:
        raise DetailError("invalid_parameter", "limit and offset must be integers.", 400) from None
    if offset < 0:
        raise DetailError("invalid_parameter", "offset must not be negative.", 400)
    library = TYPES[kind]
    listed, args = _listed(settings)
    total = connection.execute(f"SELECT COUNT(*) FROM models m WHERE {listed}", [library, *args]).fetchone()[0]
    rows = models(connection, library, settings, f"uses {sort.upper()}, {{key}} ASC, m.path_lower ASC", limit, offset)
    return {"items": [item_of(row) for row in rows], "total": total}


def base_model_distribution(connection: sqlite3.Connection, settings: dict) -> dict:
    listed, args = _listed(settings)
    answer = {}
    for library in LIBRARIES:
        groups: dict[str, Counter] = defaultdict(Counter)
        unknown = 0
        for row in connection.execute(f"SELECT m.base_lower AS key, TRIM(m.base_model) AS name, COUNT(*) AS n FROM models m WHERE {listed} GROUP BY m.base_lower, TRIM(m.base_model)", [library, *args]):
            if row["key"]:
                groups[row["key"]][row["name"]] += row["n"]
            else:
                unknown += row["n"]
        answer[library] = {min(counter_, key=lambda spelling: (-counter_[spelling], spelling)): sum(counter_.values()) for counter_ in groups.values()}
        if unknown:
            answer[library]["Unknown"] = unknown
    return answer


def tag_analytics(connection: sqlite3.Connection, settings: dict) -> dict:
    listed, args = _listed(settings)
    counts: list[tuple[str, int]] = []
    for library in LIBRARIES:
        counts.extend(connection.execute(f"SELECT t.tag, COUNT(DISTINCT m.id) FROM tags t JOIN models m ON m.id = t.model_id WHERE {listed} GROUP BY t.tag", [library, *args]).fetchall())
    merged: Counter = Counter()
    for tag, number in counts:
        merged[tag] += number
    ordered = sorted(merged.items(), key=lambda entry: (-entry[1], entry[0]))
    return {"top_tags": [{"tag": tag, "count": number} for tag, number in ordered[:TAGS]], "total_unique_tags": len(merged)}


def storage_analytics(connection: sqlite3.Connection, settings: dict) -> dict:
    answer = {}
    for library in LIBRARIES:
        answer[library] = [{"name": row["name"], "size": row["size"], "usage_count": row["uses"], "folder": row["folder"], "base_model": row["base_model"] or "Unknown", "file_path": row["file_path"]}
                           for row in models(connection, library, settings, "m.size DESC, {key} ASC, m.path_lower ASC", LARGEST)]
    return answer


def size_text(size: int) -> str:
    value, units = float(size), ("B", "KB", "MB", "GB", "TB")
    index = 0
    while value >= 1024 and index < len(units) - 1:
        value /= 1024
        index += 1
    return f"{value:.1f} {units[index]}"


def percent(count: int, total: int) -> str:
    return str((Decimal(count * 100) / Decimal(total)).quantize(Decimal("0.1"), ROUND_HALF_UP))


def insights(data: dict) -> list[dict]:
    """The rules as a function of the overview numbers (keys not given are 0)."""
    get = lambda key: data.get(key, 0)
    found = []
    runs = get("total_generations") > 0
    for key, library, kind, numerator, denominator in (("insights.unusedLoras.high", "loras", "warning", 1, 2), ("insights.unusedCheckpoints.detected", "checkpoints", "warning", 3, 10), ("insights.unusedEmbeddings.high", "embeddings", "info", 1, 2)):
        word = library[:-1]
        total, unused = get(f"{word}_count"), get(f"unused_{library}")
        if runs and total and unused * denominator > total * numerator:
            found.append({"type": kind, "key": key, "params": {"percent": percent(unused, total), "count": unused, "total": total}})
    if get("total_size") > LARGE_COLLECTION:
        found.append({"type": "info", "key": "insights.collection.large", "params": {"size": size_text(get("total_size"))}})
    if get("total_generations") > 100:
        found.append({"type": "success", "key": "insights.activity.active", "params": {"count": get("total_generations")}})
    return found
