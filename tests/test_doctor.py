"""`moarch-py doctor`: what it reports in a project, and which findings `--fix` can repair."""

from pathlib import Path

import tomlkit

from moarch_py.dependencies import dependencies_for
from moarch_py.doctor import FixKind, check_project
from moarch_py.manifest import ProjectManifest
from moarch_py.naming import ProjectName
from moarch_py.options import Database, ProjectOptions
from moarch_py.pyproject_file import build_pyproject
from moarch_py.scaffold import plan_project

NAME = ProjectName.parse("shop-api")
OPTIONS = ProjectOptions.with_defaults(NAME, Database.POSTGRES)


def _healthy_project(root: Path) -> ProjectManifest:
    """A project as `init` leaves it, with every package listed and a `.env`."""
    plan, manifest = plan_project(root, OPTIONS, uv_version=None)
    plan.write()
    packages = dependencies_for(OPTIONS)
    (root / "pyproject.toml").write_text(
        build_pyproject(
            None,
            OPTIONS,
            python_version="3.12",
            unpinned_dependencies=(packages.runtime, packages.development),
        ),
        encoding="utf-8",
    )
    (root / ".env").write_text("", encoding="utf-8")
    return manifest


def test_a_project_as_init_leaves_it_has_no_findings(tmp_path: Path) -> None:
    manifest = _healthy_project(tmp_path)
    assert check_project(tmp_path, manifest, OPTIONS) == []


def test_a_deleted_catalog_file_can_be_restored(tmp_path: Path) -> None:
    manifest = _healthy_project(tmp_path)
    (tmp_path / "app/main.py").unlink()
    findings = check_project(tmp_path, manifest, OPTIONS)
    assert [(finding.fix, finding.targets) for finding in findings] == [
        (FixKind.RESTORE_FILE, ("app/main.py",))
    ]


def test_a_deleted_registry_is_left_to_git(tmp_path: Path) -> None:
    # Its template lacks the modules `create` registered there (ADR 0009).
    manifest = _healthy_project(tmp_path)
    (tmp_path / "app/api/v1/router.py").unlink()
    findings = check_project(tmp_path, manifest, OPTIONS)
    assert len(findings) == 1
    assert findings[0].fix is None
    assert "git checkout" in findings[0].advice


def test_a_lost_anchor_is_reported_with_the_line_to_paste(tmp_path: Path) -> None:
    manifest = _healthy_project(tmp_path)
    router = tmp_path / "app/api/v1/router.py"
    router.write_text(router.read_text(encoding="utf-8").replace("# moarch:routers", ""))
    findings = check_project(tmp_path, manifest, OPTIONS)
    assert [finding.problem for finding in findings] == [
        "app/api/v1/router.py lost its `# moarch:routers` line"
    ]


def test_a_missing_env_is_copied_from_the_example(tmp_path: Path) -> None:
    manifest = _healthy_project(tmp_path)
    (tmp_path / ".env").unlink()
    assert [finding.fix for finding in check_project(tmp_path, manifest, OPTIONS)] == [
        FixKind.COPY_ENV
    ]


def test_a_removed_package_is_added_back_with_its_extras(tmp_path: Path) -> None:
    manifest = _healthy_project(tmp_path)
    pyproject = tmp_path / "pyproject.toml"
    document = tomlkit.parse(pyproject.read_text(encoding="utf-8"))
    dependencies = document["project"]["dependencies"]
    dependencies.remove("fastapi[standard]")
    pyproject.write_text(tomlkit.dumps(document), encoding="utf-8")
    findings = check_project(tmp_path, manifest, OPTIONS)
    assert [(finding.fix, finding.targets) for finding in findings] == [
        (FixKind.ADD_PACKAGES, ("fastapi[standard]",))
    ]


def test_a_package_listed_with_a_version_and_other_spelling_counts(tmp_path: Path) -> None:
    manifest = _healthy_project(tmp_path)
    pyproject = tmp_path / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8")
    pyproject.write_text(
        text.replace('"pydantic-settings"', '"Pydantic_Settings>=2.10"'), encoding="utf-8"
    )
    assert check_project(tmp_path, manifest, OPTIONS) == []


def test_a_removed_module_contract_is_reported_with_the_table_to_paste(tmp_path: Path) -> None:
    manifest = _healthy_project(tmp_path)
    pyproject = tmp_path / "pyproject.toml"
    document = tomlkit.parse(pyproject.read_text(encoding="utf-8"))
    del document["tool"]["importlinter"]
    pyproject.write_text(tomlkit.dumps(document), encoding="utf-8")
    findings = check_project(tmp_path, manifest, OPTIONS)
    assert len(findings) == 1
    assert "[tool.importlinter]" in findings[0].advice
    assert findings[0].fix is None


def test_a_module_without_its_folder_is_reported(tmp_path: Path) -> None:
    manifest = _healthy_project(tmp_path)
    manifest.modules.append("orders")
    findings = check_project(tmp_path, manifest, OPTIONS)
    assert [finding.problem for finding in findings] == [
        "module orders is in .moarch-py.yaml but app/modules/orders/ does not exist"
    ]


def test_a_project_still_on_the_src_layout_is_told_to_move_to_app(tmp_path: Path) -> None:
    manifest = _healthy_project(tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "app").rename(tmp_path / "src" / "shop_api")

    findings = check_project(tmp_path, manifest, OPTIONS)

    assert findings[0].problem == (
        "the code is in src/shop_api/; moarch-py generates and updates app/"
    )
    assert findings[0].fix is None
