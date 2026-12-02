"""`init` when `uv add` fails: the project must still be one `doctor` and `update` can read."""

from pathlib import Path

import pytest

from moarch_py import commands
from moarch_py.commands import InitRequest, run_init
from moarch_py.manifest import ProjectManifest, hash_content
from moarch_py.options import Database
from moarch_py.uv_runner import CommandFailedError


def _uv_add_always_fails(command: list[str], *, cwd: Path) -> str:
    raise CommandFailedError(command, "No solution found when resolving dependencies")


def test_a_failed_uv_add_still_leaves_the_manifest_that_records_what_was_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(commands, "uv_version", lambda: "0.12.11")
    monkeypatch.setattr(commands, "run", _uv_add_always_fails)
    request = InitRequest(
        name="shop-api",
        take_defaults=True,
        database=Database.POSTGRES,
        dry_run=False,
        force=False,
        install=True,
    )

    with pytest.raises(SystemExit):
        run_init(request)

    root = tmp_path / "shop-api"
    manifest = ProjectManifest.load(root)
    assert manifest is not None
    assert manifest.files, "the manifest records no file"
    for path, recorded_hash in manifest.files.items():
        written = (root / path).read_text(encoding="utf-8")
        assert recorded_hash == hash_content(written), path
