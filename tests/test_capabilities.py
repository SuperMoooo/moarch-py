"""Capabilities: the folders inside a module, and modules made before they existed."""

import ast
from pathlib import Path

import pytest
from typer.testing import CliRunner

from moarch_py.cli import app

ORDERS = "app/modules/orders"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    _moarch("init", "shop", "--all", "--no-install")
    monkeypatch.chdir(tmp_path / "shop")
    _moarch("create", "module", "orders")
    return tmp_path / "shop"


def test_a_module_keeps_shared_files_at_the_top_and_its_endpoints_in_crud(project: Path) -> None:
    assert _python_files(project / ORDERS) == {
        "__init__.py",
        "models.py",
        "public.py",
        "repository.py",
        "router.py",
        "crud/__init__.py",
        "crud/dependencies.py",
        "crud/mocks.py",
        "crud/router.py",
        "crud/schemas.py",
        "crud/service.py",
    }


def test_a_capability_is_written_and_mounted_ahead_of_crud(project: Path) -> None:
    _moarch("create", "capability", "orders", "gift-cards")

    folder = project / ORDERS / "gift_cards"
    assert _python_files(folder) == {
        "__init__.py",
        "dependencies.py",
        "mocks.py",
        "router.py",
        "schemas.py",
        "service.py",
    }
    for path in folder.iterdir():
        ast.parse(path.read_text(encoding="utf-8"))
    assert 'prefix="/orders/gift-cards"' in (folder / "router.py").read_text(encoding="utf-8")
    assert (project / "tests/modules/orders/gift_cards/test_gift_cards_api.py").exists()
    # After crud, `/orders/{order_id}` would answer for `/orders/gift-cards`.
    router = (project / ORDERS / "router.py").read_text(encoding="utf-8")
    assert router.index("include_router(gift_cards_router)") < router.index(
        "include_router(crud_router)"
    )
    # Exits 1 for uv.lock: the project was made with --no-install.
    assert "lost its" not in _moarch("doctor", expected_exit=1)


def test_a_capability_of_a_flat_module_is_mounted_ahead_of_it(project: Path) -> None:
    _flatten(project)
    router_before = (project / ORDERS / "router.py").read_text(encoding="utf-8")

    _moarch("create", "capability", "orders", "refunds")

    api_router = (project / "app/api/v1/router.py").read_text(encoding="utf-8")
    assert api_router.index("include_router(orders_refunds_router)") < api_router.index(
        "include_router(orders_router)"
    )
    assert (project / ORDERS / "router.py").read_text(encoding="utf-8") == router_before


def test_a_model_joins_a_flat_module_at_its_own_schemas(project: Path) -> None:
    _flatten(project)

    _moarch("create", "model", "orders", "order_lines")

    schemas = (project / ORDERS / "schemas.py").read_text(encoding="utf-8")
    assert "class OrderLineRead(" in schemas
    assert not (project / ORDERS / "crud").exists()


@pytest.mark.parametrize("module", ["users", "orders"])
def test_a_model_brings_the_imports_its_code_needs(project: Path, module: str) -> None:
    _moarch("create", "auth", "--no-install")

    _moarch("create", "model", module, "avatars")

    for path in (project / f"app/modules/{module}").rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        if "class Avatar" in source:
            missing = {
                "BaseModel",
                "BaseRepository",
                "ConfigDict",
                "Field",
                "Mapped",
                "String",
                "TimestampMixin",
                "datetime",
                "mapped_column",
            } & (_used_names(source) - _imported_names(source))
            assert missing == set(), path


def test_a_flat_module_is_not_generated_again_beside_itself(project: Path) -> None:
    _flatten(project)
    before = _python_files(project)

    output = _moarch("create", "module", "orders", "--force", expected_exit=1)

    assert "as before 2.0.0" in output
    assert _python_files(project) == before


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["billing", "refunds"], "moarch-py create module billing"),
        (["orders", "crud"], "already exists"),
        (["orders", "models"], "name of a file every module has"),
        (["orders", "import"], "Python keyword"),
        (["orders", "../refunds"], "not a valid name"),
    ],
)
def test_a_capability_that_cannot_be_made_is_refused(
    project: Path, arguments: list[str], message: str
) -> None:
    before = _python_files(project)
    assert message in _moarch("create", "capability", *arguments, expected_exit=1)
    assert _python_files(project) == before


