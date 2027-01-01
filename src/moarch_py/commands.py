"""What each command does, step by step, including disk, uv, ruff and output."""

from __future__ import annotations

import difflib
import shutil
import sys
import tempfile
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path

from rich.markup import escape

from moarch_py import __version__
from moarch_py.catalog import CATALOG, ScaffoldSpec
from moarch_py.changelog import add_entry
from moarch_py.dependencies import dependencies_for
from moarch_py.doctor import Finding, FixKind, check_project
from moarch_py.file_plan import FileConflictError, FilePlan
from moarch_py.manifest import MANIFEST_FILE, ProjectManifest, hash_content
from moarch_py.naming import APP_PACKAGE, CapabilityName, ModelName, ModuleName, ProjectName
from moarch_py.options import (
    OPTIONS_BY_KEY,
    Broker,
    Database,
    OptionsError,
    Pagination,
    ProjectOptions,
    default_keys,
    resolve_needs,
)
from moarch_py.presets import PRESETS_BY_SLUG, InitPreset
from moarch_py.project_files import (
    ProjectFileError,
    read_project_text,
    refuse_paths_outside,
    write_project_text,
)
from moarch_py.pyproject_file import (
    build_pyproject,
    read_project_name,
    read_project_version,
    replaced_settings,
)
from moarch_py.refresh import FileCheck, FileStatus, classify, files_to_write
from moarch_py.scaffold import (
    IDEMPOTENCY_SLUGS,
    PYTHON_VERSION,
    WrittenByNewerError,
    cannot_name_idempotent_callers,
    has_outdated_users,
    is_left_to_create,
    is_module_file,
    is_users_file,
    load_manifest,
    load_writable_manifest,
    options_from_manifest,
    plan_capability,
    plan_model,
    plan_module,
    plan_options,
    plan_project,
    render_catalog,
    requires_sign_in,
)
from moarch_py.terminal import FAILED, OK, WARNING, console
from moarch_py.uv_runner import CommandFailedError, find_tool, run, uv_version
from moarch_py.wizard import ask_checklists, ask_database, ask_pagination, ask_preset

# `python -m ruff`, not the `.venv/Scripts/ruff.exe` launcher: antivirus
# heuristics (AVG/Avast Auto-Sandbox) treat every new launcher in a fresh venv
# as an unknown program and sandbox it, which can freeze a Windows machine.
# python.exe is a known, signed binary, so running tools through it is not flagged.
RUFF = ["uv", "run", "python", "-m", "ruff"]


class UsageError(Exception):
    """A problem with how the command was called; shown without a traceback."""


@dataclass(frozen=True)
class InitRequest:
    """Everything `moarch-py init` was called with."""

    name: str | None
    take_defaults: bool
    database: Database | None
    dry_run: bool
    force: bool
    install: bool
    preset: str | None = None
    broker: Broker | None = None
    pagination: Pagination | None = None


def resolve_project_root(name: str | None) -> tuple[Path, ProjectName]:
    """Where the project goes and what it is called.

    With a name, a new folder of that name. Without one, the current folder,
    named by its existing pyproject.toml (after `uv init`) or by the folder.
    """
    if name:
        project_name = ProjectName.parse(name)
        root = Path.cwd() / project_name.distribution
        if root.exists() and any(root.iterdir()):
            raise UsageError(
                f"{root} already exists and is not empty. Run `moarch-py init` inside it "
                "to scaffold it in place, or pick another name."
            )
        return root, project_name
    root = Path.cwd()
    if (root / MANIFEST_FILE).exists():
        raise UsageError(f"{root} is already a moarch-py project ({MANIFEST_FILE} exists).")
    if root in (Path.home(), Path(root.anchor)):
        raise UsageError(
            f"{root} is not a project folder. Name the project to give it one: "
            "moarch-py init <name>"
        )
    existing_name = read_project_name(root)
    return root, ProjectName.parse(existing_name or root.name)


def _find_preset(slug: str | None) -> InitPreset | None:
    if slug is None:
        return None
    if slug not in PRESETS_BY_SLUG:
        raise UsageError(f"No preset '{slug}'. Choose one of: {', '.join(PRESETS_BY_SLUG)}.")
    return PRESETS_BY_SLUG[slug]


def collect_options(project_name: ProjectName, request: InitRequest) -> ProjectOptions:
    """The answers: from flags with `--all` or a preset off a terminal, otherwise the wizard."""
    if request.take_defaults and request.preset:
        raise UsageError("--all and --preset cannot be combined: a preset is its own defaults.")
    preset = _find_preset(request.preset)
    database = request.database or (Database.POSTGRES if not sys.stdin.isatty() else None)
    try:
        if request.take_defaults:
            return ProjectOptions.from_checklist(
                project_name,
                request.database or Database.POSTGRES,
                default_keys(),
                broker=request.broker or Broker.NONE,
            )
        if preset is not None and not sys.stdin.isatty():
            return ProjectOptions.from_checklist(
                project_name,
                database or Database.POSTGRES,
                preset.ticked,
                broker=request.broker or preset.broker,
            )
        if not sys.stdin.isatty():
            raise UsageError("No terminal to ask questions in. Pass --all or --preset <slug>.")
        preset = preset or ask_preset()
        database = request.database or ask_database()
        ticked, broker = ask_checklists(preset, request.broker)
        return ProjectOptions.from_checklist(project_name, database, ticked, broker=broker)
    except OptionsError as error:
        raise UsageError(str(error)) from error


