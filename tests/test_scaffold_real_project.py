"""Generates real projects and runs their own checks. Slow and needs network: `-m scaffold`."""

import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from moarch_py.cli import app
from moarch_py.manifest import MANIFEST_FILE, ProjectManifest

pytestmark = pytest.mark.scaffold


# import-linter ships no `python -m` entry point; this calls the function behind
# its `lint-imports` script, for the same antivirus reason as `python -m` below.
_LINT_IMPORTS = "from importlinter.cli import lint_imports_command; lint_imports_command()"

# A second module using orders the allowed way: only through its public.py.
_USES_ORDERS_PUBLICLY = '''"""Uses orders only through its public interface."""

from app.modules.orders.public import OrderRead, find_order

__all__ = ["OrderRead", "find_order"]
'''

# The import the contract exists to stop: past public.py, into orders' models.
_REACHES_INTO_ORDERS = "from app.modules.orders.models import Order  # noqa: F401\n"


def _run(command: list[str], cwd: Path) -> None:
    completed = subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False)
    assert completed.returncode == 0, f"{' '.join(command)}\n{completed.stdout}{completed.stderr}"


@pytest.mark.parametrize("database", ["postgres", "sqlite"])
def test_a_generated_project_passes_its_own_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, database: str
) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()

    created = runner.invoke(app, ["init", "demo-api", "--all", "--db", database])
    assert created.exit_code == 0, created.output
    project = tmp_path / "demo-api"
    for module, pagination in (("orders", "offset"), ("invoices", "cursor")):
        added = runner.invoke(
            app, ["create", "module", module, "--pagination", pagination, "-p", str(project)]
        )
        assert added.exit_code == 0, added.output
    lines = runner.invoke(app, ["create", "model", "orders", "order_lines", "-p", str(project)])
    assert lines.exit_code == 0, lines.output
    refunds = runner.invoke(app, ["create", "capability", "orders", "refunds", "-p", str(project)])
    assert refunds.exit_code == 0, refunds.output
    invoices = project / "app/modules/invoices"
    (invoices / "uses_orders.py").write_text(_USES_ORDERS_PUBLICLY, encoding="utf-8")

    # Through `python -m`, never the venv's .exe launchers: antivirus
    # Auto-Sandbox heuristics flag those (see commands.RUFF).
    python = ["uv", "run", "python", "-m"]
    _run([*python, "ruff", "format", "--check", "."], project)
    _run([*python, "ruff", "check", "."], project)
    _run([*python, "mypy", "app"], project)
    _run(["uv", "run", "python", "-c", _LINT_IMPORTS], project)
    _run([*python, "pytest", "-q"], project)

    # The same check must fail once invoices reaches past orders' public.py.
    (invoices / "reaches_in.py").write_text(_REACHES_INTO_ORDERS, encoding="utf-8")
    broken = subprocess.run(
        ["uv", "run", "python", "-c", _LINT_IMPORTS],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    assert broken.returncode != 0, broken.stdout
    assert "app.modules.invoices.reaches_in -> app.modules.orders.models" in broken.stdout


@pytest.mark.parametrize("database", ["postgres", "sqlite"])
def test_a_preset_project_with_every_option_passes_its_own_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, database: str
) -> None:
    # fintech through `init` (RabbitMQ, auth, security), then the rest through
    # `create`, so both ways of adding an option are built and checked.
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()

    created = runner.invoke(
        app,
        ["init", "demo-api", "--preset", "fintech", "--db", database, "--pagination", "cursor"],
    )
    assert created.exit_code == 0, created.output
    project = str(tmp_path / "demo-api")
    for command in (
        ["create", "realtime", "websockets", "sse"],
        ["create", "service", "cache", "storage", "push"],
        ["create", "module", "orders"],
        ["create", "capability", "users", "avatars"],
        ["create", "model", "users", "profiles"],
    ):
        added = runner.invoke(app, [*command, "-p", project])
        assert added.exit_code == 0, added.output

    python = ["uv", "run", "python", "-m"]
    _run([*python, "ruff", "format", "--check", "."], tmp_path / "demo-api")
    _run([*python, "ruff", "check", "."], tmp_path / "demo-api")
    _run([*python, "mypy", "app"], tmp_path / "demo-api")
    _run(["uv", "run", "python", "-c", _LINT_IMPORTS], tmp_path / "demo-api")
    _run([*python, "pytest", "-q"], tmp_path / "demo-api")


