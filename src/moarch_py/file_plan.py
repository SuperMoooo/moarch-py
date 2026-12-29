"""Files to write, collected in memory and checked before anything touches disk.

Every command builds a `FilePlan` first and writes it last. A conflict (a file
that already exists and was not made by moarch-py) is found while nothing has
been written yet, so a failed command never leaves a half-generated project.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from moarch_py.project_files import refuse_paths_outside, write_project_text


class FileConflictError(Exception):
    """Raised when a planned file already exists and `--force` was not given."""

    def __init__(self, paths: list[str]) -> None:
        self.paths = paths
        listed = "\n  ".join(paths)
        super().__init__(f"These files already exist (use --force to overwrite):\n  {listed}")


@dataclass
class FilePlan:
    """Project-relative path → content, in the order the files were planned."""

    root: Path
    files: dict[str, str] = field(default_factory=dict)
    edits: set[str] = field(default_factory=set)
    """Paths planned as edits of an existing file (an anchor insert), never a conflict."""

    def add(self, relative_path: str, content: str) -> None:
        """Plans a new file: [content] at [relative_path] (forward slashes on every OS)."""
        self.files[relative_path] = content

    def edit(self, relative_path: str, content: str) -> None:
        """Plans the new [content] of a file that exists and is meant to change."""
        self.files[relative_path] = content
        self.edits.add(relative_path)

    def conflicts(self) -> list[str]:
        """Planned paths that already exist on disk with different content."""
        clashing = []
        for relative_path, content in self.files.items():
            if relative_path in self.edits:
                continue
            target = self.root / relative_path
            if target.exists() and not _has_text(target, content):
                clashing.append(relative_path)
        return clashing

    def write(self, *, force: bool = False) -> list[str]:
        """Writes every planned file and returns the paths written.

        Raises `FileConflictError` before writing anything if a file would be
        overwritten and [force] is false.
        """
        clashing = self.conflicts()
        if clashing and not force:
            raise FileConflictError(clashing)
        refuse_paths_outside(self.root, self.files)
        for relative_path, content in self.files.items():
            write_project_text(self.root, relative_path, content)
        return list(self.files)


def _has_text(path: Path, content: str) -> bool:
    try:
        return path.read_text(encoding="utf-8") == content
    except (UnicodeDecodeError, OSError):
        return False


class AnchorNotFoundError(Exception):
    """Raised when a file no longer has the `# moarch:<name>` line to insert at."""

    def __init__(self, relative_path: str, anchor: str, snippet: str) -> None:
        self.relative_path = relative_path
        self.anchor = anchor
        self.snippet = snippet
        super().__init__(
            f"'# moarch:{anchor}' is missing from {relative_path}. "
            f"Add this by hand where it belongs:\n\n{snippet}"
        )


def _anchor_markers(anchor: str) -> set[str]:
    """The lines that mark [anchor]: `#` in code and YAML, an HTML comment in Markdown."""
    # A `#` line in Markdown would be a heading, so Markdown uses a comment.
    return {f"# moarch:{anchor}", f"<!-- moarch:{anchor} -->"}


def anchor_line(anchor: str, relative_path: str) -> str:
    """The line that marks [anchor] in [relative_path], to paste back by hand."""
    if relative_path.endswith(".md"):
        return f"<!-- moarch:{anchor} -->"
    return f"# moarch:{anchor}"


def has_anchor(source: str, anchor: str) -> bool:
    """Whether [source] still has the line `insert_at_anchor` needs for [anchor]."""
    markers = _anchor_markers(anchor)
    return any(line.strip() in markers for line in source.splitlines())


def insert_before_line(source: str, line: str, snippet: str) -> str | None:
    """[source] with [snippet] on the line above [line], or None when [line] is not in it."""
    lines = source.splitlines(keepends=True)
    for index, existing in enumerate(lines):
        if existing.strip() == line:
            return "".join([*lines[:index], f"{snippet}\n", *lines[index:]])
    return None


def insert_at_anchor(source: str, anchor: str, snippet: str, *, relative_path: str) -> str:
    """Returns [source] with [snippet] inserted on the lines above `# moarch:<anchor>`.

    Markdown files mark the spot with `<!-- moarch:<anchor> -->` instead. The
    snippet takes the anchor's indentation, so an anchor inside a function
    body gets indented code. Inserting the same snippet twice is a no-op,
    which makes `create` safe to re-run.
    """
    markers = _anchor_markers(anchor)
    lines = source.splitlines(keepends=True)
    for index, line in enumerate(lines):
        if line.strip() not in markers:
            continue
        indent = line[: len(line) - len(line.lstrip())]
        snippet_lines = [f"{indent}{text}\n" if text else "\n" for text in snippet.splitlines()]
        already_there = "".join(snippet_lines) in "".join(lines[:index])
        if already_there:
            return source
        return "".join([*lines[:index], *snippet_lines, *lines[index:]])
    raise AnchorNotFoundError(relative_path, anchor, snippet)
