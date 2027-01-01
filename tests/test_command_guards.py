"""Commands called wrongly, or in a damaged project: a clear message and nothing written."""

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from moarch_py.cli import app
from moarch_py.file_plan import FilePlan
from moarch_py.manifest import MANIFEST_FILE
from moarch_py.project_files import ProjectFileError
from moarch_py.uv_runner import find_tool

SERVICE = "app/modules/orders/crud/service.py"

EXISTING_PYPROJECT = """\
[project]
name = "shop"
version = "2.0.0"
dependencies = ["requests>=2"]

[dependency-groups]
dev = ["nox"]
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    created = _moarch("init", "shop", "--all", "--no-install")
    assert created.exit_code == 0, created.output
    monkeypatch.chdir(tmp_path / "shop")
    return tmp_path / "shop"


@pytest.mark.parametrize(
    "name",
    ["classes", "nones", "strings", "bases", "sessions", "fields", "data", "limit", "con", "[/x]"],
)
def test_a_module_name_that_would_break_the_code_is_refused(project: Path, name: str) -> None:
    before = _files(project)
    _assert_refused(_moarch("create", "module", name), name)
    assert _files(project) == before


def test_a_model_may_use_a_name_only_a_module_cannot(project: Path) -> None:
    assert _moarch("create", "module", "gyms").exit_code == 0
    assert _moarch("create", "model", "gyms", "sessions").exit_code == 0
    _assert_refused(_moarch("create", "model", "gyms", "strings"), "strings")


def test_a_second_model_of_the_same_name_is_refused(project: Path) -> None:
    assert _moarch("create", "module", "orders").exit_code == 0
    assert _moarch("create", "module", "invoices").exit_code == 0
    before = _files(project)
    _assert_refused(_moarch("create", "model", "invoices", "orders"), "already defines Order")
    _assert_refused(_moarch("create", "module", "order"), "already defines Order")
    assert _files(project) == before


def test_force_never_replaces_a_module_an_option_wrote(project: Path) -> None:
    assert _moarch("create", "auth", "--no-install").exit_code == 0
    _commit_all(project)
    before = _files(project)
    _assert_refused(_moarch("create", "module", "users", "--force"), "belongs to an option")
    assert _files(project) == before


def test_force_keeps_uncommitted_edits_and_replaces_committed_ones(project: Path) -> None:
    assert _moarch("create", "module", "orders").exit_code == 0
    generated = (project / SERVICE).read_text(encoding="utf-8")
    _commit_all(project)
    (project / SERVICE).write_text("mine = 1\n", encoding="utf-8")

    _assert_refused(_moarch("create", "module", "orders", "--force"), "not committed", SERVICE)
    assert (project / SERVICE).read_text(encoding="utf-8") == "mine = 1\n"

    _commit_all(project)
    assert _moarch("create", "module", "orders", "--force").exit_code == 0
    assert (project / SERVICE).read_text(encoding="utf-8") == generated


def test_a_dry_run_fails_where_the_real_run_would(project: Path) -> None:
    (project / SERVICE).parent.mkdir(parents=True)
    (project / SERVICE).write_text("mine = 1\n", encoding="utf-8")
    _assert_refused(
        _moarch("create", "module", "orders", "--dry-run"), f"! {SERVICE}", "already exist"
    )


@pytest.mark.parametrize(
    "manifest", ["version: [", "- a", "", "name: shop\nstack:", "name: shop\ndatabase: oracle"]
)
@pytest.mark.parametrize("command", [["create", "module", "orders"], ["doctor"], ["update"]])
def test_a_damaged_manifest_is_reported(project: Path, manifest: str, command: list[str]) -> None:
    (project / MANIFEST_FILE).write_text(manifest, encoding="utf-8")
    _assert_refused(_moarch(*command), "cannot be read", "Restore it from git")


@pytest.mark.parametrize(
    "command",
    [
        ["create", "module", "orders"],
        ["create", "model", "orders", "order_lines"],
        ["create", "security", "rate-limit", "--no-install"],
    ],
)
def test_create_refuses_a_project_a_newer_version_wrote(project: Path, command: list[str]) -> None:
    manifest = project / MANIFEST_FILE
    lines = manifest.read_text(encoding="utf-8").splitlines(keepends=True)
    newer = ["version: 999.0.0\n" if line.startswith("version:") else line for line in lines]
    manifest.write_text("".join(newer), encoding="utf-8")
    _assert_refused(_moarch(*command), "uv tool upgrade moarch-py")


def test_unreadable_project_files_are_named(project: Path) -> None:
    router = project / "app/api/v1/router.py"
    router.write_bytes(b"# caf\xe9\n")
    _assert_refused(_moarch("create", "module", "orders"), "UTF-8")
    router.unlink()
    _assert_refused(_moarch("create", "module", "orders"), "does not exist")
    (project / "pyproject.toml").write_text("[[[", encoding="utf-8")
    _assert_refused(_moarch("doctor"), "not valid TOML")


def test_init_in_a_folder_keeps_the_packages_already_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(EXISTING_PYPROJECT, encoding="utf-8")

    created = _moarch("init", "--all", "--no-install")

    assert created.exit_code == 0, created.output
    document = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    assert document["project"]["dependencies"][:2] == ["requests>=2", "fastapi[standard]"]
    assert document["dependency-groups"]["dev"][:2] == ["nox", "pytest"]


def test_init_asks_before_replacing_the_owners_tool_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        EXISTING_PYPROJECT + "\n[tool.ruff]\nline-length = 79\n", encoding="utf-8"
    )
    before = _files(tmp_path)
    _assert_refused(_moarch("init", "--all", "--no-install"), "[tool.ruff]", "--force")
    assert _files(tmp_path) == before
    assert _moarch("init", "--all", "--no-install", "--force").exit_code == 0


def test_init_refuses_the_home_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    _assert_refused(_moarch("init", "--all", "--no-install"), "moarch-py init <name>")
    assert _files(tmp_path) == {}


def test_a_plan_never_writes_through_a_link_out_of_the_project(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    root = tmp_path / "shop"
    outside.mkdir()
    root.mkdir()
    _link_folder(root / "app", outside)
    plan = FilePlan(root)
    plan.add("first.py", "")
    plan.add("app/main.py", "")
    with pytest.raises(ProjectFileError, match="outside the project"):
        plan.write()
    assert not (root / "first.py").exists()
    assert _files(outside) == {}


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows searches the current folder")
def test_a_program_planted_in_the_current_folder_is_not_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("NODEFAULTCURRENTDIRECTORYINEXEPATH", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "planted.bat").write_text("@echo planted\n", encoding="utf-8")
    assert find_tool("planted") is None


def _link_folder(link: Path, target: Path) -> None:
    # A Windows junction needs no special rights; a symlink there does.
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def _moarch(*arguments: str) -> Result:
    return CliRunner().invoke(app, list(arguments))


def _assert_refused(result: Result, *expected: str) -> None:
    """The command failed with a message, not a traceback, that says each of [expected]."""
    assert result.exit_code == 1, result.output
    assert result.exception is None or isinstance(result.exception, SystemExit), result.exception
    message = " ".join(result.output.split())
    for text in expected:
        assert text in message


def _files(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file() and ".git" not in path.parts
    }


def _commit_all(root: Path) -> None:
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
    subprocess.run(["git", "add", "-A"], cwd=root, check=True, capture_output=True)
    subprocess.run(
        ["git", *identity, "commit", "-qm", "work"], cwd=root, check=True, capture_output=True
    )


@pytest.mark.parametrize("command", [[], ["init"], ["create"], ["create", "auth"], ["release"]])
def test_short_help_works_on_every_command(command: list[str]) -> None:
    result = _moarch(*command, "-h")
    assert result.exit_code == 0, result.output
    assert "Usage:" in result.output
