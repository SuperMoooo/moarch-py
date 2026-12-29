"""Turns options into the files of a project or a module. No disk writes, no subprocesses.

Keeping generation pure is what lets `--dry-run` show exactly what a real run
writes, and lets the tests check every option combination in milliseconds.
"""

from __future__ import annotations

import ast
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

from moarch_py import __version__
from moarch_py.catalog import CATALOG, INSERTS, PROJECT_SKILLS, AnchorInsert, ScaffoldSpec
from moarch_py.file_plan import FilePlan, insert_at_anchor
from moarch_py.manifest import MANIFEST_FILE, ManifestFormatError, ProjectManifest
from moarch_py.naming import APP_PACKAGE, ModelName, ModuleName, ProjectName
from moarch_py.options import Broker, Database, Pagination, ProjectOptions
from moarch_py.project_files import ProjectFileError, read_project_text
from moarch_py.render import render, render_text

# The version generated projects target. 3.12 is the most widely used Python
# in production (JetBrains/PSF Python Developers Survey 2025); a newer
# interpreter still runs these projects, since requires-python is a floor.
PYTHON_VERSION = "3.12"

# Used in the Dockerfile when uv's version cannot be detected.
FALLBACK_UV_IMAGE_TAG = "latest"


def project_context(options: ProjectOptions, *, uv_version: str | None) -> dict[str, Any]:
    """The variables every project template can read."""
    return {
        "name": options.name,
        "options": options,
        "database": options.database,
        "python_version": PYTHON_VERSION,
        "uv_version": uv_version or FALLBACK_UV_IMAGE_TAG,
        "moarch_version": __version__,
        "skills": PROJECT_SKILLS,
    }


def render_spec(spec: ScaffoldSpec, context: dict[str, Any]) -> str:
    """One catalog entry's file content."""
    return render(spec.template, {**context, **spec.extra})


def render_insert(insert: AnchorInsert, context: dict[str, Any]) -> str:
    """One anchor snippet's content, as the lines to put above its anchor.

    A multi-line snippet (a settings group, a fixture, a compose service) ends
    with a blank line, so groups added one after another stay apart. Import
    lines never do: a blank line inside an import block would split it.
    """
    if insert.template is not None:
        content = render(insert.template, context)
    else:
        assert insert.text is not None, f"insert {insert.slug} has neither template nor text"
        content = render_text(insert.text, context)
    content = content.strip("\n")
    lines = content.splitlines()
    only_imports = all(line.startswith(("from ", "import ")) for line in lines)
    if len(lines) > 1 and not only_imports:
        lines.append("")
    return "\n".join(lines) + "\n"


def plan_options(
    root: Path,
    options: ProjectOptions,
    *,
    previous: ProjectOptions | None,
    uv_version: str | None,
) -> FilePlan:
    """The files and edits that take a project from [previous] options to [options].

    `init` passes no [previous]: every file is new. `create <thing>` passes the
    options the project has now. Either way the same rule runs, so adding an
    option later leaves the same project as ticking it at `init` (ADR 0006):

    - a file whose `when` just became true is rendered and added;
    - a snippet whose `when` is true goes into a file added in this plan, and a
      snippet whose `when` just became true also goes into a file on disk;
    - a snippet for a file the project does not have (docker-compose.yml
      without Docker) is skipped.
    """
    context = project_context(options, uv_version=uv_version)
    plan = FilePlan(root)

    def became_true(when: Callable[[ProjectOptions], bool]) -> bool:
        return when(options) and (previous is None or not when(previous))

    for spec in CATALOG:
        if became_true(spec.when):
            plan.add(spec.path, render_spec(spec, context))

    owners = {spec.path: spec for spec in CATALOG}
    for insert in INSERTS:
        if not insert.when(options):
            continue
        path = insert.path
        owner = owners.get(insert.path)
        if owner is not None and not owner.when(options):
            continue
        added_now = path in plan.files and path not in plan.edits
        if not added_now and not became_true(insert.when):
            continue
        source = plan.files[path] if path in plan.files else _read(root, path, insert.anchor)
        content = insert_at_anchor(
            source, insert.anchor, render_insert(insert, context), relative_path=path
        )
        if added_now:
            plan.add(path, content)
        else:
            plan.edit(path, content)
    return plan


