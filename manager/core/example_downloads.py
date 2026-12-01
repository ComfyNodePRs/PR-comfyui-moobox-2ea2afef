"""Downloading the example images a sidecar names: one image, X7, the library-wide job and the hook after a download. No aiohttp or ComfyUI imports."""
from __future__ import annotations

import asyncio
import logging
import os
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit, urlunsplit

from . import netfetch
from .examples import EXTENSIONS, KIND_EXTENSION, NO_FOLDER, ExampleService, invalid, limit_of, sniff_kind, valid_hash
from .filters import _listed
from .library import LIBRARIES, enabled_libraries
from .provider import BULK, INTERACTIVE, USER_AGENT, ConnectionFailure, ProviderError, Response, proxy_url, retry_hint
from .sidecar import DetailError

log = logging.getLogger(__name__)

TYPE_WORDS = {"lora": "loras", "checkpoint": "checkpoints", "embedding": "embeddings", "other": "other"}
DEFAULT_TYPES = ["lora", "checkpoint", "embedding"]
PERMANENT = (400, 401, 403, 404, 410)
ATTEMPTS = 3
MAX_HOPS = 3
GIVE_UP_AFTER = 5
NETWORK_LIMIT = 3
KEPT_ERRORS = 20
MAX_HASHES = 100
HEADER_TIMEOUT = 10
TOTAL_TIMEOUT = 120
IMAGE_FILE = re.compile(r"^image_(\d+)\.[A-Za-z0-9]+$")
HOST = "image.civitai.com"


class Stopped(Exception):
    pass


class JobError(Exception):
    """The library-wide job ends as `error` with this text."""


@dataclass
class Outcome:
    kind: str  # saved, permanent, transient
    reason: str = ""


@dataclass
class ModelResult:
    saved: int = 0
    errors: list = field(default_factory=list)
    failed: bool = False
    transient: bool = False


def request_url(entry: dict, optimize: bool) -> str:
    """The URL that is requested for an entry; only the image host's `original=true` segment is rewritten."""
    url = entry["url"]
    if not optimize:
        return url
    parts = urlsplit(url)
    segments = parts.path.split("/")
    if parts.hostname != HOST or "original=true" not in segments:
        return url
    width = entry.get("width")
    width = width if isinstance(width, int) and not isinstance(width, bool) and 1 <= width <= 1024 else 1024
    segments[segments.index("original=true")] = f"transcode=true,width={width},optimized=true" if entry.get("type") == "video" else f"width={width},optimized=true"
    return urlunsplit(parts._replace(path="/".join(segments)))


def downloadable(images) -> list[tuple[int, dict]]:
    return [(index, entry) for index, entry in enumerate(images if isinstance(images, list) else []) if isinstance(entry, dict) and isinstance(entry.get("url"), str) and entry["url"]]


class Run:
    """What a caller lends the downloader: whether it waits out a cooldown, its priority at the limiter and hooks for pause and stop."""

    wait = False
    priority = INTERACTIVE

    def __init__(self):
        self.requests = 0
        self.limited = False

    async def checkpoint(self) -> None:
        pass

    async def guard(self, coro):
        return await coro

    async def cooldown(self, seconds: int) -> None:
        raise NotImplementedError

    def note(self, outcome: Outcome) -> None:
        pass


class ForceRun(Run):
    """X7: never waits."""


class BackgroundRun(Run):
    """The hook after a download: waits like the job, but has no state to show."""

    wait = True
    priority = BULK

    def __init__(self, sleep):
        super().__init__()
        self.sleep = sleep

    async def cooldown(self, seconds: int) -> None:
        await self.sleep(seconds)


