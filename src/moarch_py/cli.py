"""The `moarch-py` command line. Same grammar as the Flutter moarch: init, create <thing>, ..."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer
from rich.markup import escape

from moarch_py import __version__
from moarch_py.commands import (
    CREATE_TARGETS,
    AddOptionsRequest,
    CreateCapabilityRequest,
    CreateModelRequest,
    CreateModuleRequest,
    DoctorRequest,
    InitRequest,
    ReleaseBumpRequest,
    UpdateRequest,
    UsageError,
    VersionPart,
    keys_for,
    run_add_options,
    run_create_capability,
    run_create_model,
    run_create_module,
    run_doctor,
    run_init,
    run_release_bump,
    run_update,
)
from moarch_py.file_plan import AnchorNotFoundError, FileConflictError
from moarch_py.naming import InvalidNameError
from moarch_py.options import Broker, Database, Pagination
from moarch_py.presets import PRESETS
from moarch_py.project_files import ProjectFileError
from moarch_py.scaffold import (
    CapabilityExistsError,
    FlatModuleError,
    MissingTargetError,
    ModelExistsError,
    NotAMoarchProjectError,
    UnknownModuleError,
    UnreadableManifestError,
    WrittenByNewerError,
)
from moarch_py.terminal import FAILED, error_console, make_output_safe
from moarch_py.uv_runner import CommandFailedError, ToolMissingError
from moarch_py.wizard import WizardCancelledError

app = typer.Typer(
    name="moarch-py",
    help="Scaffold and grow modular-monolith FastAPI projects on uv.",
    no_args_is_help=True,
    context_settings={"help_option_names": ["-h", "--help"]},
)
create_app = typer.Typer(help="Add a piece to an existing moarch-py project.", no_args_is_help=True)
app.add_typer(create_app, name="create")
release_app = typer.Typer(help="Release the project: raise its version.", no_args_is_help=True)
app.add_typer(release_app, name="release")

# Errors that mean "the command could not do what was asked", shown as one
# message rather than a traceback.
_EXPECTED_ERRORS = (
    UsageError,
    InvalidNameError,
    FileConflictError,
    AnchorNotFoundError,
    NotAMoarchProjectError,
    UnknownModuleError,
    ModelExistsError,
    CapabilityExistsError,
    FlatModuleError,
    MissingTargetError,
    ProjectFileError,
    UnreadableManifestError,
    WrittenByNewerError,
    ToolMissingError,
    # ruff or uv failing inside the project (update, doctor, release bump).
    CommandFailedError,
)


def _show_version(requested: bool) -> None:
    if requested:
        typer.echo(f"moarch-py {__version__}")
        raise typer.Exit


@app.callback()
def _root(
    version: Annotated[
        bool,
        typer.Option("--version", callback=_show_version, is_eager=True, help="Show the version."),
    ] = False,
) -> None:
    """Scaffold and grow modular-monolith FastAPI projects on uv."""


@app.command()
def init(
    name: Annotated[
        str | None,
        typer.Argument(help="Create this folder. Leave out to scaffold the current folder."),
    ] = None,
    take_defaults: Annotated[
        bool, typer.Option("--all", help="Generate the default structure without prompts.")
    ] = False,
    database: Annotated[
        Database | None, typer.Option("--db", help="Database engine, skipping that question.")
    ] = None,
    preset: Annotated[
        str | None,
        typer.Option(
            "--preset",
            help="Start the checklists from a kind of app: "
            + ", ".join(p.slug for p in PRESETS)
            + ". Cannot be combined with --all.",
        ),
    ] = None,
    broker: Annotated[
        Broker | None,
        typer.Option("--broker", help="Background tasks broker, skipping that question."),
    ] = None,
    pagination: Annotated[
        Pagination | None,
        typer.Option(
            "--pagination", help="How module lists page (offset | cursor), skipping that question."
        ),
    ] = None,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="List what would be written; write nothing.")
    ] = False,
    force: Annotated[bool, typer.Option("--force", help="Overwrite existing files.")] = False,
    install: Annotated[
        bool,
        typer.Option("--install/--no-install", help="Install packages with uv after writing."),
    ] = True,
) -> None:
    """Scaffold a FastAPI project: app, database, tests, Docker, CI and the AI agent guide."""
    _run(
        lambda: run_init(
            InitRequest(
                name=name,
                take_defaults=take_defaults,
                database=database,
                dry_run=dry_run,
                force=force,
                install=install,
                preset=preset,
                broker=broker,
                pagination=pagination,
            )
        )
    )


@create_app.command("module")
def create_module(
    name: Annotated[
        str, typer.Argument(help="The business area, as a plural: orders, order_items.")
    ],
    project: Annotated[Path, typer.Option("--project", "-p", help="The project folder.")] = Path(
        "."
    ),
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="List what would be written; write nothing.")
    ] = False,
    force: Annotated[
        bool, typer.Option("--force", help="Overwrite the module's files if they exist.")
    ] = False,
    pagination: Annotated[
        Pagination | None,
        typer.Option(
            "--pagination",
            help="How this module's list pages (offset | cursor); default: the project's.",
        ),
    ] = None,
    public: Annotated[
        bool,
        typer.Option("--public", help="Endpoints anyone may call, in a project with sign-in."),
    ] = False,
) -> None:
    """A module: public.py for other modules, its model and repository, and a crud capability."""
    _run(
        lambda: run_create_module(
            CreateModuleRequest(
                name=name,
                project_root=project,
                dry_run=dry_run,
                force=force,
                pagination=pagination,
                is_public=public,
            )
        )
    )


# `feature` was this command's name in 0.1.0 and is still the Flutter moarch's
# word; kept as a hidden alias so existing scripts and habits keep working.
create_app.command("feature", hidden=True)(create_module)


@create_app.command("model")
def create_model(
    module: Annotated[str, typer.Argument(help="The existing module it belongs to: orders.")],
    name: Annotated[str, typer.Argument(help="The new model, as a plural: order_lines.")],
    project: Annotated[Path, typer.Option("--project", "-p", help="The project folder.")] = Path(
        "."
    ),
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="List what would be written; write nothing.")
    ] = False,
) -> None:
    """Another model inside an existing module: its class, schemas, repository and a test."""
    _run(
        lambda: run_create_model(
            CreateModelRequest(module=module, name=name, project_root=project, dry_run=dry_run)
        )
    )


@create_app.command("capability")
def create_capability(
    module: Annotated[str, typer.Argument(help="The existing module it belongs to: orders.")],
    name: Annotated[str, typer.Argument(help="What the module will also do: refunds.")],
    project: Annotated[Path, typer.Option("--project", "-p", help="The project folder.")] = Path(
        "."
    ),
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="List what would be written; write nothing.")
    ] = False,
    public: Annotated[
        bool,
        typer.Option("--public", help="An endpoint anyone may call, in a project with sign-in."),
    ] = False,
) -> None:
    """A folder in a module for one thing it does: router, schemas, service, mocks and a test."""
    _run(
        lambda: run_create_capability(
            CreateCapabilityRequest(
                module=module, name=name, project_root=project, dry_run=dry_run, is_public=public
            )
        )
    )


_PROJECT = typer.Option("--project", "-p", help="The project folder.")
_DRY_RUN = typer.Option("--dry-run", help="List what would be written; write nothing.")
_INSTALL = typer.Option("--install/--no-install", help="Add the packages with uv after writing.")


def _add(
    keys: set[str], project: Path, *, dry_run: bool, install: bool, broker: Broker | None = None
) -> None:
    _run(
        lambda: run_add_options(
            AddOptionsRequest(
                keys=keys, project_root=project, dry_run=dry_run, install=install, broker=broker
            )
        )
    )


def _list_or_add(
    group: str,
    names: list[str] | None,
    project: Path,
    *,
    show_list: bool,
    dry_run: bool,
    install: bool,
) -> None:
    if show_list:
        for name, keys in CREATE_TARGETS[group].items():
            typer.echo(f"{name:15} {', '.join(keys)}")
        return
    _run(
        lambda: run_add_options(
            AddOptionsRequest(
                keys=keys_for(group, names or []),
                project_root=project,
                dry_run=dry_run,
                install=install,
            )
        )
    )


def _refuse(message: str) -> None:
    """Fails the command with [message], through _run's usual error output."""
    raise UsageError(message)


