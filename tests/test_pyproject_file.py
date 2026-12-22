"""Reading an existing project's pyproject.toml."""

from __future__ import annotations

from pathlib import Path

from moarch_py.pyproject_file import read_project_name, read_project_version


def test_reads_the_name_and_version_uv_wrote(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo-api"\nversion = "0.2.0"\n', encoding="utf-8"
    )
    assert read_project_name(tmp_path) == "demo-api"
    assert read_project_version(tmp_path) == "0.2.0"


def test_a_missing_file_or_field_reads_as_none(tmp_path: Path) -> None:
    assert read_project_version(tmp_path) is None
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo-api"\n', encoding="utf-8")
    assert read_project_version(tmp_path) is None


def test_init_drops_the_script_mode_uv_init_writes() -> None:
    import tomllib

    from moarch_py.naming import ProjectName
    from moarch_py.options import Database, ProjectOptions
    from moarch_py.pyproject_file import build_pyproject

    options = ProjectOptions.with_defaults(ProjectName.parse("demo-api"), Database.POSTGRES)
    existing = '[project]\nname = "demo-api"\n\n[tool.uv]\npackage = false\n'

    document = tomllib.loads(build_pyproject(existing, options, python_version="3.12"))

    assert "uv" not in document["tool"]


def test_init_keeps_the_other_uv_settings() -> None:
    import tomllib

    from moarch_py.naming import ProjectName
    from moarch_py.options import Database, ProjectOptions
    from moarch_py.pyproject_file import build_pyproject

    options = ProjectOptions.with_defaults(ProjectName.parse("demo-api"), Database.POSTGRES)
    existing = '[project]\nname = "demo-api"\n\n[tool.uv]\npackage = false\nnative-tls = true\n'

    document = tomllib.loads(build_pyproject(existing, options, python_version="3.12"))

    assert document["tool"]["uv"] == {"native-tls": True}
