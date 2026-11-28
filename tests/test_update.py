"""`moarch-py update`: which files it refreshes, which it shows, and which it leaves alone."""

from pathlib import Path

import pytest

from moarch_py.catalog import CATALOG
from moarch_py.commands import UsageError, select_specs
from moarch_py.manifest import hash_content
from moarch_py.naming import ProjectName
from moarch_py.options import CHECKLIST, Broker, Database, ProjectOptions, default_keys
from moarch_py.refresh import FileCheck, FileStatus, classify, files_to_write
from moarch_py.scaffold import is_left_to_create, plan_project, render_catalog
from moarch_py.specs import ScaffoldSpec

NAME = ProjectName.parse("shop-api")
WRITTEN = "print('as moarch-py wrote it')\n"
TEMPLATE_NOW = "print('as the template renders it now')\n"
EDITED = "print('as the owner changed it')\n"


def test_an_untouched_file_whose_template_changed_is_refreshed() -> None:
    status = classify(expected=TEMPLATE_NOW, current=WRITTEN, recorded_hash=hash_content(WRITTEN))
    assert status is FileStatus.REFRESHABLE


def test_an_edited_file_whose_template_changed_needs_review() -> None:
    status = classify(expected=TEMPLATE_NOW, current=EDITED, recorded_hash=hash_content(WRITTEN))
    assert status is FileStatus.NEEDS_REVIEW


def test_an_edited_file_whose_template_did_not_change_is_kept() -> None:
    status = classify(expected=WRITTEN, current=EDITED, recorded_hash=hash_content(WRITTEN))
    assert status is FileStatus.EDITED


def test_a_file_matching_its_template_is_up_to_date_even_with_crlf() -> None:
    status = classify(
        expected=WRITTEN,
        current=WRITTEN.replace("\n", "\r\n"),
        recorded_hash=hash_content(WRITTEN),
    )
    assert status is FileStatus.UP_TO_DATE


def test_a_file_never_recorded_that_differs_is_left_for_review() -> None:
    assert classify(expected=TEMPLATE_NOW, current=EDITED, recorded_hash=None) is (
        FileStatus.NEEDS_REVIEW
    )


def test_a_recorded_file_that_is_gone_is_deleted_and_an_unrecorded_one_is_new() -> None:
    recorded = hash_content(WRITTEN)
    assert classify(expected=WRITTEN, current=None, recorded_hash=recorded) is FileStatus.DELETED
    assert classify(expected=WRITTEN, current=None, recorded_hash=None) is FileStatus.NEW


def _check(slug: str, status: FileStatus) -> FileCheck:
    return FileCheck(f"{slug}.py", slug, status, TEMPLATE_NOW, WRITTEN)


def test_only_untouched_files_are_written_unless_forced() -> None:
    checks = [
        _check(slug, status)
        for slug, status in [
            ("refreshable", FileStatus.REFRESHABLE),
            ("review", FileStatus.NEEDS_REVIEW),
            ("edited", FileStatus.EDITED),
            ("new", FileStatus.NEW),
        ]
    ]
    assert [check.slug for check in files_to_write(checks, force=False, named_slug=None)] == [
        "refreshable"
    ]
    forced = files_to_write(checks, force=True, named_slug=None)
    assert [check.slug for check in forced] == ["refreshable", "review"]


def test_a_new_file_is_added_only_when_named() -> None:
    checks = [_check("new", FileStatus.NEW)]
    assert files_to_write(checks, force=True, named_slug=None) == []
    assert files_to_write(checks, force=False, named_slug="new") == checks


@pytest.mark.parametrize(
    "keys",
    [default_keys(), {option.key for option in CHECKLIST}],
    ids=["defaults", "every-option"],
)
def test_the_fresh_render_is_what_init_writes(tmp_path: Path, keys: set[str]) -> None:
    options = ProjectOptions.from_checklist(NAME, Database.POSTGRES, keys, broker=Broker.REDIS)
    plan, _ = plan_project(tmp_path, options, uv_version="0.12.11")
    rendered = render_catalog(options, uv_version="0.12.11")
    catalog_paths = {spec.path_for("shop_api") for spec in CATALOG if spec.when(options)}
    assert set(rendered) == catalog_paths
    assert rendered == {path: plan.files[path] for path in catalog_paths}


def test_the_files_create_module_adds_to_are_left_to_create() -> None:
    assert is_left_to_create("src/shop_api/api/v1/router.py", "shop_api")
    assert is_left_to_create("src/shop_api/db/models.py", "shop_api")
    assert is_left_to_create("src/shop_api/modules/users/models.py", "shop_api")
    assert not is_left_to_create("src/shop_api/main.py", "shop_api")
    assert not is_left_to_create("AGENTS.md", "shop_api")


def _project_specs() -> list[ScaffoldSpec]:
    options = ProjectOptions.with_defaults(NAME, Database.POSTGRES)
    return [spec for spec in CATALOG if spec.when(options)]


def test_a_name_picks_one_file_by_slug_or_a_whole_group() -> None:
    specs = _project_specs()
    by_slug = select_specs(specs, specs[0].slug)
    assert [spec.slug for spec in by_slug] == [specs[0].slug]
    ai_group = select_specs(specs, "ai")
    assert len(ai_group) > 1
    assert {spec.group for spec in ai_group} == {"ai"}
    assert select_specs(specs, None) == specs


def test_an_unknown_name_points_at_the_list() -> None:
    with pytest.raises(UsageError, match="update --list"):
        select_specs(_project_specs(), "no-such-file")


def test_a_name_the_project_does_not_have_says_so() -> None:
    options = ProjectOptions.with_defaults(NAME, Database.POSTGRES)
    absent = next(spec for spec in CATALOG if not spec.when(options))
    with pytest.raises(UsageError, match="does not have"):
        select_specs(_project_specs(), absent.slug)
