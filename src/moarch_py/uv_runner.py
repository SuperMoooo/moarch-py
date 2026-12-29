"""Runs uv (and other tools) in the generated project."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path


class ToolMissingError(Exception):
    """Raised when uv is not on PATH."""


class CommandFailedError(Exception):
    """Raised when a command in the generated project exits non-zero."""

    def __init__(self, command: list[str], output: str) -> None:
        self.command = command
        self.output = output
        super().__init__(f"`{' '.join(command)}` failed:\n{output}")


def find_tool(name: str) -> str | None:
    """The absolute path of [name] on PATH, never one lying in the current folder."""
    # Windows looks in the current folder before PATH unless this is set, so a
    # cloned project holding a `uv.exe` would have it run.
    os.environ["NODEFAULTCURRENTDIRECTORYINEXEPATH"] = "1"
    found = shutil.which(name)
    return found if found is not None and Path(found).is_absolute() else None


def uv_version() -> str | None:
    """The installed uv's version (`0.12.11`), or None when uv is not installed."""
    uv = find_tool("uv")
    if uv is None:
        return None
    completed = _run_captured([uv, "--version"], cwd=None)
    match = re.search(r"\d+\.\d+\.\d+", completed.stdout)
    return match.group(0) if match else None


def run(command: list[str], *, cwd: Path) -> str:
    """Runs [command] in [cwd] and returns its output; raises CommandFailedError on failure."""
    tool = find_tool(command[0])
    if tool is None:
        raise ToolMissingError(f"`{command[0]}` is not installed or not on PATH.")
    completed = _run_captured([tool, *command[1:]], cwd=cwd)
    output = (completed.stdout + completed.stderr).strip()
    if completed.returncode != 0:
        raise CommandFailedError(command, output)
    return output


def _run_captured(command: list[str], *, cwd: Path | None) -> subprocess.CompletedProcess[str]:
    # uv, ruff and git write UTF-8; Windows would decode it as cp1252 and fail.
    return subprocess.run(
        command, cwd=cwd, capture_output=True, encoding="utf-8", errors="replace", check=False
    )