def collect_pagination(request: InitRequest) -> Pagination:
    """How modules paginate: from `--pagination`, else asked, else offset without a terminal."""
    if request.pagination is not None:
        return request.pagination
    if request.take_defaults or request.preset or not sys.stdin.isatty():
        return Pagination.OFFSET
    return ask_pagination()


def run_init(request: InitRequest) -> None:
    """`moarch-py init`: plans every file, writes them, installs, formats, records."""
    root, project_name = resolve_project_root(request.name)
    options = collect_options(project_name, request)
    detected_uv = uv_version()
    if request.install and detected_uv is None:
        raise UsageError(
            "uv is not installed: https://docs.astral.sh/uv/getting-started/installation/ "
            "(or pass --no-install to only write the files)."
        )

    pagination = collect_pagination(request)
    plan, manifest = plan_project(root, options, uv_version=detected_uv, pagination=pagination)
    dependencies = dependencies_for(options)
    pyproject_path = root / "pyproject.toml"
    existing_pyproject = read_project_text(pyproject_path) if pyproject_path.exists() else None
    pyproject = build_pyproject(
        existing_pyproject,
        options,
        python_version=PYTHON_VERSION,
        # Without `uv add`, list the names so the file still says what to install.
        unpinned_dependencies=None
        if request.install
        else (dependencies.runtime, dependencies.development),
    )
    plan.edit("pyproject.toml", pyproject)
    replaced = replaced_settings(existing_pyproject, pyproject) if existing_pyproject else []
    if replaced and not request.force:
        raise UsageError(
            f"pyproject.toml already has its own {', '.join(replaced)}, which init would "
            "replace. Remove them, or use --force to take moarch-py's."
        )
    if not (root / ".env").exists():
        plan.add(".env", plan.files[".env.example"])

    if request.dry_run:
        _print_plan(plan, title=f"Would create {project_name.distribution} in {root}")
        _refuse_conflicts(plan, force=request.force)
        console.print(f"Runtime packages: {escape(', '.join(dependencies.runtime))}")
        console.print(f"Dev packages:     {escape(', '.join(dependencies.development))}")
        return

    if request.force:
        _refuse_uncommitted(root, plan.conflicts() + (["pyproject.toml"] if replaced else []))
    root.mkdir(parents=True, exist_ok=True)
    plan.write(force=request.force)
    console.print(f"{OK} Wrote {len(plan.files)} files in {escape(str(root))}")

    # Before `uv add`, which can fail and stop the command: the files are
    # written, so the project must already be one `doctor` and `update` can read.
    _record_written_files(root, manifest)
    if request.install:
        _install(root, dependencies.runtime, dependencies.development)
    _init_git(root)

    # Again after ruff has reflowed the files, so `moarch-py update` does not
    # mistake that reflow for a user's edit.
    _record_written_files(root, manifest)
    _print_next_steps(root, options, installed=request.install, named=request.name is not None)


def _record_written_files(root: Path, manifest: ProjectManifest) -> None:
    """Writes the manifest with the hash of each generated file as it is on disk now."""
    on_disk = {path: read_project_text(root / path) for path in manifest.files}
    manifest.record(on_disk)
    manifest.save(root)


def _install(root: Path, runtime: list[str], development: list[str]) -> None:
    """Adds the packages with uv (newest compatible versions), then formats the code."""
    try:
        with console.status("Resolving and installing packages with uv..."):
            run(["uv", "add", *runtime], cwd=root)
            run(["uv", "add", "--dev", *development], cwd=root)
        console.print(f"{OK} Installed packages, wrote uv.lock")
        # Templates are readable at any line length; ruff makes them match
        # the project's own style, so `ruff format --check` passes from day one.
        run([*RUFF, "format", "."], cwd=root)
        run([*RUFF, "check", "--fix", "--quiet", "."], cwd=root)
        console.print(f"{OK} Formatted with ruff")
    except CommandFailedError as error:
        console.print(f"{FAILED} {escape(str(error))}")
        console.print(
            "The files are written. Fix the problem above, then run in the project:\n"
            + escape(f"  uv add {' '.join(runtime)}\n  uv add --dev {' '.join(development)}")
        )
        raise SystemExit(1) from error


def _init_git(root: Path) -> None:
    """Starts a git repository unless the folder is already inside one."""
    if find_tool("git") is None:
        return
    try:
        run(["git", "rev-parse", "--is-inside-work-tree"], cwd=root)
    except CommandFailedError:
        run(["git", "init", "--quiet"], cwd=root)
        console.print(f"{OK} Started a git repository")


def _print_plan(plan: FilePlan, *, title: str) -> None:
    """Lists each file: `+` is new, `~` changes one that exists, `!` would replace yours."""
    conflicts = set(plan.conflicts())
    console.print(f"[bold]{escape(title)}[/]")
    for path in sorted(plan.files):
        if path in conflicts:
            marker = "!"
        else:
            marker = "~" if path in plan.edits and (plan.root / path).exists() else "+"
        console.print(f"  {marker} {path}")


