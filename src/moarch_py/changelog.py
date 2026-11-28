"""The `CHANGELOG.md` entry `moarch-py release bump --changelog` adds."""

from __future__ import annotations

from datetime import date

CHANGELOG_TITLE = "# Changelog"


def entry_heading(version: str, day: date) -> str:
    """`## 1.2.0 — 28/11/2026`: the heading of one release's entry, day first."""
    return f"## {version} — {day:%d/%m/%Y}"


def add_entry(changelog: str | None, version: str, day: date) -> str:
    """[changelog] with a new, empty entry for [version] at the top, newest first.

    A missing changelog starts with its title. A version that already has an
    entry is left as it is, so running the command twice adds nothing twice.
    """
    text = changelog if changelog is not None else f"{CHANGELOG_TITLE}\n"
    if any(line.startswith(f"## {version} ") for line in text.splitlines()):
        return text
    lines = text.splitlines(keepends=True)
    has_title = bool(lines) and lines[0].startswith("# ")
    # The entry goes right under the title, or first in a file that has none.
    head, rest = (lines[:1], lines[1:]) if has_title else ([], lines)
    while rest and not rest[0].strip():
        rest = rest[1:]
    if head and not head[0].endswith("\n"):
        head = [head[0] + "\n"]
    entry = f"{entry_heading(version, day)}\n\n- \n"
    separator = ["\n"] if rest else []
    return "".join([*head, *(["\n"] if head else []), entry, *separator, *rest])
