"""aria2c as a download engine: the child process, its JSON-RPC client and the engine check. The transfer of one row is in download.py.

The launcher, the port probe, the RPC transport and the PATH lookup are attributes, so tests replace them. No aiohttp server or ComfyUI imports.
"""
from __future__ import annotations

import asyncio
import os
import random
import secrets
import shutil
import socket
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass

import aiohttp

from .provider import USER_AGENT
from .settings import ARIA2_NAMES, is_aria2c

PORTS = range(6800, 7000)
RPC_TIMEOUT = 5
READY_SECONDS = 5
READY_STEP = 0.1
POLL_SECONDS = 1
FAILED_POLLS = 3
REMOVE_SECONDS = 2
STOP_SECONDS = 3
IDLE_SECONDS = 60
CRASH_WINDOW = 600
# The settings the engine check reads; a change of any other setting keeps its answer and the crash history.
ENGINE_SETTINGS = ("download_backend", "aria2c_path", "proxy_enabled", "proxy_type")
STATUS_KEYS = ["status", "totalLength", "completedLength", "downloadSpeed", "errorCode", "errorMessage"]
NUMBERS = ("totalLength", "completedLength", "downloadSpeed", "errorCode")

NOT_FOUND = "aria2c was not found on the PATH; using the built-in downloader."
NOT_EXECUTABLE = "The aria2c path in Settings is not an aria2c executable; using the built-in downloader."
NO_HTTPS = "This aria2c build has no HTTPS support; using the built-in downloader."
SOCKS = "aria2c cannot use a SOCKS proxy; using the built-in downloader."
CRASHED = "aria2c stopped unexpectedly; using the built-in downloader until the next restart or aria2 settings change."

# aria2's exit status of a download -> what the worker does. Codes not listed fail with source_error naming the code.
OUTCOMES = {1: "error", 2: "unavailable", 5: "unavailable", 6: "unavailable", 19: "unavailable", 29: "cooldown", 3: "fresh", 22: "fresh", 23: "fresh", 24: "fresh",
            32: "fresh", 8: "restart", 9: "disk_full", 15: "permission_denied", 16: "permission_denied", 17: "permission_denied", 18: "permission_denied",
            11: "storage_error", 13: "storage_error", 14: "storage_error"}


def conf_lines(port: int, secret: str, pid: int) -> list[str]:
    """The aria2.conf, one NAME=VALUE per line."""
    return [
        "enable-rpc=true", "rpc-listen-all=false", f"rpc-listen-port={port}", f"rpc-secret={secret}", "rpc-allow-origin-all=false", f"stop-with-process={pid}",
        "max-concurrent-downloads=5", "continue=true", "auto-file-renaming=false", "allow-overwrite=false", "file-allocation=none", "split=4",
        "max-connection-per-server=4", "min-split-size=20M", "max-tries=1", "retry-wait=0", "connect-timeout=10", "timeout=60", "follow-torrent=false",
        "follow-metalink=false", "enable-dht=false", "bt-enable-lpd=false", "enable-peer-exchange=false", "http-accept-gzip=false", "remote-time=false",
        "quiet=true", "summary-interval=0", "log=", f"user-agent={USER_AGENT}"]


class Unavailable(Exception):
    """aria2c cannot be used now; the text is the fallback reason of 6.1."""


class RpcFailure(Exception):
    """The RPC answered with an error or not at all. Never carries aria2's own message, which can hold a URL."""


class Crash(Exception):
    """The process exited or stopped answering while the download ran."""


class Lost(Exception):
    """aria2c no longer knows the download."""


def launch(argv: list[str], folder: str) -> subprocess.Popen:
    """Start the child without a shell, with discarded standard streams and, on Windows, without a console window."""
    return subprocess.Popen(argv, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)


def free_port() -> int:
    for port in random.sample(PORTS, len(PORTS)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise OSError("no free port from 6800 to 6999")


async def post(url: str, body: dict, timeout: float) -> object:
    """One JSON-RPC request to the loopback port, never through a proxy."""
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout), trust_env=False) as session:
            async with session.post(url, json=body) as reply:
                return await reply.json(content_type=None)
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError) as problem:
        raise RpcFailure(type(problem).__name__) from None


def numbers(status: dict) -> dict:
    """aria2 sends numbers as strings; they become integers here and nowhere else."""
    return {**status, **{key: int(status.get(key) or 0) for key in NUMBERS}}


def remove_file(path: str) -> None:
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


@dataclass
class Watch:
    progress: Callable[[dict], None]
    done: asyncio.Future


