"""The directory picker, the path check and the environment facts (D1-D5). No aiohttp or ComfyUI imports.

The picker lists directory names only and never reads a file. Every path is judged on the string first; a network path
is touched only when it lies below a configured root.
"""
from __future__ import annotations

import os
import platform
import re
import sys
from collections.abc import Callable

from .fsops import CONTROL, error, validate_name
from .library import path_key
from .natural import natural_key
from .sidecar import DetailError
from .version import VERSION

DRIVES = "__drives__"
MAX_ENTRIES = 5000
WINDOWS = sys.platform == "win32"


class Files:
    """The file system calls of this module, in one place so a test can count them or make them fail."""

    isdir = staticmethod(os.path.isdir)
    exists = staticmethod(os.path.exists)
    isfile = staticmethod(os.path.isfile)
    scandir = staticmethod(os.scandir)
    listdir = staticmethod(os.listdir)
    mkdir = staticmethod(os.mkdir)
    access = staticmethod(os.access)

    @staticmethod
    def drives() -> list[str]:
        return [f"{letter}:/" for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.isdir(f"{letter}:/")]


class Directories:
    def __init__(self, roots: Callable[[], list[str]], home: Callable[[], str] = lambda: os.path.expanduser("~"), windows: bool = WINDOWS, files: Files | None = None):
        self.roots = roots
        self.home = home
        self.windows = windows
        self.fs = files or Files()

    # ------------------------------------------------------------------ the path

    def plain(self, value) -> str:
        """The normalised absolute path of a request, judged on the string alone; raises invalid_path."""
        if not isinstance(value, str):
            raise error("invalid_parameter", "path must be text.")
        if not value.strip() or CONTROL.search(value):
            raise error("invalid_path", "The path is empty or holds control characters.")
        text = value.strip().replace("\\", "/")
        if text.startswith(("//?/", "//./")):
            raise error("invalid_path", "Device paths are not accepted.")
        drive = re.match(r"^[A-Za-z]:(?=/|$)", text)
        unc = text.startswith("//")
        if ":" in (text.replace(drive.group(0), "", 1) if drive else text):
            raise error("invalid_path", "The path holds a colon or is relative to a drive.")
        if self.windows:
            if not (drive or unc):
                raise error("invalid_path", "The path must be absolute.")
        elif not text.startswith("/"):
            raise error("invalid_path", "The path must be absolute.")
        text = re.sub(r"(?<!^)/{2,}", "/", text) if unc else re.sub(r"/{2,}", "/", text)
        if any(part in (".", "..") for part in text.split("/")):
            raise error("invalid_path", "Dot segments are not accepted.")
        if len(text) > 3:
            text = text.rstrip("/")
        elif drive and len(text) == 2:
            text += "/"
        if unc and self.windows and not self.below_roots(text):
            raise error("invalid_path", "A network path is accepted only below a configured folder.")
        return text

    def below_roots(self, path: str) -> bool:
        key = path_key(path)
        return any(key == path_key(root).rstrip("/") or key.startswith(path_key(root).rstrip("/") + "/") for root in self.roots())

    # ------------------------------------------------------------------ D1

    def browse(self, value) -> dict:
        if value == DRIVES:
            if not self.windows:
                raise DetailError("not_found", "Directory does not exist", 404)
            return {"current_path": "", "parent_path": None, "directories": [{"name": drive, "path": drive, "is_parent": False} for drive in self.fs.drives()]}
        path = self.home().replace("\\", "/") if value == "" else self.plain(value)
        if len(path) > 1 and path != "/" and not re.fullmatch(r"[A-Za-z]:/", path):
            path = path.rstrip("/")
        if not self.fs.isdir(path):
            raise DetailError("not_found", "Directory does not exist", 404)
        try:
            with self.fs.scandir(path) as entries:
                names = []
                for entry in entries:
                    if entry.name.startswith("."):
                        continue
                    try:
                        if entry.is_dir():
                            names.append(entry.name)
                    except OSError:
                        continue
        except PermissionError:
            raise DetailError("permission_denied", "Permission denied", 403) from None
        except OSError:
            raise DetailError("not_found", "Directory does not exist", 404) from None
        names.sort(key=lambda name: (natural_key(name.casefold()), name))
        join = (lambda name: path + name) if path.endswith("/") else (lambda name: f"{path}/{name}")
        answer = {"current_path": path, "parent_path": self.parent(path), "directories": [{"name": name, "path": join(name), "is_parent": False} for name in names[:MAX_ENTRIES]]}
        if len(names) > MAX_ENTRIES:
            answer["truncated"] = True
        return answer

    def parent(self, path: str) -> str | None:
        if path == "/":
            return None
        if re.fullmatch(r"[A-Za-z]:/", path):
            return DRIVES
        parent = path.rsplit("/", 1)[0] or "/"
        if re.fullmatch(r"[A-Za-z]:", parent):
            parent += "/"
        if path.startswith("//") and not self.below_roots(parent):
            return None
        return parent

    # ------------------------------------------------------------------ D2

    def create(self, path_value, name_value) -> dict:
        path = self.plain(path_value) if path_value != DRIVES else self.plain("")
        if not isinstance(name_value, str):
            raise error("name_invalid", "The name is not valid.")
        name = name_value.strip()
        if not name:
            raise error("name_required", "Enter a folder name.")
        try:
            validate_name(name)
        except DetailError:
            raise error("name_invalid", "This folder name is not allowed.") from None
        if not self.fs.isdir(path):
            raise DetailError("not_found", "Directory does not exist", 404)
        try:
            taken = [entry for entry in self.fs.listdir(path) if (entry.casefold() == name.casefold() if self.windows else entry == name)]
            if taken:
                raise DetailError("already_exists", "A folder or file with this name already exists.", 409)
            target = path + name if path.endswith("/") else f"{path}/{name}"
            self.fs.mkdir(target)
        except DetailError:
            raise
        except FileExistsError:
            raise DetailError("already_exists", "A folder or file with this name already exists.", 409) from None
        except PermissionError:
            raise DetailError("permission_denied", "Permission denied", 403) from None
        except OSError as problem:
            raise DetailError("create_failed", f"Failed to create folder: {problem.strerror or problem}", 500) from None
        return {"path": target, "name": name}

    # ------------------------------------------------------------------ D3

    def validate(self, path_value, expect) -> dict:
        if not isinstance(path_value, str) or not path_value.strip():
            raise error("invalid_parameter", "path must be a non-empty text.")
        if expect is None:
            expect = "directory"
        if expect not in ("directory", "file"):
            raise error("invalid_parameter", "expect must be directory or file.")
        try:
            path = self.plain(path_value)
        except DetailError:
            return {"path": path_value.strip().replace("\\", "/"), "exists": False, "is_directory": False, "readable": False, "writable": False, "error_code": "path_not_found"}
        exists = bool(self.fs.exists(path))
        is_directory = exists and bool(self.fs.isdir(path))
        readable = exists and bool(self.fs.access(path, os.R_OK))
        writable = exists and bool(self.fs.access(path, os.W_OK))
        code = None
        if not exists:
            code = "path_not_found"
        elif expect == "directory" and not is_directory:
            code = "not_a_directory"
        elif expect == "file" and is_directory:
            code = "not_a_file"
        elif not readable:
            code = "not_readable"
        elif not writable:
            code = "not_writable"
        return {"path": path, "exists": exists, "is_directory": is_directory, "readable": readable, "writable": writable, "error_code": code}


# ---------------------------------------------------------------------------- D5

def system_name() -> str:
    system, release = platform.system(), platform.release()
    return f"{system} {release}".strip()


def environment(standalone: bool, versions: Callable[[], dict] | None = None) -> dict:
    """Local facts only: no network, no subprocess, nothing that names the machine or the user."""
    found = versions() if versions else {}
    return {"app_version": VERSION, "comfyui_version": found.get("comfyui_version"), "frontend_version": found.get("frontend_version"), "python_version": platform.python_version(),
            "platform": system_name(), "standalone": bool(standalone)}