def _refuse_conflicts(plan: FilePlan, *, force: bool) -> None:
    """Fails a dry run where the real run would fail."""
    conflicts = plan.conflicts()
    if conflicts and not force:
        raise FileConflictError(conflicts)


def _refuse_uncommitted(root: Path, paths: list[str]) -> None:
    """Stops `--force` from replacing work git cannot give back; no check outside a repository."""
    existing = [path for path in paths if (root / path).exists()]
    if not existing or find_tool("git") is None:
        return
    try:
        run(["git", "rev-parse", "--is-inside-work-tree"], cwd=root)
    except CommandFailedError:
        return
    uncommitted = run(
        ["git", "status", "--porcelain", "--untracked-files=all", "--", *existing], cwd=root
    )
    if uncommitted:
        raise UsageError(
            "--force would replace files with changes that are not committed. Commit or stash "
            f"them first, so git can bring them back:\n{uncommitted}"
        )


def _print_next_steps(root: Path, options: ProjectOptions, *, installed: bool, named: bool) -> None:
    steps = []
    if named:
        steps.append(f"cd {root.name}")
    if not installed:
        steps.append("uv sync")
    if options.migrations and options.database.runs_in_container:
        steps.append("docker compose up -d db        # or point DATABASE_URL in .env at yours")
    if options.migrations:
        steps.append("uv run alembic upgrade head")
    steps.append(f"uv run fastapi dev {APP_PACKAGE}/main.py")
    steps.append("moarch-py create module orders    # your first module")
    console.print("\n[bold]Next:[/]")
    for step in steps:
        console.print(f"  {step}")


@dataclass(frozen=True)
class CreateModuleRequest:
    """Everything `moarch-py create module` was called with."""

    name: str
    project_root: Path
    dry_run: bool
    force: bool
    pagination: Pagination | None = None
    is_public: bool = False


def run_create_module(request: CreateModuleRequest) -> None:
    """`moarch-py create module <name>`: the module, its crud capability and tests, registered."""
    root = request.project_root.resolve()
    manifest = load_writable_manifest(root)
    names = ModuleName.of_existing(request.name)
    # Made before a name was refused, it can still be regenerated.
    module = names if names.package in manifest.modules else ModuleName.parse(request.name)
    _refuse_option_module(manifest, module)
    if module.package in manifest.modules and not request.force:
        raise UsageError(f"Module '{module.package}' already exists (--force to regenerate it).")

    plan = plan_module(root, manifest, module, request.pagination, is_public=request.is_public)
    if request.dry_run:
        _print_plan(plan, title=f"Would create module {module.package}")
        _refuse_conflicts(plan, force=request.force)
        return
    if request.force:
        _refuse_uncommitted(root, plan.conflicts())
    if module.package not in manifest.modules:
        manifest.modules.append(module.package)
    _write_and_record(root, manifest, plan, force=request.force)

    console.print(f"{OK} Created module [bold]{module.package}[/] ({len(plan.files)} files)")
    console.print(f"  route: /api/v1/{module.url_path}   model: {module.model_class}")
    module_dir = f"{APP_PACKAGE}/modules/{module.package}"
    console.print(f"  other modules import only {module_dir}/public.py")
    if requires_sign_in(manifest, is_public=request.is_public):
        console.print(
            "  endpoints need a signed-in caller, and any user can change any row: "
            "filter by user.id if rows belong to someone"
        )
    console.print("\n[bold]Next:[/]")
    console.print(f"  edit the columns in {module_dir}/models.py")
    if "migrations" in manifest.stack:
        console.print(f'  uv run alembic revision --autogenerate -m "create {module.table}"')
        console.print("  uv run alembic upgrade head")
    console.print("  uv run pytest")
    console.print("  uv run lint-imports              # modules talk only through public.py")
    console.print(
        f"  moarch-py create capability {module.package} <name>    # when it does more than crud"
    )


def _refuse_option_module(manifest: ProjectManifest, module: ModuleName) -> None:
    """Protects a module an option wrote (`users` from auth), which `--force` would replace."""
    folder = f"{APP_PACKAGE}/modules/{module.package}/"
    is_recorded = any(path.startswith(folder) for path in manifest.files)
    if is_recorded and module.package not in manifest.modules:
        raise UsageError(
            f"Module '{module.package}' belongs to an option this project has (see "
            f"{folder}). Pick another name, or add to it: "
            f"moarch-py create model {module.package} <name>"
        )


def _format_if_possible(root: Path, paths: list[str]) -> None:
    """Formats [paths] with the project's ruff when its environment exists."""
    # ruff formats Python only; handed a Markdown or YAML path it fails, and
    # the import sorting after it would never run.
    paths = [path for path in paths if path.endswith(".py")]
    if not paths or not (root / ".venv").exists():
        return
    try:
        run([*RUFF, "format", *paths], cwd=root)
        run([*RUFF, "check", "--fix", "--quiet", *paths], cwd=root)
    except CommandFailedError as error:
        console.print(f"{WARNING} Could not format the new files: {escape(str(error))}")