def render_catalog(options: ProjectOptions, *, uv_version: str | None) -> dict[str, str]:
    """Every catalog file a project with [options] has, as `init` would write it now.

    The same files and snippets `plan_options` writes for a new project, but
    without reading the disk: `update` compares this with what is there.
    A snippet whose target file is not in the catalog is left out, since
    only catalog files are ever refreshed.
    """
    context = project_context(options, uv_version=uv_version)
    files = {spec.path: render_spec(spec, context) for spec in CATALOG if spec.when(options)}
    for insert in INSERTS:
        path = insert.path
        if not insert.when(options) or path not in files:
            continue
        files[path] = insert_at_anchor(
            files[path], insert.anchor, render_insert(insert, context), relative_path=path
        )
    return files


def is_left_to_create(path: str) -> bool:
    """Whether `update` leaves [path] alone because `create module`/`create model` add to it.

    The manifest does not record models, so a fresh render of these files
    would drop the registrations `create` added (docs/adr/0009).
    """
    registries = {f"{APP_PACKAGE}/api/v1/router.py", f"{APP_PACKAGE}/db/models.py"}
    return path in registries or path.startswith(f"{APP_PACKAGE}/modules/")


def is_module_file(path: str) -> bool:
    """Whether [path] is inside a module or its tests, where `create` writes files of its own."""
    return path.startswith((f"{APP_PACKAGE}/modules/", "tests/modules/"))


def _read(root: Path, path: str, anchor: str) -> str:
    """A file a snippet goes into; a missing one says which anchor it needed."""
    target = root / path
    if not target.exists():
        raise MissingTargetError(
            f"{path} does not exist, so `# moarch:{anchor}` cannot be found in it. "
            "Restore the file (moarch-py writes it at init), then run the command again."
        )
    return read_project_text(target)


class MissingTargetError(Exception):
    """Raised when a snippet's target file was deleted from the project."""


def plan_project(
    root: Path,
    options: ProjectOptions,
    *,
    uv_version: str | None,
    pagination: Pagination = Pagination.OFFSET,
) -> tuple[FilePlan, ProjectManifest]:
    """Every file `init` writes for [options] (pyproject.toml excepted), and its manifest."""
    plan = plan_options(root, options, previous=None, uv_version=uv_version)
    manifest = ProjectManifest.new(
        name=options.name.snake,
        database=options.database.value,
        broker=options.broker.value,
        pagination=pagination.value,
        stack=options.enabled,
    )
    manifest.record(plan.files)
    return plan, manifest


def options_from_manifest(manifest: ProjectManifest) -> ProjectOptions:
    """The options a project has now, as `.moarch-py.yaml` records them."""
    return ProjectOptions.from_checklist(
        ProjectName.parse(manifest.name),
        Database(manifest.database),
        set(manifest.stack),
        broker=Broker(manifest.broker),
    )


# The files `moarch-py create module` writes, relative to the module folder,
# with the template that renders each.
_MODULE_FILES: tuple[tuple[str, str], ...] = (
    ("__init__.py", "module/package_init.py.j2"),
    ("public.py", "module/public.py.j2"),
    ("models.py", "module/models.py.j2"),
    ("schemas.py", "module/schemas.py.j2"),
    ("repository.py", "module/repository.py.j2"),
    ("service.py", "module/service.py.j2"),
    ("mocks.py", "module/mocks.py.j2"),
    ("dependencies.py", "module/dependencies.py.j2"),
    ("router.py", "module/router.py.j2"),
)