def test_a_dry_run_lists_the_capability_and_writes_nothing(project: Path) -> None:
    before = _python_files(project)
    output = _moarch("create", "capability", "orders", "refunds", "--dry-run")
    assert f"+ {ORDERS}/refunds/service.py" in output
    assert f"~ {ORDERS}/router.py" in output
    assert _python_files(project) == before


@pytest.mark.parametrize(
    "command",
    [
        ["auth", "--google"],
        ["security", "lockout"],
        ["security", "idempotency"],
        ["service", "email"],
        ["service", "push"],
    ],
)
def test_flat_sign_in_code_never_gets_files_it_cannot_import(
    project: Path, command: list[str]
) -> None:
    _moarch("create", "auth", "--no-install")
    _flatten_users(project)
    before = _python_files(project)

    output = _moarch("create", *command, "--no-install", expected_exit=1)

    assert "from before moarch-py 2.1.1" in output
    assert _python_files(project) == before


def test_sign_in_code_without_sessions_never_gets_files_it_cannot_import(project: Path) -> None:
    _moarch("create", "auth", "--no-install")
    # As 2.0.x wrote it: capability folders, and no account/.
    for path in (project / "app/modules/users/account").iterdir():
        path.unlink()
    _drop_credential_stores(project)
    before = _python_files(project)

    output = _moarch("create", "service", "email", "--no-install", expected_exit=1)

    assert "from before moarch-py 2.1.1" in output
    assert _python_files(project) == before


def test_sign_in_code_from_2_1_0_gets_no_option_that_needs_the_current_one(project: Path) -> None:
    _moarch("create", "auth", "--no-install")
    _drop_credential_stores(project)

    output = _moarch("create", "service", "email", "--no-install", expected_exit=1)

    assert "from before moarch-py 2.1.1" in output


def test_new_endpoints_need_a_signed_in_caller_unless_public(project: Path) -> None:
    _moarch("create", "auth", "--no-install")

    _moarch("create", "module", "invoices")
    _moarch("create", "module", "articles", "--public")
    _moarch("create", "capability", "invoices", "exports")
    _moarch("create", "capability", "invoices", "samples", "--public")

    modules = project / "app/modules"
    guarded = (modules / "invoices/crud/router.py").read_text(encoding="utf-8")
    assert guarded.count("user: CurrentUser") == 5
    assert "CurrentUser" not in (modules / "articles/crud/router.py").read_text(encoding="utf-8")
    assert "user: CurrentUser" in (modules / "invoices/exports/router.py").read_text("utf-8")
    assert "CurrentUser" not in (modules / "invoices/samples/router.py").read_text("utf-8")
    # A project without sign-in has no CurrentUser to ask for.
    assert "CurrentUser" not in (modules / "orders/crud/router.py").read_text("utf-8")


def test_flat_sign_in_code_still_takes_options_that_leave_it_alone(project: Path) -> None:
    _moarch("create", "auth", "--no-install")
    _flatten_users(project)
    _moarch("create", "service", "cache", "--no-install")
    assert (project / "app/services/cache.py").exists()


def _moarch(*arguments: str, expected_exit: int = 0) -> str:
    """Runs the command and returns its output on one line, so wrapping never matters."""
    result = CliRunner().invoke(app, list(arguments))
    assert result.exit_code == expected_exit, result.output
    return " ".join(result.output.split())


def _used_names(source: str) -> set[str]:
    return {node.id for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Name)}


def _imported_names(source: str) -> set[str]:
    imports = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.ImportFrom)]
    return {alias.name for node in imports for alias in node.names}


def _python_files(folder: Path) -> set[str]:
    return {path.relative_to(folder).as_posix() for path in folder.rglob("*.py")}


def _flatten(project: Path) -> None:
    """Puts orders in the layout from before 2.0.0: every file at the top of the module."""
    module = project / ORDERS
    (module / "router.py").unlink()
    for path in (module / "crud").iterdir():
        if path.name == "__init__.py":
            path.unlink()
        else:
            path.rename(module / path.name)
    (module / "crud").rmdir()


def _flatten_users(project: Path) -> None:
    """Leaves users as before 2.0.0, where its service was at the top of the module."""
    users = project / "app/modules/users"
    (users / "sign_in/service.py").rename(users / "service.py")


def _drop_credential_stores(project: Path) -> None:
    """Leaves users as before 2.1.1, where an unverified account could not be taken back."""
    parts = project / "app/modules/users/parts.py"
    source = parts.read_text(encoding="utf-8")
    parts.write_text(source.replace("class CredentialStore", "class Old"), encoding="utf-8")