def _write_and_record(
    root: Path, manifest: ProjectManifest, plan: FilePlan, *, force: bool
) -> None:
    """Writes [plan], formats it, and records the hashes in `.moarch-py.yaml`."""
    # Decided before writing: an anchor file still exactly as moarch-py left it
    # stays "untouched" after this edit; one the user changed stays "edited".
    untouched_edits = {
        path
        for path in plan.edits
        if manifest.files.get(path) == hash_content(read_project_text(root / path))
    }
    plan.write(force=force)
    _format_if_possible(root, list(plan.files))

    recorded = [path for path in plan.files if path not in plan.edits or path in untouched_edits]
    manifest.record({path: read_project_text(root / path) for path in recorded})
    manifest.save(root)


@dataclass(frozen=True)
class CreateModelRequest:
    """Everything `moarch-py create model` was called with."""

    module: str
    name: str
    project_root: Path
    dry_run: bool


def run_create_model(request: CreateModelRequest) -> None:
    """`moarch-py create model <module> <name>`: a second model inside an existing module."""
    root = request.project_root.resolve()
    manifest = load_writable_manifest(root)
    module_package = ModuleName.of_existing(request.module).package
    model = ModelName.parse(request.name)

    plan = plan_model(root, manifest, module_package, model)
    if request.dry_run:
        _print_plan(plan, title=f"Would add {model.model_class} to module {module_package}")
        _refuse_conflicts(plan, force=False)
        return
    # Every file but the new test is an anchor edit, so there is nothing to force.
    _write_and_record(root, manifest, plan, force=False)

    module_dir = f"{APP_PACKAGE}/modules/{module_package}"
    console.print(
        f"{OK} Added [bold]{model.model_class}[/] to module {module_package} "
        f"(table {model.table}): model, schemas, repository and a test"
    )
    console.print("\n[bold]Next:[/]")
    console.print(f"  edit the columns in {module_dir}/models.py")
    console.print('  link it to its parent with a ForeignKey("<table>.id") column there')
    console.print(f"  use {model.model_class}Repository from a service of the module")
    if "migrations" in manifest.stack:
        console.print(f'  uv run alembic revision --autogenerate -m "create {model.table}"')
        console.print("  uv run alembic upgrade head")
    console.print("  uv run pytest")


@dataclass(frozen=True)
class CreateCapabilityRequest:
    """Everything `moarch-py create capability` was called with."""

    module: str
    name: str
    project_root: Path
    dry_run: bool
    is_public: bool = False


def run_create_capability(request: CreateCapabilityRequest) -> None:
    """`moarch-py create capability <module> <name>`: a folder for one thing the module does."""
    root = request.project_root.resolve()
    manifest = load_writable_manifest(root)
    module = ModuleName.of_existing(request.module)
    capability = CapabilityName.parse(request.name)

    plan = plan_capability(root, manifest, module, capability, is_public=request.is_public)
    if request.dry_run:
        _print_plan(plan, title=f"Would add {capability.package} to module {module.package}")
        _refuse_conflicts(plan, force=False)
        return
    _write_and_record(root, manifest, plan, force=False)

    folder = f"{APP_PACKAGE}/modules/{module.package}/{capability.package}"
    console.print(f"{OK} Added [bold]{capability.package}[/] to module {module.package}")
    console.print(f"  route: /api/v1/{module.url_path}/{capability.url_path}")
    console.print("\n[bold]Next:[/]")
    console.print(f"  replace the example in {folder}/service.py, schemas.py and router.py")
    console.print(f"  moarch-py create model {module.package} <name>    # if it needs a table")
    console.print("  uv run pytest")


# What `create security|realtime|service|observability <name>` accepts, and the options each
# name adds. Names use dashes, as on the command line; keys are option fields.
CREATE_TARGETS: dict[str, dict[str, tuple[str, ...]]] = {
    "security": {
        "rate-limit": ("rate_limit",),
        "audit-log": ("audit_log",),
        "idempotency": ("idempotency",),
        "headers": ("security_headers",),
        "lockout": ("lockout",),
        "integrity": ("integrity",),
    },
    "realtime": {
        "websockets": ("websockets",),
        "sse": ("sse",),
    },
    "service": {
        "email": ("email",),
        "cache": ("cache",),
        "storage": ("storage",),
        "push": ("push",),
        "moderation": ("moderation",),
        "purchases": ("purchases",),
        "remote-config": ("remote_config",),
        # Before the Observability checklist these were services; kept so
        # existing scripts still work. `create observability` is the home now.
        "tracing": ("tracing",),
        "sentry": ("sentry",),
        "metrics": ("metrics",),
        "observability": ("tracing", "sentry", "metrics"),
    },
    "observability": {
        "tracing": ("tracing",),
        "sentry": ("sentry",),
        "metrics": ("metrics",),
        "all": ("tracing", "sentry", "metrics"),
    },
}


def keys_for(group: str, names: list[str]) -> set[str]:
    """The option keys that `create <group> <names…>` adds; UsageError for an unknown name."""
    targets = CREATE_TARGETS[group]
    unknown = [name for name in names if name not in targets]
    if unknown or not names:
        raise UsageError(
            f"Choose what to add: moarch-py create {group} <{'|'.join(targets)}> "
            f"(unknown: {', '.join(unknown) or 'none given'})."
        )
    return {key for name in names for key in targets[name]}