@create_app.command("auth")
def create_auth(
    refresh: Annotated[
        bool, typer.Option("--refresh/--no-refresh", help="Refresh tokens (rotated, single-use).")
    ] = True,
    google: Annotated[bool, typer.Option("--google", help="Google sign-in (ID token).")] = False,
    apple: Annotated[bool, typer.Option("--apple", help="Apple sign-in (identity token).")] = False,
    zero_tap: Annotated[
        bool, typer.Option("--zero-tap", help="Zero-tap sign-in on a new Android phone.")
    ] = False,
    project: Annotated[Path, _PROJECT] = Path("."),
    dry_run: Annotated[bool, _DRY_RUN] = False,
    install: Annotated[bool, _INSTALL] = True,
) -> None:
    """Auth: a users module with register, login and tokens; Google, Apple, zero-tap."""
    flags = {
        "auth_refresh": refresh,
        "auth_google": google,
        "auth_apple": apple,
        "auth_zero_tap": zero_tap,
    }
    keys = {"auth"} | {key for key, on in flags.items() if on}
    _add(keys, project, dry_run=dry_run, install=install)


@create_app.command("security")
def create_security(
    names: Annotated[
        list[str] | None,
        typer.Argument(help="rate-limit, audit-log, idempotency, headers, lockout, integrity."),
    ] = None,
    show_list: Annotated[bool, typer.Option("--list", help="List what can be added.")] = False,
    project: Annotated[Path, _PROJECT] = Path("."),
    dry_run: Annotated[bool, _DRY_RUN] = False,
    install: Annotated[bool, _INSTALL] = True,
) -> None:
    """Security: rate limiting, an audit log, idempotency keys, security headers, lockout."""
    _list_or_add("security", names, project, show_list=show_list, dry_run=dry_run, install=install)


