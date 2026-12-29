"""What `moarch-py doctor` checks in a project. Reads files only: fixes live in commands.py.

Each check returns findings that say what is wrong and what to do. A finding
with a `fix` is one `doctor --fix` can repair without a decision from the
owner; the rest are reported with the step to take by hand.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from moarch_py.catalog import CATALOG, INSERTS
from moarch_py.dependencies import dependencies_for
from moarch_py.file_plan import anchor_line, has_anchor
from moarch_py.manifest import ProjectManifest
from moarch_py.naming import APP_PACKAGE
from moarch_py.options import ProjectOptions
from moarch_py.project_files import read_project_text, read_project_toml
from moarch_py.pyproject_file import import_linter_toml
from moarch_py.scaffold import is_left_to_create


class FixKind(StrEnum):
    """A repair `doctor --fix` knows how to make."""

    RESTORE_FILE = "restore the file"
    COPY_ENV = "copy .env.example to .env"
    LOCK = "run uv lock"
    ADD_PACKAGES = "uv add"
    ADD_DEV_PACKAGES = "uv add --dev"


@dataclass(frozen=True)
class Finding:
    """One thing `doctor` found: what is wrong, and what to do about it."""

    problem: str
    advice: str
    fix: FixKind | None = None
    targets: tuple[str, ...] = ()
    """The paths or packages the fix acts on."""
    is_warning: bool = False
    """A warning is shown but does not fail the command."""


# The anchors `create module` needs in the two registries, and `create model`
# needs in each module's own files.
_REGISTRY_ANCHORS = (
    ("api/v1/router.py", "router-imports"),
    ("api/v1/router.py", "routers"),
    ("db/models.py", "models"),
)
_MODULE_ANCHORS = (
    ("models.py", "module-models"),
    ("schemas.py", "module-schemas"),
    ("repository.py", "module-repositories"),
    ("repository.py", "repository-imports"),
)
# Only a module made since 2.0.0 has these; a flat one has no crud/.
_CAPABILITY_ANCHORS = (
    ("crud/schemas.py", "module-schemas"),
    ("router.py", "capability-router-imports"),
    ("router.py", "capability-routers"),
)


def check_project(root: Path, manifest: ProjectManifest, options: ProjectOptions) -> list[Finding]:
    """Every file-based check, in the order the report shows them."""
    return [
        *check_layout(root, manifest),
        *check_deleted_files(root, manifest, options),
        *check_module_folders(root, manifest),
        *check_anchors(root, manifest, options),
        *check_env(root),
        *check_packages(root, options),
        *check_import_contract(root),
    ]


def check_layout(root: Path, manifest: ProjectManifest) -> list[Finding]:
    """A project still on the `src/<name>/` layout, which moarch-py no longer generates."""
    old_package = root / "src" / manifest.name
    if (root / APP_PACKAGE).is_dir() or not old_package.is_dir():
        return []
    return [
        Finding(
            problem=f"the code is in src/{manifest.name}/; moarch-py generates and updates app/",
            advice=f"move src/{manifest.name}/ to app/ and import `app` instead of "
            f"`{manifest.name}`; point pyproject.toml (hatch packages, import-linter "
            "root_packages), Alembic, Docker and CI at app; then run `moarch-py doctor` again",
        )
    ]


def check_deleted_files(
    root: Path, manifest: ProjectManifest, options: ProjectOptions
) -> list[Finding]:
    """Recorded files that are gone; a catalog file can be restored from its template.

    A file `create module` adds to is not restored: its template lacks the
    registrations `create` made (docs/adr/0009), so git is the way back.
    """
    catalog_paths = {spec.path for spec in CATALOG if spec.when(options)}
    missing = sorted(path for path in manifest.files if not (root / path).exists())
    restorable = tuple(
        path for path in missing if path in catalog_paths and not is_left_to_create(path)
    )
    findings = [
        Finding(
            problem=f"{path} was deleted",
            advice="`moarch-py doctor --fix` writes it again from its template",
            fix=FixKind.RESTORE_FILE,
            targets=(path,),
        )
        for path in restorable
    ]
    findings.extend(
        Finding(
            problem=f"{path} was deleted",
            advice=f"restore it from git (`git checkout -- {path}`) if it is still needed",
        )
        for path in missing
        if path not in restorable
    )
    return findings


def check_module_folders(root: Path, manifest: ProjectManifest) -> list[Finding]:
    """Modules the manifest lists whose folder is gone."""
    return [
        Finding(
            problem=f"module {module} is in .moarch-py.yaml but {APP_PACKAGE}/"
            f"modules/{module}/ does not exist",
            advice="restore the folder from git; `create model` cannot add to it until then",
        )
        for module in manifest.modules
        if not (root / f"{APP_PACKAGE}/modules/{module}").is_dir()
    ]


def _needed_anchors(
    root: Path, manifest: ProjectManifest, options: ProjectOptions
) -> set[tuple[str, str]]:
    """(path, anchor) pairs a later `create` command will insert at."""
    needed = {(f"{APP_PACKAGE}/{path}", anchor) for path, anchor in _REGISTRY_ANCHORS}
    for module in manifest.modules:
        module_dir = f"{APP_PACKAGE}/modules/{module}"
        needed |= {(f"{module_dir}/{path}", anchor) for path, anchor in _MODULE_ANCHORS}
        if (root / module_dir / "crud").is_dir():
            needed |= {(f"{module_dir}/{path}", anchor) for path, anchor in _CAPABILITY_ANCHORS}
    # A snippet whose option the project does not have yet goes in when a
    # `create` adds that option, so its anchor must still be there.
    needed |= {(insert.path, insert.anchor) for insert in INSERTS if not insert.when(options)}
    return {(path, anchor) for path, anchor in needed if (root / path).is_file()}


def check_anchors(root: Path, manifest: ProjectManifest, options: ProjectOptions) -> list[Finding]:
    """`# moarch:` lines that are gone from a file a later `create` adds to."""
    findings = []
    for path, anchor in sorted(_needed_anchors(root, manifest, options)):
        source = read_project_text(root / path)
        if has_anchor(source, anchor):
            continue
        findings.append(
            Finding(
                problem=f"{path} lost its `{anchor_line(anchor, path)}` line",
                advice=f"put `{anchor_line(anchor, path)}` back where `moarch-py create` "
                "should add its lines (the end of the block it belonged to)",
            )
        )
    return findings


def check_env(root: Path) -> list[Finding]:
    """A missing `.env`, which a fresh clone never has since it is not committed."""
    if (root / ".env").exists() or not (root / ".env.example").exists():
        return []
    return [
        Finding(
            problem=".env is missing",
            advice="`moarch-py doctor --fix` copies .env.example; then fill in your values",
            fix=FixKind.COPY_ENV,
        )
    ]


# `fastapi[standard]>=0.120` → `fastapi`: the distribution name a requirement starts with.
_REQUIREMENT_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def _distribution_name(requirement: str) -> str:
    """A requirement's name, normalised as PyPI does (`Pydantic_Settings` → `pydantic-settings`)."""
    match = _REQUIREMENT_NAME.match(requirement)
    name = match.group(1) if match else requirement
    return re.sub(r"[-_.]+", "-", name).lower()