# Its tests, relative to `tests/modules/<module>/`; `{module}` is the module's package.
_MODULE_TESTS: tuple[tuple[str, str], ...] = (
    ("test_{module}_api.py", "module/test_api.py.j2"),
    ("test_{module}_public.py", "module/test_public.py.j2"),
    ("test_{module}_mocks.py", "module/test_mocks.py.j2"),
)


class NotAMoarchProjectError(Exception):
    """Raised when a command that needs `.moarch-py.yaml` runs outside a moarch-py project."""


class UnreadableManifestError(Exception):
    """Raised when `.moarch-py.yaml` exists but does not describe a project."""


def load_manifest(root: Path) -> ProjectManifest:
    """The project's manifest, checked; an error that says what to do when there is none."""
    try:
        manifest = ProjectManifest.load(root)
    except (yaml.YAMLError, ManifestFormatError) as error:
        raise UnreadableManifestError(_unreadable_manifest_message(error)) from error
    if manifest is None:
        raise NotAMoarchProjectError(
            f"No {MANIFEST_FILE} in {root}. Run this inside a project made by "
            "`moarch-py init`, or run `moarch-py init` here first."
        )
    try:
        options_from_manifest(manifest)
        Pagination(manifest.pagination)
    except (KeyError, ValueError) as error:
        if manifest.is_written_by_newer():
            raise WrittenByNewerError(manifest.version) from error
        raise UnreadableManifestError(_unreadable_manifest_message(error)) from error
    return manifest


def _unreadable_manifest_message(error: Exception) -> str:
    return (
        f"{MANIFEST_FILE} cannot be read ({error}). Restore it from git; "
        "moarch-py cannot tell generated files from edited ones without it."
    )


class WrittenByNewerError(Exception):
    """Raised before an older moarch-py writes to a project a newer one last wrote."""

    def __init__(self, version: str) -> None:
        super().__init__(
            f"This project was last written by moarch-py {version}, and this is "
            f"{__version__}. Upgrade first: uv tool upgrade moarch-py"
        )


def load_writable_manifest(root: Path) -> ProjectManifest:
    """The project's manifest, for a command that writes; refuses one from a newer moarch-py."""
    manifest = load_manifest(root)
    if manifest.is_written_by_newer():
        raise WrittenByNewerError(manifest.version)
    return manifest


def _refuse_registered_class(root: Path, module_package: str, model_class: str) -> None:
    """Stops a second model class of one name: SQLAlchemy cannot tell the two apart."""
    path = root / f"{APP_PACKAGE}/db/models.py"
    try:
        registry = ast.parse(read_project_text(path))
    except SyntaxError as error:
        raise ProjectFileError(f"{path} is not valid Python (line {error.lineno}).") from error
    own_module = f"{APP_PACKAGE}.modules.{module_package}.models"
    for node in registry.body:
        if not isinstance(node, ast.ImportFrom) or node.module in (None, own_module):
            continue
        if any(alias.name == model_class for alias in node.names):
            raise ModelExistsError(
                f"{node.module} already defines {model_class}, and a project has one model of "
                "each name. Pick another name."
            )