class Job:
    def __init__(self, optimize: bool, types: list[str], total: int, clock, wall):
        self.status = "running"
        self.total = total
        self.completed = 0
        self.current = ""
        self.errors: list[str] = []
        self.last_error = ""
        self.clock, self.wall = clock, wall
        self.start_time = wall()
        self.started = clock()
        self.end_time = None
        self.ended = None
        self.failed = 0
        self.retryable = 0
        self.downloaded = 0
        self.optimize = optimize
        self.types = types
        self.running = asyncio.Event()
        self.running.set()
        self.stop = asyncio.Event()
        self.task: asyncio.Task | None = None

    @property
    def active(self) -> bool:
        return self.status in ("running", "paused", "stopping")

    def finish(self, status: str) -> None:
        self.status = status
        self.current = ""
        self.end_time = self.wall()
        self.ended = self.clock()

    def view(self) -> dict:
        return {"status": self.status, "total": self.total, "completed": self.completed, "current_model": self.current, "errors": self.errors[-KEPT_ERRORS:], "last_error": self.last_error,
                "start_time": self.start_time, "end_time": self.end_time, "elapsed_seconds": (self.ended if self.ended is not None else self.clock()) - self.started,
                "failed_count": self.failed, "retryable_count": self.retryable, "downloaded_files": self.downloaded, "optimize": self.optimize, "model_types": self.types}


IDLE = {"status": "idle", "total": 0, "completed": 0, "current_model": "", "errors": [], "last_error": "", "start_time": None, "end_time": None, "elapsed_seconds": 0,
        "failed_count": 0, "retryable_count": 0, "downloaded_files": 0, "optimize": False, "model_types": []}