class Aria2Engine:
    def __init__(self, folder: str, clock: Callable[[], float], sleep: Callable):
        self.folder = folder
        self.conf = os.path.join(folder, "aria2.conf")
        self.clock, self.sleep = clock, sleep
        self.launch, self.free_port, self.post, self.which = launch, free_port, post, shutil.which
        self.pid = os.getpid()
        self.process = None
        self.url = self.secret = ""
        self.ids = 0
        self.lock = asyncio.Lock()
        self.watches: dict[str, Watch] = {}
        self.removals: set[asyncio.Future] = set()
        self.poller: asyncio.Task | None = None
        self.idle: asyncio.Task | None = None
        self.key: tuple | None = None
        self.found: tuple[str | None, str | None] = (None, None)
        self.problem: str | None = None
        self.crashes: list[float] = []

    # ------------------------------------------------------------------ the engine check

    def locate(self, path: str) -> tuple[str | None, str | None]:
        if not path:
            # On Windows `which` also accepts aria2c.cmd or .bat, which would run through cmd.exe: the same name rule as a typed path.
            found = self.which("aria2c")
            return (found, None) if found and os.path.basename(found).lower() in ARIA2_NAMES else (None, NOT_FOUND)
        return (path, None) if is_aria2c(path) else (None, NOT_EXECUTABLE)

    async def fallback(self, settings: dict) -> str | None:
        """Why aria2c cannot be used now; None when it can. Cached until an aria2 setting changes; starts no process."""
        key = tuple(settings[name] for name in ENGINE_SETTINGS)
        if key != self.key:
            self.found = await asyncio.to_thread(self.locate, settings["aria2c_path"])
            self.key, self.problem, self.crashes = key, None, []
        if self.found[1] or self.problem:
            return self.found[1] or self.problem
        return SOCKS if settings["proxy_enabled"] and settings["proxy_type"] in ("socks4", "socks5") else None

    # ------------------------------------------------------------------ the process

    async def ensure(self, settings: dict) -> None:
        """A ready process for the next download; raises Unavailable with the fallback text."""
        async with self.lock:
            if self.idle:
                self.idle.cancel()
                self.idle = None
            problem = await self.fallback(settings)
            if problem:
                raise Unavailable(problem)
            if self.process is not None and self.process.poll() is None:
                return
            await self.halt()
            await self.start(self.found[0])

    def write_conf(self, port: int) -> None:
        os.makedirs(self.folder, exist_ok=True)
        descriptor = os.open(self.conf, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write("\n".join(conf_lines(port, self.secret, self.pid)) + "\n")
        os.chmod(self.conf, 0o600)

    async def start(self, executable: str) -> None:
        try:
            port = await asyncio.to_thread(self.free_port)
        except OSError:
            raise Unavailable(self.failed("no free port from 6800 to 6999")) from None
        self.secret = secrets.token_hex(16)
        self.url = f"http://127.0.0.1:{port}/jsonrpc"
        try:
            await asyncio.to_thread(self.write_conf, port)
        except OSError as error:
            raise Unavailable(self.failed(f"its configuration could not be written: {type(error).__name__}")) from None
        try:
            self.process = await asyncio.to_thread(self.launch, [executable, f"--conf-path={self.conf}"], self.folder)
        except OSError as error:
            await asyncio.to_thread(remove_file, self.conf)
            raise Unavailable(self.failed(type(error).__name__)) from None
        deadline = self.clock() + READY_SECONDS
        while True:
            code = self.process.poll()
            if code is not None:
                await self.halt()
                raise Unavailable(self.failed(f"it exited with code {code}"))
            try:
                version = await self.call("aria2.getVersion")
            except RpcFailure:
                version = None
            if isinstance(version, dict):
                if "HTTPS" in (version.get("enabledFeatures") or []):
                    return
                await self.stop("aria2.forceShutdown")
                self.problem = NO_HTTPS
                raise Unavailable(NO_HTTPS)
            if self.clock() >= deadline:
                await self.halt()
                raise Unavailable(self.failed(f"no answer within {READY_SECONDS} s"))
            await self.sleep(READY_STEP)

    def failed(self, reason: str) -> str:
        self.problem = f"aria2c could not be started ({reason}); using the built-in downloader."
        return self.problem

    async def halt(self) -> None:
        """Terminate the child this backend started when it still runs, and delete the conf file."""
        process, self.process = self.process, None
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                await asyncio.to_thread(process.wait, STOP_SECONDS)
            except subprocess.TimeoutExpired:
                process.kill()
                await asyncio.to_thread(process.wait)
        await asyncio.to_thread(remove_file, self.conf)

    async def stop(self, method: str = "aria2.shutdown") -> None:
        """Ask aria2c to exit, terminate it when it is alive 3 s later, delete the conf file. The rows removed their downloads when they stopped."""
        if self.process is not None and self.process.poll() is None:
            try:
                await self.call(method)
            except RpcFailure:
                pass
            deadline = self.clock() + STOP_SECONDS
            while self.process.poll() is None and self.clock() < deadline:
                await self.sleep(READY_STEP)
        await self.halt()

    async def close(self) -> None:
        for task in (self.idle, self.poller):
            if task:
                task.cancel()
        async with self.lock:
            await self.stop()

    async def idle_stop(self) -> None:
        await self.sleep(IDLE_SECONDS)
        async with self.lock:
            if not self.watches:
                self.idle = None
                await self.stop()

    # ------------------------------------------------------------------ RPC

    async def request(self, method: str, params: list):
        self.ids += 1
        answer = await self.post(self.url, {"jsonrpc": "2.0", "id": str(self.ids), "method": method, "params": params}, RPC_TIMEOUT)
        if not isinstance(answer, dict) or "result" not in answer:
            raise RpcFailure(method)
        return answer["result"]

    async def call(self, method: str, *params):
        return await self.request(method, [f"token:{self.secret}", *params])

    # ------------------------------------------------------------------ downloads

    async def download(self, url: str, directory: str, out: str, proxy: str | None, progress: Callable[[dict], None]) -> dict:
        """Hand one URL to aria2c and wait until it ends; answers the last status (complete or error) with integer numbers.
        Raises Crash, Lost or RpcFailure. A cancelled call removes the download and keeps its files."""
        options = {"dir": os.path.normpath(directory), "out": out}
        if proxy:
            options["all-proxy"] = proxy
        add = asyncio.ensure_future(self.call("aria2.addUri", [url], options))
        try:
            gid = await asyncio.shield(add)
        except asyncio.CancelledError:
            # aria2c may accept the download after the row was paused or removed; it is removed as soon as its gid is known.
            cleanup = asyncio.ensure_future(self.remove_added(add))
            self.removals.add(cleanup)
            cleanup.add_done_callback(self.removals.discard)
            raise
        watch = self.watches[gid] = Watch(progress, asyncio.get_running_loop().create_future())
        if self.poller is None or self.poller.done():
            self.poller = asyncio.create_task(self.poll())
        try:
            status = await watch.done
        except asyncio.CancelledError:
            if self.watches.pop(gid, None) is not None:
                await asyncio.shield(self.remove(gid))
            raise
        finally:
            if not self.watches and self.process is not None and (self.idle is None or self.idle.done()):
                self.idle = asyncio.create_task(self.idle_stop())
        try:
            await self.call("aria2.removeDownloadResult", gid)
        except RpcFailure:
            pass
        return status

    async def remove_added(self, add: asyncio.Future) -> None:
        try:
            gid = await add
        except RpcFailure:
            return
        await self.remove(gid)

    async def remove(self, gid: str) -> None:
        """5.5: forceRemove, wait up to 2 s for `removed`, drop the result. aria2 keeps the control file, so the bytes survive."""
        try:
            await self.call("aria2.forceRemove", gid)
            deadline = self.clock() + REMOVE_SECONDS
            while (await self.call("aria2.tellStatus", gid, ["status"])).get("status") != "removed" and self.clock() < deadline:
                await self.sleep(READY_STEP)
            await self.call("aria2.removeDownloadResult", gid)
        except RpcFailure:
            pass

    async def poll(self) -> None:
        """5.3: once per second one system.multicall for every active download; three failed polls in a row are a crash."""
        failed = 0
        while self.watches:
            await self.sleep(POLL_SECONDS)
            gids = list(self.watches)
            if not gids:
                return
            if self.process is None or self.process.poll() is not None:
                return await self.crashed()
            calls = [{"methodName": "aria2.tellStatus", "params": [f"token:{self.secret}", gid, STATUS_KEYS]} for gid in gids]
            try:
                answers = await self.request("system.multicall", [calls])
            except RpcFailure:
                failed += 1
                if failed >= FAILED_POLLS:
                    return await self.crashed()
                continue
            failed = 0
            try:
                self.dispatch(gids, answers)
            except (TypeError, ValueError, KeyError):
                # An answer of another shape than aria2's would leave the downloads waiting forever.
                return await self.crashed()

    def dispatch(self, gids: list[str], answers) -> None:
        if not isinstance(answers, list):
            raise TypeError("system.multicall did not answer a list")
        for gid, answer in zip(gids, answers):
            watch = self.watches.get(gid)
            if watch is None:
                continue
            if not isinstance(answer, list) or not answer or not isinstance(answer[0], dict):
                del self.watches[gid]
                watch.done.set_exception(Lost())
                continue
            status = numbers(answer[0])
            watch.progress(status)
            if status["status"] not in ("active", "waiting"):
                del self.watches[gid]
                watch.done.set_result(status)

    async def crashed(self) -> None:
        """6.2: every active download fails transiently; a second crash within 10 minutes disables the engine until a setting changes."""
        for watch in self.watches.values():
            watch.done.set_exception(Crash())
        self.watches.clear()
        now = self.clock()
        self.crashes = [at for at in self.crashes if now - at < CRASH_WINDOW] + [now]
        if len(self.crashes) >= 2:
            self.problem = CRASHED
        async with self.lock:
            await self.halt()