@dataclass(frozen=True)
class AddOptionsRequest:
    """Everything a `create <option>` command was called with."""

    keys: set[str]
    project_root: Path
    dry_run: bool
    install: bool
    broker: Broker | None = None


def run_add_options(request: AddOptionsRequest) -> None:
    """Adds checklist options to an existing project, as if `init` had ticked them.

    The same planner as `init` (scaffold.plan_options) writes the options'
    files and puts their snippets at the shared files' anchors, so a project
    that adds an option later ends the same as one that ticked it at `init`.
    """
    root = request.project_root.resolve()
    manifest = load_writable_manifest(root)
    current = options_from_manifest(manifest)
    if request.broker and current.has_worker and request.broker is not current.broker:
        raise UsageError(
            f"This project's worker already uses {current.broker.value}; a project has one broker."
        )
    try:
        updated = current.with_added(request.keys, broker=request.broker)
    except OptionsError as error:
        raise UsageError(str(error)) from error
    if updated == current:
        console.print(f"{OK} Nothing to add: the project already has all of that.")
        return

    plan = plan_options(root, updated, previous=current, uv_version=uv_version())
    old_packages = dependencies_for(current)
    new_packages = dependencies_for(updated)
    runtime = [name for name in new_packages.runtime if name not in old_packages.runtime]
    development = [
        name for name in new_packages.development if name not in old_packages.development
    ]
    added = [key for key in updated.enabled if key not in current.enabled]
    if request.dry_run:
        _print_plan(plan, title=f"Would add {', '.join(added)}")
        console.print(f"Runtime packages: {escape(', '.join(runtime)) or 'none'}")
        console.print(f"Dev packages:     {escape(', '.join(development)) or 'none'}")
        _refuse_conflicts(plan, force=False)
        return

    manifest.stack = updated.enabled
    manifest.broker = updated.broker.value
    _write_and_record(root, manifest, plan, force=False)
    console.print(f"{OK} Added {', '.join(OPTIONS_BY_KEY[key].label for key in added)}")
    _, needed_by = resolve_needs(request.keys | set(current.enabled))
    for key, by in sorted(needed_by.items()):
        if key in added:
            console.print(f"  + {OPTIONS_BY_KEY[key].label} (needed by {', '.join(by)})")
    if request.install and (runtime or development):
        _add_packages(root, runtime, development)
    _print_option_next_steps(root, updated)


def _add_packages(root: Path, runtime: list[str], development: list[str]) -> None:
    """`uv add` for what the new options need."""
    try:
        with console.status("Adding packages with uv..."):
            if runtime:
                run(["uv", "add", *runtime], cwd=root)
            if development:
                run(["uv", "add", "--dev", *development], cwd=root)
        console.print(f"{OK} Added {escape(', '.join([*runtime, *development]))}")
    except CommandFailedError as error:
        console.print(f"{FAILED} {escape(str(error))}")
        console.print(
            "The files are written. Add the packages by hand:\n"
            + escape(f"  uv add {' '.join(runtime)}\n  uv add --dev {' '.join(development)}")
        )
        raise SystemExit(1) from error


def _print_option_next_steps(root: Path, options: ProjectOptions) -> None:
    console.print("\n[bold]Next:[/]")
    if (root / ".env").exists():
        console.print("  copy the new keys from .env.example into your .env")
    if options.migrations:
        console.print('  uv run alembic revision --autogenerate -m "add <what you added>"')
        console.print("  uv run alembic upgrade head")
    console.print("  uv run pytest")
    console.print("  the guides in docs/ explain each part")


# ── Keeping a project current: update, doctor, release bump ──


def _format_like_the_project(
    root: Path, files: dict[str, str], *, project_files: dict[str, str]
) -> dict[str, str]:
    """[files] as they would read after the project's own ruff formats and fixes them.

    The manifest records hashes after ruff ran, so a fresh render is only
    comparable once it has been through the same steps (`init` runs
    `ruff format .` then `ruff check --fix .`). They run in a scratch folder
    beside a copy of the project's pyproject.toml, so the project's ruff
    settings apply and nothing in the project is touched.

    The scratch folder holds every file in [project_files] (the whole
    rendered catalog), not only [files], because ruff's result depends on
    its neighbours: isort calls `<package>.db.models` first-party only when
    `db/models.py` exists, and `ruff format` also reflows the Python blocks
    in Markdown files. Only [files] are read back.
    """
    ruff = ["uv", "run", "--project", str(root), "python", "-m", "ruff"]
    with tempfile.TemporaryDirectory(prefix="moarch-py-") as scratch_dir:
        scratch = Path(scratch_dir)
        for path, content in {**project_files, **files}.items():
            target = scratch / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8", newline="\n")
        shutil.copyfile(root / "pyproject.toml", scratch / "pyproject.toml")
        run([*ruff, "format", "--quiet", "."], cwd=scratch)
        # --exit-zero: a rule ruff cannot fix is the owner's to see in their
        # own `ruff check`, not a reason to stop comparing.
        run([*ruff, "check", "--fix", "--quiet", "--exit-zero", "."], cwd=scratch)
        return {path: (scratch / path).read_text(encoding="utf-8") for path in files}


