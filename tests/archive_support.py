"""Helpers tests: small metadata archive files built from archive_rows.json, and scripted download answers. No test opens a socket."""
import sqlite3
import sys
from pathlib import Path

from library_support import fixture

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from manager.core.provider import ConnectionFailure, Stream  # noqa: E402

ROWS = fixture("archive_rows.json", "archive")
SCHEMA = fixture("archive_schema.json", "archive")
HIT = ROWS["lookups"][0]["by_hash"]


def build_archive(path, *, index=True, without_table=None, without_column=None, extra=False) -> bytes:
    """An archive file with the tables and the rows of archive_rows.json; `without_column` is a (table, column) pair. Returns its bytes."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    connection = sqlite3.connect(path)
    for table, columns in SCHEMA["required"].items():
        if table == without_table:
            continue
        names = [column for column in columns if (table, column) != without_column] + (["nsfw"] if extra and table == "models" else [])
        connection.execute(f"CREATE TABLE {table} ({', '.join(names)})")
        for row in ROWS["rows"][table]:
            values = {key: value for key, value in row.items() if key in names}
            connection.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})", list(values.values()))
    if extra:
        connection.execute("CREATE TABLE images (id, url)")
    if index and without_table != "model_files":
        connection.execute("CREATE INDEX model_files_sha256 ON model_files (sha256)")
    connection.commit()
    connection.close()
    return path.read_bytes()


async def noop():
    return None


def answer(status, body=b"", headers=None, *, cut=None, hold=None) -> Stream:
    """A streamed answer: the body, cut with a connection error after `cut` bytes, or held after `hold[0]` bytes until the event `hold[1]` is set."""
    stop = cut if cut is not None else hold[0] if hold else None

    async def chunks():
        if body[:stop]:
            yield body[:stop]
        if cut is not None:
            raise ConnectionFailure("cut")
        if hold:
            await hold[1].wait()
            if body[stop:]:
                yield body[stop:]
    return Stream(status, {key.lower(): value for key, value in (headers or {}).items()}, chunks(), noop)
