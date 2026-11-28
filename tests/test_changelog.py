"""The entry `release bump --changelog` adds to CHANGELOG.md."""

from datetime import date

from moarch_py.changelog import add_entry

DAY = date(2026, 11, 28)


def test_a_missing_changelog_starts_with_its_title_and_the_entry() -> None:
    assert add_entry(None, "0.2.0", DAY) == "# Changelog\n\n## 0.2.0 — 28/11/2026\n\n- \n"


def test_the_new_entry_goes_above_the_older_ones() -> None:
    existing = "# Changelog\n\n## 0.1.0 — 01/11/2026\n\n- First release.\n"
    assert add_entry(existing, "0.2.0", DAY) == (
        "# Changelog\n\n## 0.2.0 — 28/11/2026\n\n- \n\n## 0.1.0 — 01/11/2026\n\n- First release.\n"
    )


def test_a_version_that_already_has_an_entry_is_not_added_twice() -> None:
    existing = "# Changelog\n\n## 0.2.0 — 27/11/2026\n\n- Done.\n"
    assert add_entry(existing, "0.2.0", DAY) == existing


def test_a_changelog_without_a_title_gets_the_entry_first() -> None:
    assert add_entry("## 0.1.0\n", "0.2.0", DAY) == "## 0.2.0 — 28/11/2026\n\n- \n\n## 0.1.0\n"
