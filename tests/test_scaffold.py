"""What `init` and `create module` generate, for each option, without touching uv."""

import ast
import itertools
import json
import re
from pathlib import Path

import pytest
import yaml

from moarch_py.catalog import CATALOG, PROJECT_SKILLS
from moarch_py.naming import ModuleName, ProjectName
from moarch_py.options import CHECKLISTS, Database, Pagination, ProjectOptions
from moarch_py.scaffold import plan_module, plan_project

NAME = ProjectName.parse("shop-api")


def _plan(tmp_path: Path, **overrides: object) -> dict[str, str]:
    options = ProjectOptions.with_defaults(NAME, Database.POSTGRES)
    options = ProjectOptions(**{**options.__dict__, **overrides})
    plan, _ = plan_project(tmp_path, options, uv_version="0.12.11")
    return plan.files


def test_catalog_slugs_are_unique() -> None:
    slugs = [spec.slug for spec in CATALOG]
    assert len(slugs) == len(set(slugs))


# Every combination of database and the "What to generate" checklist:
# 3 x 2^5 = 96 projects. The other options are combined in test_options.py.
_CORE_KEYS = [option.key for option in CHECKLISTS[0].options]
_COMBINATIONS = [
    (database, ticked)
    for database in Database
    for count in range(len(_CORE_KEYS) + 1)
    for ticked in itertools.combinations(_CORE_KEYS, count)
]


@pytest.mark.parametrize(("database", "ticked"), _COMBINATIONS)
def test_every_combination_renders_valid_python_yaml_and_json(
    tmp_path: Path, database: Database, ticked: tuple[str, ...]
) -> None:
    options = ProjectOptions.from_checklist(NAME, database, set(ticked))
    plan, _ = plan_project(tmp_path, options, uv_version=None)

    for path, content in plan.files.items():
        if path.endswith(".py"):
            ast.parse(content, filename=path)
        elif path.endswith((".yml", ".yaml")):
            yaml.safe_load(content)
        elif path.endswith(".json"):
            # VS Code's files are JSONC: drop the `//` comment lines first.
            lines = [line for line in content.splitlines() if not line.strip().startswith("//")]
            json.loads("\n".join(lines))
        if path.endswith("SKILL.md"):
            frontmatter = content.split("---")[1]
            assert yaml.safe_load(frontmatter)["name"].startswith("moarch-")


def test_switched_off_options_leave_no_files(tmp_path: Path) -> None:
    files = _plan(tmp_path, migrations=False, docker=False, ci=False, pre_commit=False, ai=False)

    unexpected = [
        path
        for path in files
        if path.startswith(("migrations/", ".github/", ".agents/", ".claude/"))
        or path in {"alembic.ini", "Dockerfile", "docker-compose.yml", "AGENTS.md", "CLAUDE.md"}
    ]
    assert unexpected == []


def test_the_ai_guide_ships_every_skill_for_both_agent_folders(tmp_path: Path) -> None:
    files = _plan(tmp_path)

    for slug, _ in PROJECT_SKILLS:
        assert f".agents/skills/moarch-{slug}/SKILL.md" in files
        pointer = files[f".claude/skills/moarch-{slug}/SKILL.md"]
        assert f".agents/skills/moarch-{slug}/SKILL.md" in pointer
    assert "@AGENTS.md" in files["CLAUDE.md"]
    assert "moarch-make-readable" in files["AGENTS.md"]
    assert "moarch-explain" in files["AGENTS.md"]


def test_ruff_is_the_editor_formatter_and_linter(tmp_path: Path) -> None:
    settings = _plan(tmp_path)[".vscode/settings.json"]

    assert '"editor.defaultFormatter": "charliermarsh.ruff"' in settings
    assert '"source.fixAll.ruff"' in settings
    assert "charliermarsh.ruff" in _plan(tmp_path)[".vscode/extensions.json"]


def test_the_dockerfile_targets_the_project_python_and_uv(tmp_path: Path) -> None:
    dockerfile = _plan(tmp_path)["Dockerfile"]

    assert "FROM python:3.12-slim AS builder" in dockerfile
    assert "ghcr.io/astral-sh/uv:0.12.11" in dockerfile
    assert '"app.main:app"' in dockerfile
    assert "USER app" in dockerfile