@create_app.command("worker")
def create_worker(
    broker: Annotated[
        Broker, typer.Option("--broker", help="The message broker tasks travel through.")
    ] = Broker.REDIS,
    schedule: Annotated[
        bool, typer.Option("--schedule", help="Scheduled (cron) tasks too.")
    ] = False,
    project: Annotated[Path, _PROJECT] = Path("."),
    dry_run: Annotated[bool, _DRY_RUN] = False,
    install: Annotated[bool, _INSTALL] = True,
) -> None:
    """Background tasks: a taskiq broker, a worker process and, with --schedule, a scheduler."""
    if broker is Broker.NONE:
        _run(lambda: _refuse("A worker needs a broker: --broker rabbitmq or --broker redis."))
        return
    keys = {"scheduler"} if schedule else set()
    _add(keys, project, dry_run=dry_run, install=install, broker=broker)


@create_app.command("realtime")
def create_realtime(
    names: Annotated[list[str] | None, typer.Argument(help="websockets, sse.")] = None,
    show_list: Annotated[bool, typer.Option("--list", help="List what can be added.")] = False,
    project: Annotated[Path, _PROJECT] = Path("."),
    dry_run: Annotated[bool, _DRY_RUN] = False,
    install: Annotated[bool, _INSTALL] = True,
) -> None:
    """Realtime: WebSockets at /ws, server-sent events at /events, fanned out over Redis."""
    _list_or_add("realtime", names, project, show_list=show_list, dry_run=dry_run, install=install)


