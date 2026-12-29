"""`.moarch-py.yaml`: the record moarch-py leaves in a project of what it generated.

It answers the one question a scaffolder otherwise cannot: is a generated file
still the one moarch-py wrote, or has someone edited it? `moarch-py update` compares
the hash recorded here with the file on disk and refreshes only untouched
files. The format matches the Flutter moarch's `.moarch.yaml`, so both tools read
the same way. Nothing here is needed for the project to run.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import yaml

from moarch_py import __version__
from moarch_py.project_files import read_project_text, write_project_text

MANIFEST_FILE = ".moarch-py.yaml"


def hash_content(content: str) -> str:
    """A stable hash of a file's text, blind to CRLF versus LF.

    Normalising line endings means a Windows checkout of an untouched file
    (git may convert it to CRLF) is not mistaken for an edit.
    """
    normalised = content.replace("\r\n", "\n")
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()[:16]


class ManifestFormatError(ValueError):
    """Raised when `.moarch-py.yaml` is YAML but not shaped like a manifest."""


@dataclass
class ProjectManifest:
    """The parsed `.moarch-py.yaml`."""

    version: str
    """The moarch-py version that last wrote the manifest."""

    generated_with: str
    """The moarch-py version `init` ran with; never restamped by later commands."""

    generated_at: str
    """When the manifest was last written, ISO 8601 in UTC."""

    name: str
    """The project's name in snake case (`my_api`); its other forms derive from it."""

    database: str
    broker: str = "none"
    """The task broker (`none`, `rabbitmq`, `redis`); `none` before 0.3.0 and without a worker."""

    pagination: str = "offset"
    """How `create module` paginates a list (`offset`, `cursor`); `offset` before 0.6.0."""

    stack: list[str] = field(default_factory=list)
    """The checklist options the project has: those `init` was given, then each `create` added."""

    modules: list[str] = field(default_factory=list)
    """Every module made by `moarch-py create module`, in creation order."""

    files: dict[str, str] = field(default_factory=dict)
    """Project-relative path → `hash_content` of the file as moarch-py wrote it."""

    @classmethod
    def new(
        cls, *, name: str, database: str, broker: str, pagination: str, stack: list[str]
    ) -> ProjectManifest:
        """A manifest for a project `init` is generating now."""
        return cls(
            version=__version__,
            generated_with=__version__,
            generated_at=_now(),
            name=name,
            database=database,
            broker=broker,
            pagination=pagination,
            stack=stack,
        )

    @classmethod
    def load(cls, project_root: Path) -> ProjectManifest | None:
        """Reads the manifest, or returns None for a project moarch-py did not make."""
        path = project_root / MANIFEST_FILE
        if not path.exists():
            return None
        data = yaml.safe_load(read_project_text(path))
        if not isinstance(data, dict):
            raise ManifestFormatError("it holds no settings")
        return cls(
            version=str(data.get("version", "")),
            generated_with=str(data.get("generated_with", data.get("version", ""))),
            generated_at=str(data.get("generated_at", "")),
            # Before 1.0.0 the key was `package`, the import name under src/.
            name=str(data.get("name", data.get("package", ""))),
            database=str(data.get("database", "")),
            broker=str(data.get("broker", "none")),
            pagination=str(data.get("pagination", "offset")),
            stack=_text_list(data, "stack"),
            # 0.1.0 called them features; reading that key keeps those projects working.
            modules=_text_list(data, "modules" if "modules" in data else "features"),
            files=_text_mapping(data, "files"),
        )

    def is_written_by_newer(self) -> bool:
        """Whether a newer moarch-py than this one last wrote the project."""
        return _version_parts(self.version) > _version_parts(__version__)

    def save(self, project_root: Path) -> None:
        """Writes `.moarch-py.yaml` into the project."""
        write_project_text(project_root, MANIFEST_FILE, self.render())

    def record(self, files: dict[str, str]) -> None:
        """Remembers the hash of each file a command just wrote."""
        for relative_path, content in files.items():
            self.files[relative_path] = hash_content(content)

    def render(self) -> str:
        """The manifest as YAML, restamped with this moarch-py version."""
        self.version = __version__
        self.generated_at = _now()
        header = (
            "# Written by moarch-py — https://pypi.org/project/moarch-py/\n"
            "# Lets `moarch-py update` tell untouched generated files from edited ones.\n"
            "# Do not edit by hand.\n"
        )
        body = yaml.safe_dump(
            {
                "version": self.version,
                "generated_with": self.generated_with,
                "generated_at": self.generated_at,
                "name": self.name,
                "database": self.database,
                "broker": self.broker,
                "pagination": self.pagination,
                "stack": self.stack,
                "modules": self.modules,
                "files": dict(sorted(self.files.items())),
            },
            sort_keys=False,
        )
        return header + body


def _text_list(data: dict[str, object], key: str) -> list[str]:
    value = data.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ManifestFormatError(f"`{key}` is not a list of names")
    return list(value)


def _text_mapping(data: dict[str, object], key: str) -> dict[str, str]:
    value = data.get(key, {})
    if not isinstance(value, dict):
        raise ManifestFormatError(f"`{key}` is not a mapping")
    # An all-digit hash may have been written without quotes by hand.
    return {str(path): str(recorded_hash) for path, recorded_hash in value.items()}


def _version_parts(version: str) -> tuple[int, ...]:
    """`0.5.0` → (0, 5, 0), for comparing moarch-py versions."""
    return tuple(int(part) for part in re.findall(r"\d+", version)[:3])


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()