def _require_environment(root: Path, command: str) -> None:
    """Stops [command] when the project has no environment to run its ruff in."""
    if not (root / ".venv").exists():
        raise UsageError(
            f"The project has no environment yet. Run `uv sync` in it first, so "
            f"`moarch-py {command}` can format files the way the project does."
        )


def _read_if_exists(path: Path) -> str | None:
    return read_project_text(path) if path.exists() else None


@dataclass(frozen=True)
class UpdateRequest:
    """Everything `moarch-py update` was called with."""

    name: str | None
    project_root: Path
    show_list: bool
    show_diff: bool
    dry_run: bool
    force: bool


def select_specs(specs: list[ScaffoldSpec], name: str | None) -> list[ScaffoldSpec]:
    """The project's catalog files that [name] (a slug, a group, or nothing for all) picks."""
    if name is None:
        return specs
    by_slug = [spec for spec in specs if spec.slug == name]
    if by_slug:
        return by_slug
    by_group = [spec for spec in specs if spec.group == name]
    if by_group:
        return by_group
    if any(spec.slug == name or spec.group == name for spec in CATALOG):
        raise UsageError(f"This project does not have '{name}': its options do not include it.")
    raise UsageError(f"No file or group '{name}'. `moarch-py update --list` shows every name.")


def _print_update_names(specs: list[ScaffoldSpec]) -> None:
    """`update --list`: every slug and group this project's `update` accepts."""
    console.print("[bold]Groups[/]")
    for group in sorted({spec.group for spec in specs}):
        console.print(f"  {group}")
    console.print("[bold]Files[/]")
    for spec in sorted(specs, key=lambda spec: spec.slug):
        console.print(f"  {spec.slug:28} {spec.group:14} {spec.path}")


def run_update(request: UpdateRequest) -> None:
    """`moarch-py update [name|group]`: refreshes untouched generated files.

    Each catalog file is rendered for the project's options, formatted like
    the project, and compared with the disk and the manifest (refresh.py).
    Untouched files are refreshed; edited ones are shown, written only with
    `--force`. Exits 1 while anything still needs review.
    """
    root = request.project_root.resolve()
    manifest = load_manifest(root)
    options = options_from_manifest(manifest)
    # An older users module does not match the current files, so they are not compared.
    skips_users = has_outdated_users(root)
    skips_idempotency = cannot_name_idempotent_callers(root)
    specs = [
        spec
        for spec in CATALOG
        if spec.when(options)
        and not (skips_users and is_users_file(spec.path))
        and not (skips_idempotency and spec.slug in IDEMPOTENCY_SLUGS)
    ]
    if request.show_list:
        _print_update_names(specs)
        return
    if manifest.is_written_by_newer():
        raise WrittenByNewerError(manifest.version)
    selected = select_specs(specs, request.name)
    _require_environment(root, "update")

    rendered = render_catalog(options, uv_version=uv_version())
    kept = [spec for spec in selected if is_left_to_create(spec.path)]
    to_check = [spec for spec in selected if spec not in kept]
    with console.status("Rendering and formatting the templates..."):
        expected = _format_like_the_project(
            root,
            {spec.path: rendered[spec.path] for spec in to_check},
            project_files=rendered,
        )
    checks = []
    for spec in to_check:
        path = spec.path
        current = _read_if_exists(root / path)
        status = classify(
            expected=expected[path], current=current, recorded_hash=manifest.files.get(path)
        )
        checks.append(FileCheck(path, spec.slug, status, expected[path], current))

    # Only a plain `update` looks past the catalog, at files it no longer makes.
    retired: list[str] = []
    forgotten: list[str] = []
    if request.name is None:
        for path in sorted(manifest.files):
            if path in rendered or is_module_file(path):
                continue
            (retired if (root / path).exists() else forgotten).append(path)

    named_slug = request.name if any(spec.slug == request.name for spec in specs) else None
    writes = files_to_write(checks, force=request.force, named_slug=named_slug)
    is_preview = request.dry_run or request.show_diff
    if not is_preview:
        _refuse_uncommitted(
            root, [check.path for check in writes if check.status is FileStatus.NEEDS_REVIEW]
        )
    _print_update_report(
        checks,
        writes,
        kept=[spec.path for spec in kept],
        retired=retired,
        is_preview=is_preview,
    )
    if request.show_diff:
        _print_diffs(checks)
    if not is_preview:
        _apply_update(root, manifest, checks, writes, forgotten)

    needs_review = [
        check for check in checks if check.status is FileStatus.NEEDS_REVIEW and check not in writes
    ]
    if needs_review:
        raise SystemExit(1)