class JobRun(Run):
    wait = True
    priority = BULK

    def __init__(self, job: Job, sleep):
        super().__init__()
        self.job, self.sleep = job, sleep
        self.network = 0

    async def checkpoint(self) -> None:
        while True:
            if self.job.stop.is_set():
                raise Stopped()
            if self.job.running.is_set():
                return
            waiters = {asyncio.ensure_future(self.job.running.wait()), asyncio.ensure_future(self.job.stop.wait())}
            try:
                await asyncio.wait(waiters, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for waiter in waiters:
                    waiter.cancel()

    async def guard(self, coro):
        task = asyncio.ensure_future(coro)
        stopper = asyncio.ensure_future(self.job.stop.wait())
        try:
            await asyncio.wait({task, stopper}, return_when=asyncio.FIRST_COMPLETED)
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                raise Stopped()
            return task.result()
        finally:
            stopper.cancel()

    async def cooldown(self, seconds: int) -> None:
        self.job.last_error = f"Rate limited by the image host; waiting {seconds} s."
        remaining = seconds
        while remaining > 0:
            await self.checkpoint()
            await self.sleep(min(1, remaining))
            remaining -= 1
        self.job.last_error = ""

    def note(self, outcome: Outcome) -> None:
        self.network = self.network + 1 if outcome.reason == "network error" else 0
        if self.network >= NETWORK_LIMIT:
            raise JobError("The image host cannot be reached.")


class ExampleDownloads:
    def __init__(self, examples: ExampleService, sync):
        self.examples = examples
        self.sync = sync
        self.library = examples.library
        self.resolver = netfetch.system_resolver
        self.job: Job | None = None
        self.tasks: set[asyncio.Task] = set()
        examples.job_active = lambda: self.job is not None and self.job.active

    @property
    def requester(self):
        return self.sync.requester

    def clock(self) -> float:
        return self.requester.clock()

    # ------------------------------------------------------------------ one image

    async def vet(self, url: str, proxied: bool) -> None:
        """The URL rules: https only, no credentials, public addresses only (a proxy resolves the name itself)."""
        scheme, host, _ = netfetch.check_url(url)
        if scheme != "https":
            raise netfetch.forbidden("Only https addresses are accepted.")
        if not proxied:
            netfetch.check_addresses(await asyncio.to_thread(self.resolver, host))

    async def attempt(self, root: str, sha: str, index: int, url: str, proxy: str | None) -> tuple:
        """One request with its redirects and the body saved: ("saved",), ("http", status, headers) or ("permanent", reason)."""
        headers = {"User-Agent": USER_AGENT, "Accept": "image/*,video/*;q=0.9,*/*;q=0.5"}
        current = url
        for hop in range(MAX_HOPS + 1):
            try:
                await self.vet(current, proxy is not None)
            except DetailError:
                return ("permanent", "URL refused")
            stream = await self.sync.transport.stream("GET", current, headers, proxy, HEADER_TIMEOUT)
            try:
                if stream.status in (301, 302, 303, 307, 308):
                    location = stream.headers.get("location")
                    if not location or hop == MAX_HOPS:
                        return ("permanent", "URL refused")
                    current = urljoin(current, location)
                    continue
                if stream.status != 200:
                    return ("http", stream.status, stream.headers)
                return await self.save_body(root, sha, index, stream)
            finally:
                await stream.close()
        return ("permanent", "URL refused")

    async def save_body(self, root: str, sha: str, index: int, stream) -> tuple:
        folder = os.path.join(root, sha)
        temp = os.path.join(folder, f".image_{index}.tmp")
        made = not os.path.isdir(folder)
        file, head, total, extension = None, b"", 0, ""
        try:
            async for block in stream.chunks:
                total += len(block)
                if file is None:
                    head += block
                    if len(head) < 16:
                        continue
                    kind = sniff_kind(head)
                    if kind is None:
                        return ("permanent", "unsupported content")
                    extension = KIND_EXTENSION[kind]
                    os.makedirs(folder, exist_ok=True)
                    file = open(temp, "wb")
                    block = head
                if total > limit_of(extension):
                    return ("permanent", "too large")
                file.write(block)
            if file is None:
                kind = sniff_kind(head)
                if kind is None:
                    return ("permanent", "unsupported content")
                extension = KIND_EXTENSION[kind]
                os.makedirs(folder, exist_ok=True)
                file = open(temp, "wb")
                file.write(head)
            file.close()
            file = None
            os.replace(temp, os.path.join(folder, f"image_{index}{extension}"))
            temp = None
            return ("saved",)
        finally:
            if file is not None:
                file.close()
            if temp and os.path.exists(temp):
                os.remove(temp)
            if made:
                self.examples.drop_empty(folder)

    async def fetch(self, root: str, sha: str, index: int, entry: dict, optimize: bool, run: Run) -> Outcome:
        url = request_url(entry, optimize)
        try:
            proxy = proxy_url(await self.library.settings.get())
        except ProviderError:
            return Outcome("transient", "network error")
        try:
            await self.vet(url, proxy is not None)
        except DetailError:
            return Outcome("permanent", "URL refused")
        gate = self.requester.gate(urlsplit(url).hostname)
        failures = rate_limited = 0
        while True:
            await run.checkpoint()
            remaining = gate.remaining()
            if remaining:
                if not run.wait:
                    if run.requests == 0:
                        raise self.rate_error(remaining)
                    run.limited = True
                    return Outcome("transient", "rate limited")
                await run.cooldown(remaining)
                continue
            await gate.acquire(run.priority)
            reason = ""
            try:
                run.requests += 1
                result = await run.guard(asyncio.wait_for(self.attempt(root, sha, index, url, proxy), TOTAL_TIMEOUT))
            except ConnectionFailure:
                result, reason = None, "network error"
            except asyncio.TimeoutError:
                result, reason = None, "timed out"
            finally:
                gate.release()
            if result is None:
                failures += 1
                if failures >= ATTEMPTS:
                    return Outcome("transient", reason)
                await self.requester.sleep(failures)
                continue
            if result[0] == "saved":
                gate.streak = 0
                return Outcome("saved")
            if result[0] == "permanent":
                return Outcome("permanent", result[1])
            status, headers = result[1], result[2]
            if status == 429 or (status == 503 and "retry-after" in headers):
                gate.start_cooldown(retry_hint(Response(status, headers, b"")))
                rate_limited += 1
                if not run.wait:
                    run.limited = True
                    return Outcome("transient", "rate limited")
                if rate_limited >= GIVE_UP_AFTER:
                    raise JobError("The image host keeps answering Too Many Requests.")
                continue
            if status >= 500:
                failures += 1
                if failures >= ATTEMPTS:
                    return Outcome("transient", f"HTTP {status}")
                await self.requester.sleep(failures)
                continue
            return Outcome("permanent", f"HTTP {status}")

    def rate_error(self, seconds: int) -> DetailError:
        error = DetailError("rate_limited", "The image host is limiting requests; try again later.", 429)
        error.extra = {"retry_after": seconds, "retryAfter": seconds}
        error.headers = {"Retry-After": str(seconds)}
        return error

    # ------------------------------------------------------------------ one model

    async def failures_of(self, sha: str) -> dict[int, str]:
        return await self.library.read(lambda connection: {row["idx"]: row["url"] for row in connection.execute("SELECT idx, url FROM example_failures WHERE sha256 = ?", (sha,))})

    async def remember(self, sha: str, index: int, url: str, reason: str) -> None:
        def work(connection):
            connection.execute("INSERT INTO example_failures (sha256, idx, url, reason, at) VALUES (?, ?, ?, ?, ?) ON CONFLICT(sha256, idx) DO UPDATE SET url = excluded.url, reason = excluded.reason, at = excluded.at",
                               (sha, index, url, reason, self.sync.now()))
            connection.commit()
        await self.library.read(work)

    async def forget(self, sha: str, index: int) -> None:
        def work(connection):
            connection.execute("DELETE FROM example_failures WHERE sha256 = ? AND idx = ?", (sha, index))
            connection.commit()
        await self.library.read(work)

    @staticmethod
    def existing_indexes(root: str, sha: str) -> set[int]:
        try:
            return {int(match.group(1)) for name in os.listdir(os.path.join(root, sha)) if (match := IMAGE_FILE.match(name)) and os.path.splitext(name)[1].lower() in EXTENSIONS}
        except OSError:
            return set()

    async def missing(self, root: str, row, ignore_failures: bool) -> list[tuple[int, dict]]:
        civitai = (await self.examples.detail.sidecar_of(row)).get("civitai")
        entries = downloadable(civitai.get("images") if isinstance(civitai, dict) else None)
        have = await asyncio.to_thread(self.existing_indexes, root, row["sha256"])
        failed = {} if ignore_failures else await self.failures_of(row["sha256"])
        return [(index, entry) for index, entry in entries if index not in have and failed.get(index) != entry["url"]]

    async def process(self, root: str, row, settings: dict, optimize: bool, run: Run, ignore_failures: bool = False) -> ModelResult:
        """Download the missing entries of one model under the hash's lock. Existing files are never replaced."""
        sha = row["sha256"]
        label = f"{self.examples.display(row, settings)} ({sha[:8]})"
        result = ModelResult()
        async with self.examples.lock(sha):
            for index, entry in await self.missing(root, row, ignore_failures):
                if run.limited:
                    outcome = Outcome("transient", "rate limited")
                else:
                    outcome = await self.fetch(root, sha, index, entry, optimize, run)
                if outcome.kind == "saved":
                    result.saved += 1
                    await self.forget(sha, index)
                    run.note(outcome)
                    continue
                result.errors.append(f"{label}: image {index}: {outcome.reason}")
                result.failed = True
                if outcome.kind == "permanent":
                    await self.remember(sha, index, entry["url"], outcome.reason)
                else:
                    result.transient = True
                run.note(outcome)
        return result

    # ------------------------------------------------------------------ X7

    def parse_types(self, value, default: list[str]) -> list[str]:
        if value is None:
            return default
        if not isinstance(value, list) or not value or any(word not in TYPE_WORDS for word in value):
            raise invalid("model_types must name lora, checkpoint, embedding or other.")
        return list(dict.fromkeys(value))

    def parse_optimize(self, body: dict, settings: dict) -> bool:
        value = body.get("optimize")
        if value is None:
            return bool(settings.get("optimize_example_images"))
        if not isinstance(value, bool):
            raise invalid("optimize must be true or false.")
        return value

    async def force(self, body: dict) -> dict:
        root, settings = await self.examples.existing()
        hashes = body.get("model_hashes")
        if not isinstance(hashes, list) or not 1 <= len(hashes) <= MAX_HASHES:
            raise invalid("model_hashes must list 1 to 100 hashes.")
        hashes = list(dict.fromkeys(valid_hash(item) for item in hashes))
        optimize = self.parse_optimize(body, settings)
        libraries = {TYPE_WORDS[word] for word in self.parse_types(body.get("model_types"), list(TYPE_WORDS))}
        run = ForceRun()
        errors, saved, successful = [], 0, 0
        for sha in hashes:
            rows = [row for row in await self.examples.models_of(sha, settings) if row["library"] in libraries]
            if not rows:
                errors.append(f"{sha[:8]}: not in the library")
                continue
            result = await self.process(root, rows[0], settings, optimize, run, ignore_failures=True)
            saved += result.saved
            errors.extend(result.errors)
            successful += not result.errors
        return {"message": f"Downloaded {saved} files.", "result": {"total": len(hashes), "processed": len(hashes), "successful": successful, "errors": errors}}

    # ------------------------------------------------------------------ the job

    def status(self) -> dict:
        job = self.job
        return {"is_downloading": bool(job and job.active), "status": job.view() if job else dict(IDLE)}

    async def job_models(self, settings: dict, words: list[str]) -> list:
        listed, args = _listed(settings)
        enabled = enabled_libraries(settings)

        def work(connection):
            rows, seen = [], set()
            for library in LIBRARIES:
                if library not in enabled or library not in {TYPE_WORDS[word] for word in words}:
                    continue
                for row in connection.execute(f"SELECT m.* FROM models m WHERE {listed} AND m.sha256 != '' AND m.civ_id IS NOT NULL ORDER BY m.path_lower", [library, *args]):
                    if row["sha256"] not in seen:
                        seen.add(row["sha256"])
                        rows.append(row)
            return rows
        return await self.library.read(work)

    async def start(self, body: dict) -> dict:
        root, settings = await self.examples.existing()
        if self.job and self.job.active:
            raise DetailError("busy", "Example images are already being downloaded.", 409)
        optimize = self.parse_optimize(body, settings)
        words = self.parse_types(body.get("model_types"), list(DEFAULT_TYPES))
        models = await self.job_models(settings, words)
        job = self.job = Job(optimize, words, len(models), self.clock, self.sync.now)
        if not models:
            job.finish("completed")
        else:
            job.task = asyncio.create_task(self.run(job, root, settings, models))
            self.tasks.add(job.task)
            job.task.add_done_callback(self.tasks.discard)
        return {"message": "Example image download started.", **self.status()}

    async def run(self, job: Job, root: str, settings: dict, models: list) -> None:
        run = JobRun(job, self.requester.sleep)
        try:
            for row in models:
                await run.checkpoint()
                if not await asyncio.to_thread(os.path.isdir, root):
                    raise JobError(NO_FOLDER)
                job.current = f"{self.examples.display(row, settings)} ({row['sha256'][:8]})"
                result = await self.process(root, row, settings, job.optimize, run)
                job.completed += 1
                job.downloaded += result.saved
                job.errors.extend(result.errors)
                if result.errors:
                    job.last_error = result.errors[-1]
                job.failed += result.failed
                job.retryable += result.transient
                job.current = ""
            job.finish("completed")
        except Stopped:
            job.finish("stopped")
        except JobError as error:
            job.last_error = str(error)
            job.finish("error")
        except asyncio.CancelledError:
            job.finish("stopped")
            raise
        except (DetailError, OSError) as error:
            job.last_error = str(error)
            job.finish("error")
        except Exception:
            log.exception("The example image download failed unexpectedly.")
            job.last_error = "The example image download failed unexpectedly."
            job.finish("error")

    def control(self, action: str) -> dict:
        job = self.job
        states = {"pause": ("running", "paused"), "resume": ("paused", "running"), "stop": ("running", "paused")}
        noop = {"pause": "paused", "resume": "running", "stop": "stopping"}
        if job is None or not job.active or (job.status not in states[action] and job.status != noop[action]):
            raise DetailError("not_running", "Nothing is downloading.", 400)
        message = {"pause": "Paused.", "resume": "Resumed.", "stop": "Stopping."}[action]
        if job.status != noop[action]:
            if action == "pause":
                job.status = "paused"
                job.running.clear()
            elif action == "resume":
                job.status = "running"
                job.running.set()
            else:
                job.status = "stopping"
                job.stop.set()
        return {"message": message, **self.status()}

    # ------------------------------------------------------------------ the hook

    def auto_download(self, sha: str) -> None:
        """After a download completed: fetch the example images of the new file in the background."""
        task = asyncio.create_task(self.auto(sha))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def auto(self, sha: str) -> None:
        try:
            settings = await self.library.settings.get()
            root = (settings.get("example_images_path") or "").strip()
            if not settings.get("auto_download_example_images") or not root or not await asyncio.to_thread(os.path.isdir, root):
                return
            rows = await self.examples.models_of(sha, settings)
            if rows:
                await self.process(root, rows[0], settings, bool(settings.get("optimize_example_images")), BackgroundRun(self.requester.sleep))
        except asyncio.CancelledError:
            raise
        except Exception as error:
            log.warning("The example images of a new download could not be fetched: %s", type(error).__name__)

    async def close(self) -> None:
        if self.job and self.job.active:
            self.job.stop.set()
        for task in list(self.tasks):
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