@create_app.command("service")
def create_service(
    names: Annotated[
        list[str] | None,
        typer.Argument(help="email, cache, storage, push, moderation, purchases, remote-config."),
    ] = None,
    show_list: Annotated[bool, typer.Option("--list", help="List what can be added.")] = False,
    project: Annotated[Path, _PROJECT] = Path("."),
    dry_run: Annotated[bool, _DRY_RUN] = False,
    install: Annotated[bool, _INSTALL] = True,
) -> None:
    """Services: email, cache, file storage, push, report & block, purchases, remote config."""
    _list_or_add("service", names, project, show_list=show_list, dry_run=dry_run, install=install)


@create_app.command("observability")
def create_observability(
    names: Annotated[
        list[str] | None, typer.Argument(help="tracing, sentry, metrics, all.")
    ] = None,
    show_list: Annotated[bool, typer.Option("--list", help="List what can be added.")] = False,
    project: Annotated[Path, _PROJECT] = Path("."),
    dry_run: Annotated[bool, _DRY_RUN] = False,
    install: Annotated[bool, _INSTALL] = True,
) -> None:
    """Observability: OpenTelemetry tracing (Grafana locally), Sentry, Prometheus metrics."""
    _list_or_add(
        "observability", names, project, show_list=show_list, dry_run=dry_run, install=install
    )


@app.command()
def update(
    name: Annotated[
        str | None,
        typer.Argument(help="One file (its slug) or a group. Leave out to check every file."),
    ] = None,
    show_list: Annotated[
        bool, typer.Option("--list", help="List every name and group update accepts.")
    ] = False,
    show_diff: Annotated[
        bool, typer.Option("--diff", help="Show what a refresh would change; write nothing.")
    ] = False,
    dry_run: Annotated[bool, _DRY_RUN] = False,
    force: Annotated[
        bool, typer.Option("--force", help="Also overwrite files you edited (your edits are lost).")
    ] = False,
    project: Annotated[Path, _PROJECT] = Path("."),
) -> None:
    """Refresh generated files you have not edited from the current templates."""
    _run(
        lambda: run_update(
            UpdateRequest(
                name=name,
                project_root=project,
                show_list=show_list,
                show_diff=show_diff,
                dry_run=dry_run,
                force=force,
            )
        )
    )


@app.command()
def doctor(
    fix: Annotated[
        bool, typer.Option("--fix", help="Repair what needs no decision, then check again.")
    ] = False,
    project: Annotated[Path, _PROJECT] = Path("."),
) -> None:
    """Check the project: manifest, files, anchors, .env, packages, uv.lock, module boundaries."""
    _run(lambda: run_doctor(DoctorRequest(project_root=project, fix=fix)))


@release_app.command("bump")
def release_bump(
    part: Annotated[VersionPart, typer.Argument(help="The part of the version to raise.")],
    changelog: Annotated[
        bool, typer.Option("--changelog", help="Add an entry for the new version to CHANGELOG.md.")
    ] = False,
    project: Annotated[Path, _PROJECT] = Path("."),
) -> None:
    """Raise the version in pyproject.toml (with uv); never commits or tags."""
    _run(
        lambda: run_release_bump(
            ReleaseBumpRequest(part=part, project_root=project, changelog=changelog)
        )
    )


def _run(command: Callable[[], None]) -> None:
    """Runs [command], turning an expected failure into a message and exit code 1."""
    try:
        command()
    except _EXPECTED_ERRORS as error:
        error_console.print(f"{FAILED} {escape(str(error))}")
        raise typer.Exit(code=1) from error
    except WizardCancelledError:
        error_console.print("Cancelled; nothing was written.")
        raise typer.Exit(code=1) from None


def main() -> None:
    """The `moarch-py` console script."""
    make_output_safe()
    app()
