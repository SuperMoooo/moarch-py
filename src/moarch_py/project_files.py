"""Reads and writes the files of a project, with a clear error when one cannot be used."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import tomlkit
from tomlkit.exceptions import TOMLKitError


class ProjectFileError(Exception):
    """Raised when a project's file is missing, unreadable or outside the project."""


def read_project_text(path: Path) -> str:
    """The text of [path]; ProjectFileError when it is missing or not UTF-8 text."""
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise ProjectFileError(f"{path} does not exist. Restore it from git.") from error
    except UnicodeDecodeError as error:
        raise ProjectFileError(f"{path} is not UTF-8 text. Save it as UTF-8.") from error
    except OSError as error:
        raise ProjectFileError(f"{path} cannot be read: {error.strerror}.") from error


def read_project_toml(path: Path) -> tomlkit.TOMLDocument:
    """The parsed TOML of [path]; ProjectFileError when it is not valid TOML."""
    return parse_project_toml(read_project_text(path), path)


def parse_project_toml(source: str, path: Path) -> tomlkit.TOMLDocument:
    """[source], read from [path], as TOML; ProjectFileError when it is not valid."""
    try:
        return tomlkit.parse(source)
    except TOMLKitError as error:
        raise ProjectFileError(f"{path} is not valid TOML: {error}") from error


def refuse_paths_outside(root: Path, relative_paths: Iterable[str]) -> None:
    """Raises ProjectFileError when a path leaves [root], as through a symlinked folder."""
    resolved_root = root.resolve()
    for relative_path in relative_paths:
        target = (root / relative_path).resolve()
        if not target.is_relative_to(resolved_root):
            raise ProjectFileError(
                f"{relative_path} leads outside the project, to {target}. Nothing was written."
            )


def write_project_text(root: Path, relative_path: str, content: str) -> None:
    """Writes [content] inside [root], with LF line endings on every OS."""
    refuse_paths_outside(root, [relative_path])
    target = root / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="\n")
