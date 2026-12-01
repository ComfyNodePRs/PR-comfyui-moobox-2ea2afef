"""Showing a model or its sidecar in the file manager. No ComfyUI imports."""
from __future__ import annotations

import ipaddress
import os
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable, Mapping

from .library import path_key
from .sidecar import DetailError

CONTROL = re.compile(r"[\x00-\x1f]")


def outside(message: str = "The path is not inside a library folder.") -> DetailError:
    return DetailError("outside_library", message, 400)


def safe_path(value, roots: list[str]) -> str:
    """The normalised path when it lies in a library root, decided on the string alone."""
    if not isinstance(value, str) or not value:
        raise DetailError("invalid_parameter", "file_path is required.", 400)
    path = value.replace("\\", "/")
    if CONTROL.search(path):
        raise outside()
    is_unc = path.startswith("//")
    if not (is_unc or path.startswith("/") or re.match(r"^[A-Za-z]:/", path)):
        raise outside()
    if any(part in (".", "..") for part in path.split("/")):
        raise outside()
    path = path.rstrip("/") or "/"
    key = path_key(path)
    for root in roots:
        root_key = path_key(root)
        if key == root_key or key.startswith(root_key.rstrip("/") + "/"):
            return path
    raise outside()


def default_launch(action: str, path: str, platform: str) -> None:
    """Start the platform's file manager without a shell; the process is detached and its output discarded."""
    if platform == "win32":
        command = ["explorer.exe", f"/select,{path}"] if action == "select" else ["explorer.exe", path]
    elif platform == "darwin":
        command = ["open", "-R", path] if action == "select" else ["open", path]
    else:
        command = ["xdg-open", path]
    options = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys.platform == "win32":
        options["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        options["start_new_session"] = True
    process = subprocess.Popen(command, **options)
    threading.Thread(target=process.wait, daemon=True).start()


class Locations:
    """The launcher, the platform and the probes are attributes so tests can replace them."""

    def __init__(self):
        self.platform = sys.platform
        self.env: Mapping[str, str] = os.environ
        self.which: Callable[[str], str | None] = shutil.which
        self.launcher: Callable[[str, str, str], None] = default_launch
        self.exists: Callable[[str], bool] = os.path.exists
        self.isfile: Callable[[str], bool] = os.path.isfile
        self.isdir: Callable[[str], bool] = os.path.isdir

    def can_show(self) -> bool:
        if self.platform in ("win32", "darwin"):
            return True
        return bool((self.env.get("DISPLAY") or self.env.get("WAYLAND_DISPLAY")) and self.which("xdg-open"))

    def local(self, peer: str | None, headers) -> bool:
        if headers.get("X-Forwarded-For") or headers.get("Forwarded") or not peer:
            return False
        try:
            return ipaddress.ip_address(peer.split("%")[0]).is_loopback
        except ValueError:
            return False

    def show(self, target: str, peer: str | None, headers) -> dict:
        """Open the file manager on this computer for a local request, else answer the clipboard form."""
        is_dir = self.isdir(target)
        folder = target if is_dir else target.rsplit("/", 1)[0]
        if self.local(peer, headers) and self.can_show():
            if self.platform in ("win32", "darwin"):
                action = "open" if is_dir else "select"
            else:
                action = "open"
            path = folder if action == "open" and self.platform not in ("win32", "darwin") else target
            if self.platform == "win32":
                path = path.replace("/", "\\")
            try:
                self.launcher(action, path, self.platform)
                return {}
            except Exception:
                pass
        return {"mode": "clipboard", "path": folder}