def _print_update_report(
    checks: list[FileCheck],
    writes: list[FileCheck],
    *,
    kept: list[str],
    retired: list[str],
    is_preview: bool,
) -> None:
    """What `update` found, one heading per status, and what to run next."""
    by_status: dict[FileStatus, list[FileCheck]] = {status: [] for status in FileStatus}
    for check in checks:
        by_status[check.status].append(check)

    console.print(f"{OK} {len(by_status[FileStatus.UP_TO_DATE])} up to date")
    if writes:
        written = "Would write" if is_preview else "Wrote"
        console.print(f"[bold]{written}[/] ({len(writes)})")
        for check in writes:
            console.print(f"  {check.path}   ({check.status})")
    pending = [check for check in by_status[FileStatus.NEEDS_REVIEW] if check not in writes]
    if pending:
        console.print(
            f"{WARNING} [bold]Needs review[/] ({len(pending)}): you edited these and their "
            "templates changed. See how with --diff; take the template with --force "
            "(your edits are lost)."
        )
        for check in pending:
            console.print(f"  {check.path}   moarch-py update {check.slug} --diff")
    _print_paths("Edited, template unchanged: kept", by_status[FileStatus.EDITED])
    new = [check for check in by_status[FileStatus.NEW] if check not in writes]
    if new:
        console.print(f"[bold]New in moarch-py {__version__}[/] ({len(new)}): add one by name")
        for check in new:
            console.print(f"  {check.path}   moarch-py update {check.slug}")
    _print_paths("Deleted: `moarch-py doctor --fix` restores them", by_status[FileStatus.DELETED])
    if kept:
        console.print(f"[bold]Kept[/] ({len(kept)}): `create` adds lines to these")
    if retired:
        console.print(
            f"[bold]No longer generated by moarch-py[/] ({len(retired)}): "
            "delete them if you do not use them"
        )
        for path in retired:
            console.print(f"  {path}")


def _print_paths(title: str, checks: list[FileCheck]) -> None:
    """A heading with a count, then one path per line; nothing when [checks] is empty."""
    if not checks:
        return
    console.print(f"[bold]{title}[/] ({len(checks)})")
    for check in checks:
        console.print(f"  {check.path}")


def _print_diffs(checks: list[FileCheck]) -> None:
    """A unified diff per file a refresh would change, from the disk to the template."""
    changing = {FileStatus.REFRESHABLE, FileStatus.NEEDS_REVIEW, FileStatus.NEW}
    for check in checks:
        if check.status not in changing:
            continue
        diff = difflib.unified_diff(
            (check.current or "").splitlines(keepends=True),
            check.expected.splitlines(keepends=True),
            fromfile=f"{check.path} (yours)",
            tofile=f"{check.path} (template)",
        )
        console.print("".join(diff), markup=False, highlight=False, end="")


def _apply_update(
    root: Path,
    manifest: ProjectManifest,
    checks: list[FileCheck],
    writes: list[FileCheck],
    forgotten: list[str],
) -> None:
    """Writes [writes], records every file now matching its template, drops [forgotten]."""
    refuse_paths_outside(root, [check.path for check in writes])
    for check in writes:
        write_project_text(root, check.path, check.expected)
    matching = [*writes, *(check for check in checks if check.status is FileStatus.UP_TO_DATE)]
    before = dict(manifest.files)
    manifest.record({check.path: check.expected for check in matching})
    for path in forgotten:
        manifest.files.pop(path, None)
    if manifest.files != before:
        manifest.save(root)


@dataclass(frozen=True)
class DoctorRequest:
    """Everything `moarch-py doctor` was called with."""

    project_root: Path
    fix: bool


def run_doctor(request: DoctorRequest) -> None:
    """`moarch-py doctor [--fix]`: reports what would stop the project or a later command.

    With --fix it first repairs what needs no decision (doctor.FixKind), then
    checks again and reports what is left. Exits 1 while a problem remains.
    """
    root = request.project_root.resolve()
    manifest = load_manifest(root)
    options = options_from_manifest(manifest)
    if request.fix and manifest.is_written_by_newer():
        raise WrittenByNewerError(manifest.version)
    findings = _diagnose(root, manifest, options)
    fixable = [finding for finding in findings if finding.fix]
    if request.fix and fixable:
        _apply_fixes(root, manifest, options, fixable)
        findings = _diagnose(root, manifest, options)

    for finding in findings:
        marker = WARNING if finding.is_warning else FAILED
        console.print(f"{marker} {escape(finding.problem)}", highlight=False)
        console.print(f"    {finding.advice}", markup=False, highlight=False)
    problems = [finding for finding in findings if not finding.is_warning]
    if problems:
        still_fixable = sum(1 for finding in problems if finding.fix)
        hint = (
            f"; {still_fixable} can be fixed with --fix"
            if still_fixable and not request.fix
            else ""
        )
        console.print(f"\n{len(problems)} problem(s){hint}")
        raise SystemExit(1)
    console.print(f"{OK} The project is healthy")


def _diagnose(root: Path, manifest: ProjectManifest, options: ProjectOptions) -> list[Finding]:
    """Every check: the file-based ones (doctor.py), then those that need uv."""
    findings = check_project(root, manifest, options)
    findings.extend(_check_lock(root))
    if manifest.is_written_by_newer():
        findings.append(
            Finding(
                problem=f"moarch-py {manifest.version} last wrote this project; this is "
                f"{__version__}",
                advice="upgrade (uv tool upgrade moarch-py) before `doctor --fix` or `update`",
                is_warning=True,
            )
        )
    return findings