def plan_module(
    root: Path,
    manifest: ProjectManifest,
    module: ModuleName,
    pagination: Pagination | None = None,
) -> FilePlan:
    """The module's files and tests, plus its registration at the two anchors.

    [pagination] overrides the project's own (`.moarch-py.yaml`) for this module.
    """
    _refuse_registered_class(root, module.package, module.model_class)
    context = {
        "name": ProjectName.parse(manifest.name),
        "module": module,
        "database": Database(manifest.database),
        "pagination": (pagination or Pagination(manifest.pagination)).value,
    }
    module_dir = f"{APP_PACKAGE}/modules/{module.package}"

    plan = FilePlan(root)
    for file_name, template in _MODULE_FILES:
        plan.add(f"{module_dir}/{file_name}", render(template, context))
    for test_name, template in _MODULE_TESTS:
        test_file = test_name.format(module=module.package)
        plan.add(f"tests/modules/{module.package}/{test_file}", render(template, context))

    router_path = f"{APP_PACKAGE}/api/v1/router.py"
    router_source = read_project_text(root / router_path)
    module_import_path = f"{APP_PACKAGE}.modules.{module.package}"
    router_alias = f"{module.package}_router"
    router_source = insert_at_anchor(
        router_source,
        "router-imports",
        f"from {module_import_path}.router import router as {router_alias}",
        relative_path=router_path,
    )
    router_source = insert_at_anchor(
        router_source,
        "routers",
        f"api_router.include_router({router_alias})",
        relative_path=router_path,
    )
    plan.edit(router_path, router_source)

    models_path = f"{APP_PACKAGE}/db/models.py"
    models_source = read_project_text(root / models_path)
    models_source = insert_at_anchor(
        models_source,
        "models",
        # Imported only so Base.metadata registers the table, hence the noqa.
        f"from {module_import_path}.models import {module.model_class}  # noqa: F401",
        relative_path=models_path,
    )
    plan.edit(models_path, models_source)
    return plan


# Where `create model` adds to a module's files: anchor → snippet template.
# Each snippet uses only imports its file already has, except the repository,
# which also gets the new model's import at `repository-imports`.
_MODEL_SNIPPETS: tuple[tuple[str, str, str], ...] = (
    ("models.py", "module-models", "model/models_snippet.py.j2"),
    ("schemas.py", "module-schemas", "model/schemas_snippet.py.j2"),
    ("repository.py", "module-repositories", "model/repository_snippet.py.j2"),
)


class UnknownModuleError(Exception):
    """Raised when `create model` names a module the project does not have."""


class ModelExistsError(Exception):
    """Raised when the project already defines a model class of that name."""


def plan_model(
    root: Path, manifest: ProjectManifest, module_package: str, model: ModelName
) -> FilePlan:
    """A new model inside an existing module: its class, schemas, repository and test.

    It adds to the module's own files at their `# moarch:` anchors rather than
    making new ones, because the models of one module change together and
    belong side by side. No service or router: how the model is used (often
    through the module's main service) is the module's decision.
    """
    project = ProjectName.parse(manifest.name)
    module_dir = f"{APP_PACKAGE}/modules/{module_package}"
    if not (root / module_dir).is_dir():
        raise UnknownModuleError(
            f"No module '{module_package}' in {root / module_dir}. "
            f"Create it first: moarch-py create module {module_package}"
        )
    models_source = read_project_text(root / module_dir / "models.py")
    if f"class {model.model_class}(" in models_source:
        raise ModelExistsError(f"{module_dir}/models.py already defines {model.model_class}.")
    _refuse_registered_class(root, module_package, model.model_class)

    context = {"name": project, "model": model, "module_package": module_package}
    plan = FilePlan(root)
    for file_name, anchor, template in _MODEL_SNIPPETS:
        path = f"{module_dir}/{file_name}"
        source = plan.files.get(path) or read_project_text(root / path)
        plan.edit(
            path,
            insert_at_anchor(source, anchor, render(template, context), relative_path=path),
        )

    module_import_path = f"{APP_PACKAGE}.modules.{module_package}"
    repository_path = f"{module_dir}/repository.py"
    plan.edit(
        repository_path,
        insert_at_anchor(
            plan.files[repository_path],
            "repository-imports",
            f"from {module_import_path}.models import {model.model_class}",
            relative_path=repository_path,
        ),
    )

    registry_path = f"{APP_PACKAGE}/db/models.py"
    plan.edit(
        registry_path,
        insert_at_anchor(
            read_project_text(root / registry_path),
            "models",
            # Imported only so Base.metadata registers the table, hence the noqa.
            f"from {module_import_path}.models import {model.model_class}  # noqa: F401",
            relative_path=registry_path,
        ),
    )
    plan.add(
        f"tests/modules/{module_package}/test_{model.table}_repository.py",
        render("model/test_repository.py.j2", context),
    )
    return plan