def test_the_dockerfile_trusts_no_address_for_forwarded_headers_by_default(tmp_path: Path) -> None:
    dockerfile = _plan(tmp_path)["Dockerfile"]
    command = dockerfile[dockerfile.index("CMD [") :]

    # uvicorn reads FORWARDED_ALLOW_IPS itself and trusts only 127.0.0.1 without it;
    # a hard-coded "*" would let any client write its own address into the rate limit.
    assert '"*"' not in command
    assert "--forwarded-allow-ips" not in command
    assert "FORWARDED_ALLOW_IPS" in dockerfile


def test_env_example_says_how_to_trust_the_proxy_in_front(tmp_path: Path) -> None:
    example = _plan(tmp_path)[".env.example"]

    assert "# FORWARDED_ALLOW_IPS=" in example


def test_the_security_guide_says_to_name_the_proxy_before_going_live(tmp_path: Path) -> None:
    guide = _plan(tmp_path, rate_limit=True)["docs/SECURITY.md"]

    assert "FORWARDED_ALLOW_IPS" in guide
    assert "--proxy-headers" not in guide


def test_the_app_names_each_operation_after_its_function(tmp_path: Path) -> None:
    files = _plan(tmp_path)

    assert "generate_unique_id_function=operation_id" in files["app/main.py"]
    assert "def operation_id(route: APIRoute) -> str:" in files["app/main.py"]


def test_the_project_tests_that_operation_ids_are_names_and_unique(tmp_path: Path) -> None:
    test = _plan(tmp_path)["tests/test_openapi.py"]

    assert "operation_id.isidentifier()" in test
    assert "len(operation_ids) == len(set(operation_ids))" in test


def test_every_error_answers_in_the_one_error_shape(tmp_path: Path) -> None:
    files = _plan(tmp_path)
    errors = files["app/core/errors.py"]

    assert "app.add_exception_handler(RequestValidationError" in errors
    assert "app.add_exception_handler(StarletteHTTPException" in errors
    assert '"validation_error"' in errors
    assert 'f"http_{error.status_code}"' in errors


def test_the_project_tests_the_error_shape_of_http_and_validation_errors(tmp_path: Path) -> None:
    test = _plan(tmp_path)["tests/test_errors.py"]

    assert '"validation_error"' in test
    assert '"http_404"' in test
    assert 'assert "detail" not in' in test


def test_sqlite_projects_get_no_database_service(tmp_path: Path) -> None:
    compose = yaml.safe_load(_plan(tmp_path, database=Database.SQLITE)["docker-compose.yml"])

    assert set(compose["services"]) == {"api"}


def test_postgres_compose_waits_for_a_healthy_database(tmp_path: Path) -> None:
    compose = yaml.safe_load(_plan(tmp_path)["docker-compose.yml"])

    assert compose["services"]["api"]["depends_on"]["db"]["condition"] == "service_healthy"
    assert "@db:5432/shop_api" in compose["services"]["api"]["environment"]["DATABASE_URL"]


def _write_project(root: Path) -> None:
    from moarch_py.manifest import ProjectManifest

    options = ProjectOptions.with_defaults(NAME, Database.POSTGRES)
    plan, manifest = plan_project(root, options, uv_version=None)
    plan.write()
    (root / ".moarch-py.yaml").write_text(manifest.render(), encoding="utf-8")
    assert ProjectManifest.load(root) is not None


def test_a_module_writes_every_layer_and_registers_at_both_anchors(tmp_path: Path) -> None:
    from moarch_py.manifest import ProjectManifest

    _write_project(tmp_path)
    manifest = ProjectManifest.load(tmp_path)
    assert manifest is not None

    plan = plan_module(tmp_path, manifest, ModuleName.parse("order_items"))

    module_dir = "app/modules/order_items"
    for layer in (
        "public",
        "models",
        "repository",
        "router",
        "crud/schemas",
        "crud/service",
        "crud/router",
    ):
        ast.parse(plan.files[f"{module_dir}/{layer}.py"])
    assert "tests/modules/order_items/crud/test_order_items_api.py" in plan.files
    ast.parse(plan.files["tests/modules/order_items/test_order_items_public.py"])
    router = plan.files["app/api/v1/router.py"]
    assert "api_router.include_router(order_items_router)" in router
    models = plan.files["app/db/models.py"]
    assert "from app.modules.order_items.models import OrderItem" in models
    assert '@router.get("/{order_item_id}")' in plan.files[f"{module_dir}/crud/router.py"]


