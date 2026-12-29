"""Builds the generated project's `pyproject.toml`, keeping anything already in it.

`moarch-py init` inside an existing `uv init` project must not lose what is
there, so the file is edited with tomlkit (which keeps comments and order)
rather than rendered from a template.
"""

from __future__ import annotations

from pathlib import Path

import tomlkit
from tomlkit.items import Table

from moarch_py.naming import APP_PACKAGE
from moarch_py.options import ProjectOptions
from moarch_py.project_files import parse_project_toml, read_project_toml


def _table(document: tomlkit.TOMLDocument | Table, key: str) -> Table:
    """The table at [key], created if missing."""
    if key not in document:
        document[key] = tomlkit.table()
    table = document[key]
    assert isinstance(table, Table)
    return table


def build_pyproject(
    existing: str | None,
    options: ProjectOptions,
    *,
    python_version: str,
    unpinned_dependencies: tuple[list[str], list[str]] | None = None,
) -> str:
    """Returns the project's `pyproject.toml` text.

    [existing] is the current file, if any. [unpinned_dependencies] (runtime,
    dev) is written only when `uv add` will not run (`--no-install`), so the
    file still lists what the project needs.
    """
    document = (
        parse_project_toml(existing, Path("pyproject.toml")) if existing else tomlkit.document()
    )

    project = _table(document, "project")
    project.setdefault("name", options.name.distribution)
    project.setdefault("version", "0.1.0")
    project.setdefault("description", f"{options.name.title}: a FastAPI service.")
    project.setdefault("readme", "README.md")
    project["requires-python"] = f">={python_version}"
    if unpinned_dependencies:
        runtime, development = unpinned_dependencies
        _add_requirements(project, "dependencies", runtime)
        _add_requirements(_table(document, "dependency-groups"), "dev", development)
    else:
        project.setdefault("dependencies", [])

    # A built package (not a loose script) so `app` imports the same way in
    # the app, the tests, Alembic and the Docker image.
    build_system = tomlkit.table()
    build_system["requires"] = ["hatchling"]
    build_system["build-backend"] = "hatchling.build"
    document["build-system"] = build_system

    tool = _table(document, "tool")
    _drop_uv_script_mode(tool)
    tool["hatch"] = _hatch_config()
    tool["ruff"] = _ruff_config(python_version)
    tool["mypy"] = _mypy_config(python_version)
    pytest_table = _table(tool, "pytest")
    pytest_table["ini_options"] = _pytest_config()
    tool["importlinter"] = _import_linter_config(APP_PACKAGE)
    return tomlkit.dumps(document)


def _add_requirements(table: Table, key: str, requirements: list[str]) -> None:
    """Appends [requirements] to the list at [key], keeping what the project already lists."""
    listed = table.setdefault(key, [])
    listed.extend([item for item in requirements if item not in listed])


# Build backends `uv init` writes; the project's owner did not choose them.
_DEFAULT_BUILD_BACKENDS = ("hatchling.build", "uv_build")


def replaced_settings(existing: str, generated: str) -> list[str]:
    """The settings tables of [existing] that [generated] would overwrite with other values."""
    path = Path("pyproject.toml")
    before = parse_project_toml(existing, path).unwrap()
    after = parse_project_toml(generated, path).unwrap()
    tools_before, tools_after = before.get("tool", {}), after["tool"]
    replaced = [
        f"[tool.{name}]"
        for name in ("hatch", "ruff", "mypy", "importlinter")
        if name in tools_before and tools_before[name] != tools_after[name]
    ]
    pytest_before = tools_before.get("pytest", {}).get("ini_options")
    if pytest_before is not None and pytest_before != tools_after["pytest"]["ini_options"]:
        replaced.append("[tool.pytest.ini_options]")
    backend = before.get("build-system", {}).get("build-backend")
    if backend is not None and backend not in _DEFAULT_BUILD_BACKENDS:
        replaced.append("[build-system]")
    return replaced


def _drop_uv_script_mode(tool: Table) -> None:
    """Drops `uv init`'s `[tool.uv] package = false`: with it, `app` never imports."""
    uv_settings = tool.get("uv")
    if not isinstance(uv_settings, Table) or uv_settings.get("package") is not False:
        return
    del uv_settings["package"]
    if not uv_settings:
        del tool["uv"]


