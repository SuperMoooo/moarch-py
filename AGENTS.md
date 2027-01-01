# AGENTS.md

Guidance for coding agents (Claude Code, Codex, Cursor, Copilot, Gemini CLI)
working in this repository. `CLAUDE.md` imports this file; step-by-step
procedures for the common changes are in `.agents/skills/` (see
[Skills](#skills)).

## What this is

`moarch-py` (PyPI) is a Python CLI that scaffolds **modular-monolith FastAPI
projects** on uv, SQLAlchemy 2 async, Alembic and Pydantic v2. It is the
Python sibling of the Flutter CLI
(`moarch`, https://pub.dev/packages/moarch) and **must keep the same command grammar**:
`init`, `create <thing>`, `update [name|group]`, `doctor [--fix]`,
`release bump`, with `--all`, `--preset`, `--dry-run`, `--list`, `--diff`,
`# moarch:<anchor>` comments and a `.moarch-py.yaml` manifest. Before naming a
command or flag, check the Flutter README and reuse its word. One deliberate
difference: here a business area is a **module** (`create module`), because
generated projects are modular monoliths; `create feature`, the Flutter word,
stays as a hidden alias. `create capability` has no Flutter counterpart: it adds
a folder inside a module.

Every file the CLI generates is a **Jinja template** in
`src/moarch_py/templates/`. Editing a template changes what other people's
projects get, so treat template text as production code.

## Commands

```bash
uv sync
uv run python -m pytest                          # fast suite (every option combination, no network)
uv run python -m pytest -m scaffold              # generates real projects and runs their checks (slow)
uv run python -m pytest tests/test_scaffold.py -k module
uv run python -m ruff format .
uv run python -m ruff check .
uv run python -m moarch_py <args>                   # run this checkout's CLI
uv tool install --editable .           # install this checkout as `moarch-py`
```

Behind a TLS-intercepting proxy, uv needs `UV_SYSTEM_CERTS=1`.

**Run tools as `python -m <tool>`, never the `.venv/Scripts/*.exe` launchers**
(`uv run python -m pytest`, not `uv run pytest`). On the maintainer's Windows machine, AVG's
Auto-Sandbox sandboxes every such launcher and can freeze the PC; `python.exe`
is not flagged.

## Architecture

`cli.py` (Typer) → `commands.py` (disk, uv, git, output) → `scaffold.py`
(pure: options → `FilePlan`) → `render.py` (Jinja) + `catalog.py`.

- **Generation is pure.** `scaffold.plan_project` / `plan_module` return a
  `FilePlan` (path → content) and never touch disk or run processes. That is
  what makes `--dry-run` exact and lets `tests/test_scaffold.py` render every
  option and combination in a few seconds. Side effects live only in `commands.py`.
- **Plan, check, then write.** `FilePlan.write` checks every conflict before
  writing the first file, so a failed command leaves nothing half-written.
  `plan.edit()` marks an intended change to an existing file (an anchor
  insert), which is never a conflict.
- **Project files go through `project_files.py`.** Its reads turn a missing,
  non-UTF-8 or invalid file into a `ProjectFileError`, and its writes refuse a
  path that leaves the project. A command that writes loads the manifest with
  `scaffold.load_writable_manifest`. Run tools with `uv_runner.run`, which
  never picks a program from the current folder.
- **The catalog is the registry.** `catalog.CATALOG` lists every file `init`
  writes as a `ScaffoldSpec` (slug, path, template, group, `when`). **A new
  generated file is a template plus a catalog entry**; miss the entry and it
  is never written, and `update` can never refresh it. Slugs are unique
  (tested).
- **Options beyond "What to generate" reach shared files only through anchors.**
  `option_catalog.py` lists, per option, the files it owns (`_file`) and the
  snippets it adds to shared files (`_insert`, an `AnchorInsert`).
  `scaffold.plan_options(previous, options)` is the one planner: `init`
  passes no previous options, `create auth` / `security` / `worker` /
  `realtime` / `service` / `observability` pass the project's current ones, so adding an option
  later ends exactly like ticking it at `init` (`tests/test_options.py`
  checks that for every option). Rules that keep this true: a template never
  uses `{% if options.<x> %}` for an option that can be added later; what
  depends on a *second* option is a snippet whose `when` needs both; and an
  optional part of sign-in is a `Protocol` in `users/parts.py`, set in
  `dependencies.build_auth_parts` (docs/adr/0006).
- **Options are one dataclass.** `options.ProjectOptions` holds every
  answer; `options.CHECKLIST` is the wizard's checklist. A new checklist
  option is a field there, a `ChecklistOption`, and `when=` predicates in the
  catalog; the combination test picks it up on its own.
- **Anchors.** `file_plan.insert_at_anchor` inserts above a
  `# moarch:<name>` line with its indentation, idempotently; a missing anchor
  raises `AnchorNotFoundError` carrying the snippet to paste by hand.
- **Dependencies are not pinned here.** `dependencies.py` lists names;
  `init` runs `uv add`, which writes the newest compatible versions as lower
  bounds and the exact ones to `uv.lock`.
- **The manifest** (`manifest.py`, `.moarch-py.yaml`) records each generated
  file's hash *after* ruff formats it, so `update` can tell untouched files
  from edited ones.
- **`update` and `doctor` decide purely, then act.** `scaffold.render_catalog`
  renders every catalog file for the project's options without reading disk
  (a test holds it equal to what `init` writes); `refresh.classify` sorts
  each file into up to date / refreshable / needs review / edited / new /
  deleted; `doctor.py` only reads files and returns `Finding`s. Formatting
  (the project's ruff, in a scratch folder), writing and uv live in
  `commands.py`. `update` never refreshes `api/v1/router.py`, `db/models.py`
  or a module's files (`scaffold.is_left_to_create`, docs/adr/0009). A new
  `# moarch:` anchor that a later `create` needs belongs in
  `doctor._REGISTRY_ANCHORS` / `_MODULE_ANCHORS` unless an `AnchorInsert`
  already names it.
- **Module boundaries are a contract, not a convention.** `pyproject_file`
  writes an import-linter `independence` contract over `<package>.modules.*`
  that ignores only imports of `<package>.modules.*.public`. It uses wildcards,
  so `create module` never edits it. Mind import-linter's syntax: `*` followed
  by `**` in an import expression is rejected; `modules.** -> modules.*.public`
  is the form that works.
- **A module is split by capability** (docs/adr/0011). `plan_module` writes the
  shared files and `crud/`; `plan_capability` adds a folder and mounts its router
  before `crud`'s, whose `/{id}` would match first. A module from before 2.0.0
  is flat (`scaffold.is_flat_module`): `create model` and `create capability`
  support it, anything that would write the new layout into it raises
  `FlatModuleError`. Auth's `users` follows the same layout, so a new sign-in
  file goes in its capability folder, with its `__init__.py` in the catalog.
- **Presets** (`presets.py`) only pre-tick and lock options, as in the Flutter
  moarch; nothing records them (docs/adr/0003).
- **The words** for options, presets, brokers and sign-in are in
  `GLOSSARY.md`; the decisions behind them in `docs/adr/`.
- **Generated projects target Python 3.12** (`scaffold.PYTHON_VERSION`), the
  most used version; `requires-python` is a floor.

## Rules for templates

- Generated code must pass, in the generated project: `ruff format --check`,
  `ruff check` (the rule set in `pyproject_file._ruff_config`), `mypy --strict`
  and its own `pytest`. The `scaffold` tests check exactly that.
- `templates/ci/ci.yml.j2` and `audit.yml.j2` pin the same action commits as this
  repository's `.github/workflows/`; a test fails when Dependabot moves one, and
  the fix is to copy the new pin into the templates.
- `StrictUndefined` is on: a misspelt variable fails the render.
- `${{ }}` (GitHub Actions) and Mako's `${}` go inside `{% raw %}`.
- A literal `{` next to a Jinja expression (an f-string, a path parameter) is
  written `{% raw %}{{% endraw %}`.
- A README or a guide in `docs/` opens with `## In short`: under 200 words, one
  everyday example, no term left unexplained. `## Technical` follows, in tables
  and steps; an option's `guide_*.md.j2` is a `###` part of it that starts with
  what the option is for.
- Generated code follows the rules it teaches (`templates/ai/AGENTS.md.j2`):
  names in the product's words, one job per function, comments near zero (one
  line, only for an outside bug's workaround, a platform or library quirk, a
  regex's format, or a `# moarch:` anchor; a design explanation goes in the
  generated `docs/`), a one-line docstring on every public class and function.

## Code you can read

The same standard applies to this repo's own code: names that say what a
thing is, one job per function, early returns, comments for the why, and a
docstring on every public module, class and function. Follow
`make-readable` for a cleanup pass.

## Done when

```bash
uv run python -m ruff format --check .
uv run python -m ruff check .
uv run python -m pytest
```

pass, and for a template change, `uv run python -m pytest -m scaffold` too (or the
`try-scaffold` skill).

## Every change bumps the version

As in the Flutter moarch, a change ships with its own version, so the
maintainer can tag any commit and publish it:

1. **Bump** with `uv version --bump <major|minor|patch>`; the `release` skill
   says which part. `pyproject.toml` is the one place the version lives.
2. **If the current version is already released** (`git tag -l
   "v$(uv version --short)"` prints a tag), the change gets a new version
   rather than joining that one's entry.
3. **CHANGELOG.md** gets a newest-first `## <version> — <dd/mm/yyyy>` entry for
   the change, or the entry of the not-yet-released version grows.

The tag `v<version>` must name a commit whose `pyproject.toml` says that
version: `release.yml` refuses to publish otherwise.

## Release conventions

- Commits: Conventional Commits 1.0, lower-case types, the command or module
  as scope (`fix(init): …`).
- Branches: `feat/<slug>`, `fix/<slug>`.
- Version and changelog: as in
  [Every change bumps the version](#every-change-bumps-the-version).

## After every change, tell the user

1. **What changed:** the files, and what each change does.
2. **What happens now** when it runs: the path through the code, step by step.
3. **Concepts used:** any Python or library idea the change relies on, one
   sentence and a link to its official docs.
4. **How to see it:** the command to run to watch it work.

When asked how something works, follow `explain`.

## Skills

| Skill | For |
|---|---|
| [`add-template`](.agents/skills/add-template/SKILL.md) | A new generated file or checklist option |
| [`try-scaffold`](.agents/skills/try-scaffold/SKILL.md) | Generate real projects and check they build, lint, type-check and test clean |
| [`release`](.agents/skills/release/SKILL.md) | Bump the version, changelog, publish to PyPI |
| [`make-readable`](.agents/skills/make-readable/SKILL.md) | Clearer names, smaller functions, comments that explain why |
| [`explain`](.agents/skills/explain/SKILL.md) | Teach how this CLI works, step by step, with links |

Claude Code reads `.claude/skills/`, whose files point here.