def test_public_hands_out_a_schema_and_never_the_model(tmp_path: Path) -> None:
    from moarch_py.manifest import ProjectManifest

    _write_project(tmp_path)
    manifest = ProjectManifest.load(tmp_path)
    assert manifest is not None

    public = plan_module(tmp_path, manifest, ModuleName.parse("orders")).files[
        "app/modules/orders/public.py"
    ]

    assert '__all__ = ["OrderRead", "find_order"]' in public
    assert "-> OrderRead | None:" in public
    assert ".models import" not in public
    assert "commit" not in public.split('"""', 2)[2].replace("never commits", "")


def test_a_module_can_answer_from_mocks_when_no_data_exists(tmp_path: Path) -> None:
    from moarch_py.manifest import ProjectManifest

    _write_project(tmp_path)
    manifest = ProjectManifest.load(tmp_path)
    assert manifest is not None

    files = plan_module(tmp_path, manifest, ModuleName.parse("orders")).files

    mocks = files["app/modules/orders/crud/mocks.py"]
    assert "class OrderMockService(OrderService):" in mocks
    assert "def sample_orders() -> list[Order]:" in mocks
    dependencies = files["app/modules/orders/crud/dependencies.py"]
    assert "if settings.mock_responses:\n        return OrderMockService()" in dependencies
    ast.parse(files["tests/modules/orders/crud/test_orders_mocks.py"])


def _module_files(root: Path, pagination: Pagination | None = None) -> dict[str, str]:
    from moarch_py.manifest import ProjectManifest

    _write_project(root)
    manifest = ProjectManifest.load(root)
    assert manifest is not None
    return plan_module(root, manifest, ModuleName.parse("orders"), pagination).files


def test_a_module_pages_by_offset_unless_told_otherwise(tmp_path: Path) -> None:
    files = _module_files(tmp_path)

    router = files["app/modules/orders/crud/router.py"]
    assert "offset: Annotated[int, Query(ge=0)] = 0," in router
    assert "total: int" in files["app/modules/orders/crud/schemas.py"]
    assert "pagination" not in files["app/modules/orders/crud/service.py"]


@pytest.mark.parametrize(
    "path",
    [
        "app/modules/orders/crud/router.py",
        "app/modules/orders/crud/schemas.py",
        "app/modules/orders/crud/service.py",
        "app/modules/orders/crud/mocks.py",
        "tests/modules/orders/crud/test_orders_api.py",
        "tests/modules/orders/crud/test_orders_mocks.py",
    ],
)
def test_a_cursor_module_renders_valid_python(tmp_path: Path, path: str) -> None:
    ast.parse(_module_files(tmp_path, Pagination.CURSOR)[path], filename=path)


def test_a_cursor_module_hands_out_next_cursor_instead_of_a_total(tmp_path: Path) -> None:
    files = _module_files(tmp_path, Pagination.CURSOR)

    router = files["app/modules/orders/crud/router.py"]
    assert "cursor: Annotated[str | None, Query(max_length=200)] = None," in router
    assert "offset" not in router
    schemas = files["app/modules/orders/crud/schemas.py"]
    assert "next_cursor: str | None" in schemas
    assert "total: int" not in schemas
    service = files["app/modules/orders/crud/service.py"]
    assert "self.repository.list_after(decode_cursor(cursor), limit=limit + 1)" in service


def test_a_project_recorded_as_cursor_gives_its_modules_cursors(tmp_path: Path) -> None:
    from moarch_py.manifest import ProjectManifest

    options = ProjectOptions.with_defaults(NAME, Database.POSTGRES)
    plan, manifest = plan_project(tmp_path, options, uv_version=None, pagination=Pagination.CURSOR)
    plan.write()
    (tmp_path / ".moarch-py.yaml").write_text(manifest.render(), encoding="utf-8")
    loaded = ProjectManifest.load(tmp_path)
    assert loaded is not None
    assert loaded.pagination == "cursor"

    files = plan_module(tmp_path, loaded, ModuleName.parse("orders")).files

    assert "next_cursor" in files["app/modules/orders/crud/schemas.py"]


def test_a_manifest_from_before_pagination_pages_by_offset(tmp_path: Path) -> None:
    from moarch_py.manifest import ProjectManifest

    (tmp_path / ".moarch-py.yaml").write_text(
        "version: 0.5.3\npackage: shop_api\ndatabase: postgres\n", encoding="utf-8"
    )

    manifest = ProjectManifest.load(tmp_path)

    assert manifest is not None
    assert manifest.pagination == "offset"


def test_every_project_gets_the_cursor_helpers_and_both_repository_reads(tmp_path: Path) -> None:
    files = _plan(tmp_path)

    assert "def decode_cursor(cursor: str | None) -> int | None:" in files["app/core/pagination.py"]
    assert "class InvalidCursorError(AppError):" in files["app/core/errors.py"]
    repository = files["app/db/repository.py"]
    assert "async def list_page(" in repository
    assert "async def list_after(" in repository
    assert "tests/test_pagination.py" in files