def _declared_packages(root: Path) -> tuple[set[str], set[str]]:
    """The runtime and dev package names in the project's pyproject.toml."""
    path = root / "pyproject.toml"
    if not path.exists():
        return set(), set()
    document = read_project_toml(path).unwrap()
    runtime = document.get("project", {}).get("dependencies", [])
    development = document.get("dependency-groups", {}).get("dev", [])
    return (
        {_distribution_name(str(item)) for item in runtime},
        {_distribution_name(str(item)) for item in development if isinstance(item, str)},
    )


def check_packages(root: Path, options: ProjectOptions) -> list[Finding]:
    """Packages the project's options need that pyproject.toml does not list."""
    declared_runtime, declared_development = _declared_packages(root)
    needed = dependencies_for(options)
    missing_runtime = tuple(
        package for package in needed.runtime if _distribution_name(package) not in declared_runtime
    )
    missing_development = tuple(
        package
        for package in needed.development
        if _distribution_name(package) not in declared_development
    )
    findings = []
    if missing_runtime:
        findings.append(
            Finding(
                problem=f"pyproject.toml is missing {', '.join(missing_runtime)}",
                advice="`moarch-py doctor --fix` adds them with uv",
                fix=FixKind.ADD_PACKAGES,
                targets=missing_runtime,
            )
        )
    if missing_development:
        findings.append(
            Finding(
                problem=f"pyproject.toml is missing the dev packages "
                f"{', '.join(missing_development)}",
                advice="`moarch-py doctor --fix` adds them with uv",
                fix=FixKind.ADD_DEV_PACKAGES,
                targets=missing_development,
            )
        )
    return findings


def _has_module_contract(document: dict[str, object], package: str) -> bool:
    """Whether [document] keeps the import-linter contract over `<package>.modules.*`."""
    tool = document.get("tool")
    linter = tool.get("importlinter") if isinstance(tool, dict) else None
    contracts = linter.get("contracts") if isinstance(linter, dict) else None
    if not isinstance(contracts, list):
        return False
    return any(
        isinstance(contract, dict)
        and contract.get("type") == "independence"
        and f"{package}.modules.*" in contract.get("modules", [])
        for contract in contracts
    )


def check_import_contract(root: Path) -> list[Finding]:
    """The import-linter contract that keeps modules talking only through public.py."""
    path = root / "pyproject.toml"
    if not path.exists():
        return [
            Finding(
                problem="pyproject.toml is missing",
                advice="restore it from git; nothing else can be checked without it",
            )
        ]
    document = read_project_toml(path).unwrap()
    if _has_module_contract(document, APP_PACKAGE):
        return []
    return [
        Finding(
            problem="pyproject.toml lost the import-linter contract between modules",
            advice="add this back, so `uv run lint-imports` checks the boundaries again:\n\n"
            + import_linter_toml(APP_PACKAGE),
        )
    ]