def _hatch_config() -> Table:
    """Names `app` as the wheel's package: hatchling would look for one named after the project."""
    wheel = tomlkit.table()
    wheel["packages"] = [APP_PACKAGE]
    targets = tomlkit.table(is_super_table=True)
    targets["wheel"] = wheel
    build = tomlkit.table(is_super_table=True)
    build["targets"] = targets
    hatch = tomlkit.table(is_super_table=True)
    hatch["build"] = build
    return hatch


def _ruff_config(python_version: str) -> Table:
    ruff = tomlkit.table()
    ruff["target-version"] = "py" + python_version.replace(".", "")
    ruff["line-length"] = 100
    lint = tomlkit.table()
    # E/F: errors; I: import order; B: likely bugs; UP: modern syntax;
    # SIM: simpler code; N: PEP 8 names; ASYNC: blocking calls in async code;
    # RUF: ruff's own checks; ANN: every function annotated, and ANN401 bans
    # `Any` (mypy strict catches a missing annotation too, but only in CI —
    # ruff flags it in the editor as it is typed); PGH: no blanket type-ignore
    # or noqa comment without the code it silences.
    lint["select"] = ["E", "F", "I", "B", "UP", "SIM", "N", "ASYNC", "RUF", "ANN", "PGH"]
    ruff["lint"] = lint
    return ruff


def _mypy_config(python_version: str) -> Table:
    mypy = tomlkit.table()
    mypy["python_version"] = python_version
    mypy["strict"] = True
    mypy["plugins"] = ["pydantic.mypy"]
    return mypy


def _pytest_config() -> Table:
    ini_options = tomlkit.table()
    ini_options["testpaths"] = ["tests"]
    # auto: every `async def test_` runs on the event loop, no decorator needed.
    ini_options["asyncio_mode"] = "auto"
    ini_options["asyncio_default_fixture_loop_scope"] = "function"
    # importlib: two modules may both have a `test_service.py` without a clash.
    ini_options["addopts"] = "--import-mode=importlib"
    return ini_options


def _import_linter_config(package: str) -> Table:
    """The contract that makes `modules/` a modular monolith: `uv run lint-imports` checks it.

    Each package under `modules/` is independent of the others: an import from
    one into another breaks the contract, directly or through a chain of
    imports, unless its target is that module's `public.py`. The wildcards
    cover every module, so `create module` never has to edit this table.
    """
    modules = f"{package}.modules"
    contract = tomlkit.table()
    contract["name"] = "Modules talk to each other only through public.py"
    contract["type"] = "independence"
    contract["modules"] = [f"{modules}.*"]
    # `**` (any depth) on the left: import-linter rejects `*` followed by `**`.
    contract["ignored_imports"] = [f"{modules}.** -> {modules}.*.public"]
    # A project with no module, or none that uses another yet, matches nothing
    # here; that is fine, not a configuration error (import-linter's default).
    contract["unmatched_ignored_imports_alerting"] = "none"
    contracts = tomlkit.aot()
    contracts.append(contract)

    import_linter = tomlkit.table()
    import_linter["root_packages"] = [package]
    import_linter["contracts"] = contracts
    return import_linter


def import_linter_toml(package: str) -> str:
    """The `[tool.importlinter]` table `init` writes, as TOML to paste back by hand."""
    document = tomlkit.document()
    tool = tomlkit.table(is_super_table=True)
    tool["importlinter"] = _import_linter_config(package)
    document["tool"] = tool
    return tomlkit.dumps(document).strip() + "\n"


def read_project_name(project_root: Path) -> str | None:
    """The `[project] name` of an existing pyproject.toml, or None."""
    return _read_project_field(project_root, "name")


def read_project_version(project_root: Path) -> str | None:
    """The `[project] version` of an existing pyproject.toml, or None."""
    return _read_project_field(project_root, "version")


def _read_project_field(project_root: Path, field: str) -> str | None:
    """One `[project]` value of the pyproject.toml in [project_root], or None."""
    path = project_root / "pyproject.toml"
    if not path.exists():
        return None
    document = read_project_toml(path)
    project = document.get("project")
    if project is None or field not in project:
        return None
    return str(project[field])