def test_mock_responses_are_off_by_default_and_refused_in_production(tmp_path: Path) -> None:
    files = _plan(tmp_path)

    config = files["app/core/config.py"]
    assert "mock_responses: bool = False" in config
    assert "if self.mock_responses and self.is_production:" in config
    assert "MOCK_RESPONSES=false" in files[".env.example"]
    assert "def mock_client()" in files["tests/conftest.py"]


def test_the_import_contract_covers_every_module_without_listing_them() -> None:
    import tomllib

    from moarch_py.pyproject_file import build_pyproject

    options = ProjectOptions.with_defaults(NAME, Database.POSTGRES)
    pyproject = tomllib.loads(build_pyproject(None, options, python_version="3.12"))

    import_linter = pyproject["tool"]["importlinter"]
    assert import_linter["root_packages"] == ["app"]
    (contract,) = import_linter["contracts"]
    assert contract["type"] == "independence"
    assert contract["modules"] == ["app.modules.*"]
    assert contract["ignored_imports"] == ["app.modules.** -> app.modules.*.public"]
    assert contract["unmatched_ignored_imports_alerting"] == "none"


def test_the_wheel_packages_app_whatever_the_project_is_called() -> None:
    import tomllib

    from moarch_py.pyproject_file import build_pyproject

    options = ProjectOptions.with_defaults(NAME, Database.POSTGRES)
    pyproject = tomllib.loads(build_pyproject(None, options, python_version="3.12"))

    assert pyproject["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"] == ["app"]


def test_every_generated_python_file_lives_in_app_or_tests(tmp_path: Path) -> None:
    plan, _ = plan_project(
        tmp_path, ProjectOptions.with_defaults(NAME, Database.POSTGRES), uv_version=None
    )

    python_files = [path for path in plan.files if path.endswith(".py")]
    assert python_files
    assert all(path.startswith(("app/", "tests/", "migrations/")) for path in python_files)


def test_ci_and_pre_commit_check_the_module_boundaries(tmp_path: Path) -> None:
    files = _plan(tmp_path)

    steps = yaml.safe_load(files[".github/workflows/ci.yml"])["jobs"]["quality"]["steps"]
    assert {"name": "Module boundaries", "run": "uv run lint-imports"} in steps
    hooks = yaml.safe_load(files[".pre-commit-config.yaml"])["repos"][0]["hooks"]
    assert any(hook["id"] == "lint-imports" and not hook["pass_filenames"] for hook in hooks)


def _pinned_actions(workflows: list[str]) -> set[str]:
    return {
        line.split("uses:")[1].strip()
        for workflow in workflows
        for line in workflow.splitlines()
        if "uses:" in line
    }


def test_generated_workflows_use_the_pinned_actions_of_this_repository(tmp_path: Path) -> None:
    # Dependabot updates .github/ here but cannot see the templates.
    files = _plan(tmp_path)
    names = ("ci.yml", "audit.yml")
    generated = _pinned_actions([files[f".github/workflows/{name}"] for name in names])
    workflows = Path(__file__).parents[1] / ".github/workflows"
    own = _pinned_actions([(workflows / name).read_text(encoding="utf-8") for name in names])

    assert generated == own
    assert all(re.search(r"@[0-9a-f]{40} # v", action) for action in generated)


def test_dependabot_covers_docker_only_with_a_dockerfile(tmp_path: Path) -> None:
    def ecosystems(files: dict[str, str]) -> list[str]:
        updates = yaml.safe_load(files[".github/dependabot.yml"])["updates"]
        return [update["package-ecosystem"] for update in updates]

    assert ecosystems(_plan(tmp_path)) == ["uv", "github-actions", "docker"]
    assert ecosystems(_plan(tmp_path, docker=False)) == ["uv", "github-actions"]


def test_import_linter_is_a_dev_dependency() -> None:
    from moarch_py.dependencies import dependencies_for

    options = ProjectOptions.with_defaults(NAME, Database.SQLITE)
    assert "import-linter>=2.18" in dependencies_for(options).development


def test_a_0_1_0_manifest_with_features_still_loads_its_modules(tmp_path: Path) -> None:
    from moarch_py.manifest import ProjectManifest

    (tmp_path / ".moarch-py.yaml").write_text(
        "version: 0.1.0\npackage: shop_api\ndatabase: postgres\nfeatures: [orders]\n",
        encoding="utf-8",
    )

    manifest = ProjectManifest.load(tmp_path)

    assert manifest is not None
    assert manifest.modules == ["orders"]
    assert "modules:" in manifest.render()