def _check_lock(root: Path) -> list[Finding]:
    """Whether uv.lock exists and still matches pyproject.toml."""
    if find_tool("uv") is None:
        return [
            Finding(
                problem="uv is not installed, so uv.lock was not checked",
                advice="install uv: https://docs.astral.sh/uv/getting-started/installation/",
                is_warning=True,
            )
        ]
    if not (root / "uv.lock").exists():
        return [
            Finding(
                problem="uv.lock is missing",
                advice="`moarch-py doctor --fix` runs `uv lock`; commit the file it writes",
                fix=FixKind.LOCK,
            )
        ]
    try:
        run(["uv", "lock", "--check"], cwd=root)
    except CommandFailedError as error:
        return [
            Finding(
                problem="uv.lock does not match pyproject.toml",
                advice=f"`moarch-py doctor --fix` runs `uv lock`. uv said: {error.output}",
                fix=FixKind.LOCK,
            )
        ]
    return []


def _apply_fixes(
    root: Path, manifest: ProjectManifest, options: ProjectOptions, findings: list[Finding]
) -> None:
    """Makes each repair in [findings], in an order where one does not undo another."""
    targets: dict[FixKind, list[str]] = {}
    for finding in findings:
        if finding.fix is not None:
            targets.setdefault(finding.fix, []).extend(finding.targets)
    try:
        if FixKind.COPY_ENV in targets:
            shutil.copyfile(root / ".env.example", root / ".env")
            console.print(f"{OK} Copied .env.example to .env; fill in your values")
        if FixKind.RESTORE_FILE in targets:
            _restore_files(root, manifest, options, targets[FixKind.RESTORE_FILE])
        if FixKind.ADD_PACKAGES in targets:
            run(["uv", "add", *targets[FixKind.ADD_PACKAGES]], cwd=root)
            console.print(f"{OK} Added {escape(', '.join(targets[FixKind.ADD_PACKAGES]))}")
        if FixKind.ADD_DEV_PACKAGES in targets:
            run(["uv", "add", "--dev", *targets[FixKind.ADD_DEV_PACKAGES]], cwd=root)
            console.print(f"{OK} Added {escape(', '.join(targets[FixKind.ADD_DEV_PACKAGES]))}")
        # `uv add` re-locks on its own, so a lock after it would only repeat it.
        has_added = FixKind.ADD_PACKAGES in targets or FixKind.ADD_DEV_PACKAGES in targets
        if FixKind.LOCK in targets and not has_added:
            run(["uv", "lock"], cwd=root)
            console.print(f"{OK} Updated uv.lock")
    except (CommandFailedError, ProjectFileError, UsageError) as error:
        # The checks run again after this, so whatever is left is still reported.
        console.print(f"{FAILED} {escape(str(error))}")


def _restore_files(
    root: Path, manifest: ProjectManifest, options: ProjectOptions, paths: list[str]
) -> None:
    """Writes deleted catalog files again from their templates and records them."""
    _require_environment(root, "doctor --fix")
    rendered = render_catalog(options, uv_version=uv_version())
    restored = _format_like_the_project(
        root, {path: rendered[path] for path in paths}, project_files=rendered
    )
    for path, content in restored.items():
        write_project_text(root, path, content)
    manifest.record(restored)
    manifest.save(root)
    console.print(f"{OK} Restored {', '.join(paths)}")


class VersionPart(StrEnum):
    """The part of a version `release bump` raises."""

    MAJOR = "major"
    MINOR = "minor"
    PATCH = "patch"


@dataclass(frozen=True)
class ReleaseBumpRequest:
    """Everything `moarch-py release bump` was called with."""

    part: VersionPart
    project_root: Path
    changelog: bool


def run_release_bump(request: ReleaseBumpRequest) -> None:
    """`moarch-py release bump <part> [--changelog]`: raises the version in pyproject.toml.

    uv makes the bump, so the version is written the way uv writes it. Works
    in any uv project, generated by moarch-py or not. Never commits or tags.
    """
    root = request.project_root.resolve()
    if not (root / "pyproject.toml").exists():
        raise UsageError(f"No pyproject.toml in {root}: run this in the project's folder.")
    changelog_path = root / "CHANGELOG.md"
    # Read before the bump, so an unreadable changelog stops it with nothing changed.
    changelog = _read_if_exists(changelog_path) if request.changelog else None
    run(["uv", "version", "--bump", request.part.value], cwd=root)
    # Read back from the file rather than uv's output: uv also prints what it
    # locked and synced (`+ demo-api==0.2.0 (from file://...)`), and `run`
    # returns that stderr after the version, so no line of it is reliable.
    version = read_project_version(root)
    if version is None:
        raise UsageError(f"uv bumped the version, but {root / 'pyproject.toml'} has none to read.")
    console.print(f"{OK} Version {version} in pyproject.toml")
    if request.changelog:
        write_project_text(root, changelog_path.name, add_entry(changelog, version, date.today()))
        console.print(f"{OK} Added a {version} entry to CHANGELOG.md; write what changed in it")
    console.print(f"\n[bold]Next:[/] commit, then tag that commit: git tag v{version}")