def test_update_doctor_and_release_bump_keep_a_real_project_current(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    assert runner.invoke(app, ["init", "demo-api", "--all"]).exit_code == 0
    project = tmp_path / "demo-api"
    at_project = ["-p", str(project)]
    assert runner.invoke(app, ["create", "module", "orders", *at_project]).exit_code == 0

    # Freshly generated: the formatted templates match every file exactly.
    healthy = runner.invoke(app, ["doctor", *at_project])
    assert healthy.exit_code == 0, healthy.output
    current = runner.invoke(app, ["update", *at_project])
    assert current.exit_code == 0, current.output
    assert "Wrote" not in current.output

    # A file as an older moarch-py wrote it, untouched since: refreshed.
    agents = project / "AGENTS.md"
    template_agents = agents.read_text(encoding="utf-8")
    _pretend_written(project, "AGENTS.md", "# AGENTS.md\n\nAn older guide.\n")
    refreshed = runner.invoke(app, ["update", *at_project])
    assert refreshed.exit_code == 0, refreshed.output
    assert agents.read_text(encoding="utf-8") == template_agents

    # Edited by its owner, and its template moved on too: kept until forced.
    main = project / "app/main.py"
    template_main = main.read_text(encoding="utf-8")
    _pretend_written(project, "app/main.py", "# an older main.py\n")
    main.write_text("# the owner's main.py\n", encoding="utf-8")
    review = runner.invoke(app, ["update", *at_project])
    assert review.exit_code == 1, review.output
    assert main.read_text(encoding="utf-8") == "# the owner's main.py\n"
    refused = runner.invoke(app, ["update", "--force", *at_project])
    assert refused.exit_code == 1, refused.output
    assert main.read_text(encoding="utf-8") == "# the owner's main.py\n"
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
    _run(["git", "add", "-A"], project)
    _run(["git", *identity, "commit", "-qm", "work"], project)
    forced = runner.invoke(app, ["update", "--force", *at_project])
    assert forced.exit_code == 0, forced.output
    assert main.read_text(encoding="utf-8") == template_main

    (project / ".env").unlink()
    assert runner.invoke(app, ["doctor", *at_project]).exit_code == 1
    fixed = runner.invoke(app, ["doctor", "--fix", *at_project])
    assert fixed.exit_code == 0, fixed.output
    assert (project / ".env").exists()

    bumped = runner.invoke(app, ["release", "bump", "minor", "--changelog", *at_project])
    assert bumped.exit_code == 0, bumped.output
    assert 'version = "0.2.0"' in (project / "pyproject.toml").read_text(encoding="utf-8")
    assert "## 0.2.0 — " in (project / "CHANGELOG.md").read_text(encoding="utf-8")


def test_a_project_from_1_0_0_is_brought_up_to_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    released = ["uvx", "--from", "moarch-py==1.0.0", "python", "-m", "moarch_py"]
    _run([*released, "init", "demo-api", "--all"], tmp_path)
    project = tmp_path / "demo-api"
    _run([*released, "create", "module", "orders"], project)
    runner = CliRunner()
    at_project = ["-p", str(project)]

    updated = runner.invoke(app, ["update", *at_project])
    assert updated.exit_code == 0, updated.output
    for name in ("dependency-audit", "dependabot"):
        assert f"moarch-py update {name}" in updated.output
        added = runner.invoke(app, ["update", name, *at_project])
        assert added.exit_code == 0, added.output
    assert (project / ".github/dependabot.yml").exists()
    invoices = runner.invoke(app, ["create", "module", "invoices", *at_project])
    assert invoices.exit_code == 0, invoices.output

    # orders is flat, as 1.0.0 wrote it: both commands still add to it.
    for arguments in (["model", "orders", "order_lines"], ["capability", "orders", "refunds"]):
        added = runner.invoke(app, ["create", *arguments, *at_project])
        assert added.exit_code == 0, added.output

    healthy = runner.invoke(app, ["doctor", *at_project])
    assert healthy.exit_code == 0, healthy.output
    python = ["uv", "run", "python", "-m"]
    _run([*python, "ruff", "format", "--check", "."], project)
    _run([*python, "ruff", "check", "."], project)
    _run([*python, "mypy", "app"], project)
    _run([*python, "pytest", "-q"], project)


def _pretend_written(project: Path, path: str, content: str) -> None:
    """Puts [content] at [path] and records it, as if moarch-py had written it so."""
    (project / path).write_text(content, encoding="utf-8")
    manifest = ProjectManifest.load(project)
    assert manifest is not None
    manifest.record({path: content})
    (project / MANIFEST_FILE).write_text(manifest.render(), encoding="utf-8")