def test_a_manifest_from_before_1_0_reads_its_package_as_the_name(tmp_path: Path) -> None:
    from moarch_py.manifest import ProjectManifest

    (tmp_path / ".moarch-py.yaml").write_text(
        "version: 0.6.0\npackage: shop_api\ndatabase: postgres\n", encoding="utf-8"
    )

    manifest = ProjectManifest.load(tmp_path)

    assert manifest is not None
    assert manifest.name == "shop_api"
    assert "name: shop_api" in manifest.render()


def _write_project_with_orders(root: Path) -> None:
    """A project on disk with the orders module written, as `create module` leaves it."""
    from moarch_py.manifest import ProjectManifest

    _write_project(root)
    manifest = ProjectManifest.load(root)
    assert manifest is not None
    plan_module(root, manifest, ModuleName.parse("orders")).write()


def test_a_model_joins_its_module_files_at_their_anchors(tmp_path: Path) -> None:
    from moarch_py.manifest import ProjectManifest
    from moarch_py.naming import ModelName
    from moarch_py.scaffold import plan_model

    _write_project_with_orders(tmp_path)
    manifest = ProjectManifest.load(tmp_path)
    assert manifest is not None

    plan = plan_model(tmp_path, manifest, "orders", ModelName.parse("order_lines"))

    module_dir = "app/modules/orders"
    for file, anchor in (
        ("models", "models"),
        ("crud/schemas", "schemas"),
        ("repository", "repositories"),
    ):
        source = plan.files[f"{module_dir}/{file}.py"]
        ast.parse(source)
        assert f"# moarch:module-{anchor}" in source
    assert "class Order(" in plan.files[f"{module_dir}/models.py"]
    assert '__tablename__ = "order_lines"' in plan.files[f"{module_dir}/models.py"]
    assert "class OrderLineRead(BaseModel):" in plan.files[f"{module_dir}/crud/schemas.py"]
    repository = plan.files[f"{module_dir}/repository.py"]
    assert "from app.modules.orders.models import OrderLine\n" in repository
    assert "class OrderLineRepository(BaseRepository[OrderLine]):" in repository
    registry = plan.files["app/db/models.py"]
    assert "from app.modules.orders.models import OrderLine  # noqa: F401" in registry
    ast.parse(plan.files["tests/modules/orders/test_order_lines_repository.py"])
    assert plan.edits == set(plan.files) - {"tests/modules/orders/test_order_lines_repository.py"}


def test_a_model_needs_an_existing_module(tmp_path: Path) -> None:
    from moarch_py.manifest import ProjectManifest
    from moarch_py.naming import ModelName
    from moarch_py.scaffold import UnknownModuleError, plan_model

    _write_project(tmp_path)
    manifest = ProjectManifest.load(tmp_path)
    assert manifest is not None

    with pytest.raises(UnknownModuleError, match="moarch-py create module billing"):
        plan_model(tmp_path, manifest, "billing", ModelName.parse("invoices"))


def test_a_model_the_module_already_has_is_refused(tmp_path: Path) -> None:
    from moarch_py.manifest import ProjectManifest
    from moarch_py.naming import ModelName
    from moarch_py.scaffold import ModelExistsError, plan_model

    _write_project_with_orders(tmp_path)
    manifest = ProjectManifest.load(tmp_path)
    assert manifest is not None

    with pytest.raises(ModelExistsError):
        plan_model(tmp_path, manifest, "orders", ModelName.parse("orders"))


def test_a_module_without_the_anchor_gets_the_snippet_to_paste(tmp_path: Path) -> None:
    from moarch_py.file_plan import AnchorNotFoundError
    from moarch_py.manifest import ProjectManifest
    from moarch_py.naming import ModelName
    from moarch_py.scaffold import plan_model

    _write_project_with_orders(tmp_path)
    models_path = tmp_path / "app/modules/orders/models.py"
    models_path.write_text(
        models_path.read_text(encoding="utf-8").replace("# moarch:module-models", ""),
        encoding="utf-8",
    )
    manifest = ProjectManifest.load(tmp_path)
    assert manifest is not None

    with pytest.raises(AnchorNotFoundError, match="class OrderLine"):
        plan_model(tmp_path, manifest, "orders", ModelName.parse("order_lines"))
