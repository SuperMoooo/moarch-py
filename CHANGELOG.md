# Changelog

## 2.1.2 — 01/01/2027

- **Every guide starts with a short version for everyone**: what the part is
  for, with one everyday example. The technical part follows, in tables and
  steps instead of long paragraphs. This covers the README and everything in a
  generated project's `docs/`.
- In an existing project, `moarch-py update docs` refreshes the guides you have
  not edited. The code does not change.

## 2.1.1 — 01/01/2027

- **New: `-h` shows the help** of every command, like `--help`.

Security fixes in generated projects:

- **An unverified account goes to the proven owner of its address**
  (docs/adr/0014). Someone could register with your address, wait for you to
  sign in with Google or Apple, and stay in the account. Their password,
  sessions and access tokens now stop working.
- **A Google Play receipt cannot point at another purchase.** The receipt and
  product went into Google's URL as sent, so one purchase could unlock other
  accounts and dearer products.
- **An unset `ENVIRONMENT` means production.** It meant `local`, where the
  public placeholder `JWT_SECRET` is accepted. docker-compose sets `local`.
- **Sentry gets no request bodies, local variables or SQL parameters.** They
  held passwords and reset codes. Database errors no longer print their
  parameters either, unless `DATABASE_ECHO` is on.
- **An idempotency key belongs to the user, not to their access token**, so a
  retry after a token refresh no longer runs the write again. Answers of
  `/auth/` endpoints, which carry tokens, are never stored, and answers older
  than 24 hours are deleted.
- **`create module` and `create capability` ask for a signed-in caller** in a
  project with sign-in. `--public` leaves the endpoints open. Any signed-in
  user can still change any row: filter by `user.id` where rows have an owner.

In an existing project:

1. Run `moarch-py update`. It brings the `ENVIRONMENT`, Sentry and idempotency
   fixes to files you have not edited. Set `ENVIRONMENT` wherever the app runs
   without one.
2. With idempotency, create a migration for its new index, and delete the stored
   answers once, because they may hold tokens: `DELETE FROM idempotency_keys`.
3. `update` never changes a module, so bring these over by hand from a new
   project: `modules/users/` (then a migration for `users.token_version`),
   `modules/purchases/verifiers.py`, and `user: CurrentUser` in the routers of
   modules you created.
4. If you used Sentry, delete the events of failed `/auth/` requests. Consider
   the passwords in them exposed.

## 2.1.0 — 01/01/2027

The endpoints every mobile app asks for, matching the Flutter moarch 13.1.0.

- **New: remote config** (`create service remote-config`). `GET
  /config/maintenance`, `/app-version`, `/flags` and `/app-info` answer from
  the database, and `python -m app.modules.remote_config.edit set maintenance
  active=true` changes them without a deploy (docs/adr/0013).
- **New: zero-tap sign-in** (`create auth --zero-tap`), which Google Play
  requires from April 2027: the user's next Android phone opens signed in. Set
  `RESTORE_KEY_DOMAIN` and `ANDROID_CERTIFICATE_FINGERPRINTS` to turn it on.
- **New auth endpoints**: `POST /auth/password/change`, `PATCH /auth/me`,
  `POST /auth/logout/all` and, with email, `POST /auth/email/change`. `GET
  /auth/me` also says whether the user `has_password`.
- **Emails are HTML with a text version**, from Jinja files in `app/emails/`
  the project owns, in the app's name and `EMAIL_BRAND_COLOR`.
- **Every emailed code is 6 digits, and nothing is a link.** `EMAIL_CODE_LENGTH`
  makes it longer. A code works for 15 minutes, for one account, for 5 tries; an
  account gets 5 an hour for each purpose. `POST
  /auth/password/reset` takes `{email, code, password}`, and the app verifies
  an address with `POST
  /auth/email/verify`, which replaces `GET /auth/email/verify`, and
  `EMAIL_VERIFICATION_URL` and `PASSWORD_RESET_URL` are gone.
- **Signing out ends the whole session**: refresh tokens, push token and
  restore key. A signed-out phone used to keep getting pushes
  (docs/adr/0012). `POST /auth/logout` no longer reads a `refresh_token`.
- **`POST /auth/password/forgot` no longer tells by its timing** whether an
  address has an account: the email goes out after the answer.
- **Every preset ticks remote config and zero-tap sign-in.**

Auth changes reach new projects only. In a project whose `users` module is
from before 2.1.0, options that add sign-in code stop and say so, and `update`
leaves that module alone. Remote config can be added to any project.

## 2.0.1 — 29/12/2026

- **Generated workflows use current actions**: `actions/checkout` 7.0.1 and
  `astral-sh/setup-uv` 10.4.2, which no longer run on the deprecated Node 20.
  In an existing project, run `moarch-py update`.
- **Newer minimum versions** of moarch-py's own dependencies: `pyyaml` 6.0.5,
  `tomlkit` 0.15.3 and `typer` 0.29.5.

## 2.0.0 — 29/12/2026

A module is organised by what it does (docs/adr/0011). Nothing moves in an
existing project, and its modules keep working.

- **`create module` writes folders.** `public.py`, `models.py`, `repository.py`
  and `router.py` stay at the top of the module; the endpoints, schemas,
  service and mocks go in `crud/`. The tests have the same folders.
- **New: `create capability <module> <name>`.** `create capability orders
  refunds` adds `refunds/` with an example endpoint at
  `/api/v1/orders/refunds`, its service, schemas, mocks and test, mounted so
  that `/orders/{order_id}` does not catch its path. It works on modules from
  earlier versions too.
- **Auth's `users` module is split the same way** in new projects: `sign_in/`,
  `refresh/`, `social/`, `email/` and `push/`. The routes are the same.
- **In a project whose `users` module predates this**, the commands that add
  sign-in code (`create auth --google`, `create security lockout`, `create
  service email` or `push`…) stop and say so, because the new files would not
  import. `update` leaves that module and its tests alone.
- **`create model users <name>` works.** The schemas it added to auth's module
  used names the file did not import, so the app did not start.
- **The agent guide knows capabilities**, with a new `moarch-add-capability`
  skill. Run `moarch-py update ai`, then `moarch-py update
  skill-add-capability` and `moarch-py update claude-skill-add-capability`.

## 1.1.0 — 29/12/2026

Commands called wrongly, or in a damaged project, now stop with a message and
change nothing, and generated projects watch their own dependencies. In an
existing project run `moarch-py update`, then `moarch-py update dependency-audit` and
`moarch-py update dependabot` to add the two new files.

- **Projects with CI get Dependabot and an audit.** `.github/dependabot.yml`
  opens one grouped pull request a month for packages, actions and the Docker
  image; `.github/workflows/audit.yml` checks `uv.lock` for known
  vulnerabilities every week and whenever it changes.
- **Generated workflows are hardened**: actions are pinned to a commit, and the
  workflow token can only read the repository.
- **Shell completion**: `moarch-py --install-completion`.
- **Python 3.14** is tested and supported.
- **`SECURITY.md`** says how to report a vulnerability.

- **`--force` no longer loses uncommitted work.** `init`, `create module` and
  `update` stop when a file they would replace has uncommitted changes; commit
  or stash them first. Scripts that force over a dirty tree need that step.
- **`create module --force` cannot replace an option's module.**
  `create module users --force` used to overwrite the sign-in code.
- **`init` in an existing project keeps its packages.** With `--no-install` it
  dropped the dependencies already in `pyproject.toml`. It also needs `--force`
  now to replace your own `[tool.ruff]`, `[tool.mypy]`, pytest, hatch,
  import-linter or build settings.
- **Names that generated broken code are refused**: `classes`, `strings`, a
  module called `sessions` or `fields`, Windows device names such as `con`, and
  a model class another module already defines.
- **`--dry-run` reports conflicts** and exits 1 where the real run would.
- **Clear messages instead of tracebacks** for a damaged `.moarch-py.yaml`, a
  file that is missing, not UTF-8 or not valid TOML, and names with brackets.
- **`create` refuses a project a newer moarch-py wrote**, as `update` did.
- **Security:** on Windows, a `uv` or `git` program lying in the current folder
  is never run; no command writes generated files through a link that leaves the
  project; and `init` refuses your home folder.

## 1.0.0 — 23/12/2026

Generated code moves from `src/<name>/` to `app/` (docs/adr/0010).

- **One layout: `app/`.** `init` writes the code to `app/` and every import
  reads `from app...`, whatever the project is called; `uvicorn
  app.main:app`, `fastapi dev app/main.py` and `mypy app` replace their
  `src/<name>` forms. `pyproject.toml` names `app` as the wheel's package and
  as import-linter's root package. The project's name still names the
  distribution, the database and the docs.
- **`create module`, `create model`, `update` and `doctor` look in `app/`.**
  `doctor` reports a project still on `src/<name>/` and lists the steps to
  move it: move the folder, rename the imports, point `pyproject.toml`,
  Alembic, Docker and CI at `app`.
- **`.moarch-py.yaml` records `name`** (the project's name in snake case)
  instead of `package`; a manifest from before 1.0.0 is read the same way.

## 0.6.0 — 22/12/2026

Cursor pagination, and four fixes found scaffolding into an existing
`uv init` folder inside a monorepo. Run `moarch-py update` to get
`core/pagination.py`, its test and the new `BaseRepository.list_after`.

- **Lists can page by cursor.** `init --pagination cursor` (or the new wizard
  question) makes every `create module` list answer `?cursor=&limit=` with
  `{items, next_cursor}`, so infinite scroll never skips or repeats a row
  added between pages. `create module <name> --pagination offset|cursor`
  overrides the project's choice for one module. Offset stays the default,
  and projects made before 0.6.0 keep it.
- **Every project gets both reads.** `BaseRepository.list_after` reads the
  rows after an id; `core/pagination.py` encodes and decodes the opaque cursor;
  a forged cursor answers `400 invalid_cursor` (`InvalidCursorError`).
- **`init` in a `uv init` folder imports its package.** The
  `[tool.uv] package = false` that `uv init` writes is removed; with it,
  `src/<package>` was never installed and every test failed to import.
- **Printed commands keep their extras.** When `uv add` failed, the command
  moarch-py printed to run by hand had lost `[standard]`, `[asyncio]` and the
  other extras (read as terminal markup); it now prints them as they are.
- **The import contract uses import-linter's current keys**
  (`ignored_imports`, `unmatched_ignored_imports_alerting`), which silences
  its deprecation warnings; generated projects now ask for
  `import-linter>=2.18`. Existing projects can rename the two keys in
  `pyproject.toml` by hand.

## 0.5.3 — 04/12/2026

Generated projects carry almost no comments. Run `moarch-py update` to
refresh the files you have not edited; nothing they do has changed.

- **Comments cut to the facts the code cannot say.** Module docstrings,
  comments that repeated the code and design notes are gone; what is left is
  one line each, for a platform or library quirk, a workaround, or an anchor
  such as `# moarch:routers`. Docstrings on public classes and functions are
  one line; private functions have none.
- **The agent guide teaches the same rule.** `AGENTS.md` ("Comments near
  zero") and the `make-readable` skill now tell agents to delete a comment
  that restates the code, turn one that explains it into a name, move a
  design note to `docs/`, and keep only the one-line facts above.

## 0.5.2 — 01/12/2026

Four fixes to what generated projects do. Run `moarch-py update` to get the
new files and the template changes you have not edited.

- **Forwarded addresses are trusted only from your proxy.** The Dockerfile no
  longer starts uvicorn with `--forwarded-allow-ips "*"`, which let any client
  write its own address into `X-Forwarded-For` and walk around the rate
  limit. uvicorn now reads `FORWARDED_ALLOW_IPS` itself and trusts only
  `127.0.0.1` until you set it to the address of the load balancer or web
  server in front (`.env.example` and `docs/SECURITY.md` say how). Until you
  do, every request behind a proxy counts as the proxy's, so all users share
  one rate-limit budget. Set it before deploying behind a proxy such as a
  moarch-web app.
- **Readable operation IDs.** The OpenAPI operation ID is the route
  function's name (`list_orders`), not `list_orders_api_v1_orders_get`, so a
  client generated from `openapi.json` gets `listOrders`. A new
  `tests/test_openapi.py` fails if two functions share a name. Clients you
  already generated change their function names when you regenerate them.
- **`init` writes the manifest before `uv add`.** When `uv add` failed, the
  command stopped with the files written but no `.moarch-py.yaml`, so
  `doctor` and `update` could not read the project. The manifest is now
  written first, and again after ruff has formatted the files.
- **One error shape.** Validation errors (422) and `HTTPException`s, including
  FastAPI's own 404 for an unknown path and 405 for a wrong method, answer as
  `{"error": {"code", "message"}}` like every other error: `validation_error`
  with a `fields` list of `{loc, message}`, and `http_<status>`. Headers such
  as `WWW-Authenticate` and `Allow` are kept. FastAPI's `{"detail": ...}` is
  gone from these responses, so a client that read `detail` must read `error`
  (`tests/test_errors.py` holds the shape).

## 0.5.1 — 28/11/2026

- `moarch-py update` no longer calls freshly generated files "can be
  refreshed" with ruff 0.17. It formats the templates in a scratch folder
  that now holds the whole rendered project, not only the files it compares:
  ruff only sorts `<package>.db.models` as your own code when `db/models.py`
  is there (`tests/conftest.py`, `migrations/env.py`), and it now formats the
  Python examples inside Markdown (`.agents/skills/moarch-make-readable`).
  `doctor --fix` restores files the same way.
- `moarch-py release bump --changelog` no longer writes uv's sync line
  (`+ demo-api==0.2.0 (from file://...)`) as the version heading. It reads
  the new version from `pyproject.toml` after uv bumps it.

## 0.5.0 — 28/11/2026

**`update`, `doctor` and `release bump`**, with the Flutter moarch's grammar.

- `moarch-py update [name|group]` refreshes every generated file you have not
  edited from the current templates. A file you edited whose template also
  changed *needs review*: it is listed, shown with `--diff`, and overwritten
  only with `--force`; `update` exits 1 while one is left. Files new in this
  version are listed (`moarch-py update <slug>` adds one), and files moarch-py
  no longer generates are listed for you to delete. `--list` shows every name
  and group; `--dry-run` writes nothing. It leaves `pyproject.toml`,
  `api/v1/router.py`, `db/models.py` and every module's files alone, since
  `create` adds lines to them (docs/adr/0009), and it needs the project's
  environment (`uv sync`) to format like the project before comparing.
- `moarch-py doctor [--fix]` checks the manifest, deleted generated files,
  modules without a folder, lost `# moarch:` anchors, `.env`, the packages
  each option needs, `uv.lock` and the import-linter contract. `--fix`
  restores deleted generated files, copies `.env.example`, `uv add`s missing
  packages and runs `uv lock`; the rest is reported with the step to take.
  Exits 1 while a problem is left.
- `moarch-py release bump <major|minor|patch> [--changelog]` raises the
  version in `pyproject.toml` with uv and, with `--changelog`, adds a dated
  entry to `CHANGELOG.md`. It works in any uv project and never commits or tags.
- `update` and `doctor --fix` refuse a project last written by a newer moarch-py.

**In generated projects:** `AGENTS.md` lists the three commands and says how
to handle a file that needs review. The `moarch-add-module` skill spells out
its placeholders: `find_<singular>` (`find_order` in `orders`) and
`sample_<module>()` (`sample_orders()`), which had both been written `<name>`.
To get both in an existing project: `uv tool upgrade moarch-py`, then
`moarch-py update ai`.

moarch-py's own agent guide (`AGENTS.md`, the `add-template` skill) now lists
`create observability` among the commands that add options, and states the
`python -m` rule and the catalog-predicate form without contradicting itself.

## 0.4.0 — 27/11/2026

**Observability.**

- Every project: an `X-Request-ID` per request (the caller's when it is well
  formed, a new one otherwise), returned in the response, on every log line
  and carried into the tasks the request sends; one access line per request
  from `<package>.access`; `LOG_FORMAT=text|json` (docker-compose sets `json`);
  `docs/OBSERVABILITY.md`. `/health/ready` checks the broker when there is a
  worker, and reports each check by name.
- A new *Observability* checklist holds tracing, Sentry and metrics (moved
  from Services; the keys are unchanged, so manifests keep working), and
  `create observability <tracing|sentry|metrics|all>`. `create service
  tracing|sentry|metrics|observability` still works.
- Tracing puts `trace_id` and `span_id` on log lines; with a worker, tasks
  join the trace of the request that sent them (`taskiq[opentelemetry]`);
  with Docker, docker-compose runs Grafana's `otel-lgtm`, which scrapes
  `/metrics` when metrics are on (`docker/prometheus.yaml`).
- Sentry tags each error with its request ID.
- Projects generated before this have no `core/request_id.py`,
  `docs/OBSERVABILITY.md` or the new anchors in `logging.py`, `health.py` and
  `worker/broker.py`: `create observability` then stops at the first missing
  one and prints the snippet to paste.

## 0.3.0 — 26/11/2026

**Presets, auth, security, background tasks, realtime and services.**

- `init --preset <fintech|ecommerce|social|health|field|content|mvp>`, and a
  first "What are you building?" question: the checklists open pre-ticked for
  that kind of app, with the options it needs locked on.
- Four new checklists after *What to generate*: Auth, Security, Background &
  realtime (after a broker question, `--broker none|rabbitmq|redis`) and
  Services. An option that needs another ticks it, `(needed by …)`.
- `create auth [--no-refresh] [--google] [--apple]`: a `users` module
  matching the Flutter moarch's REST auth client, argon2id passwords, a
  configurable password policy, HS256 access tokens, rotating refresh tokens
  with reuse detection, Google and Apple sign-in by ID token, and with email,
  verification and password reset.
- `create security <rate-limit|audit-log|idempotency|headers|lockout>`.
- `create worker [--broker redis|rabbitmq] [--schedule]`: taskiq worker and
  scheduler, in docker-compose too.
- `create realtime <websockets|sse>`: a Redis pub/sub broadcaster feeding
  `/ws` and `/events`.
- `create service <email|cache|storage|push|moderation|purchases|tracing|sentry|metrics|observability>`.
- The endpoints the Flutter moarch's services call: device integrity
  (`create security integrity`: a single-use challenge, Play Integrity checked
  with Google, App Attest a 503 until implemented), report & block
  (`create service moderation`) and purchases (`create service purchases`:
  Google Play receipts verified and acknowledged, one purchase per account).
  The `fintech`, `social` and `content` presets tick them, as in Flutter.
- Lockout counts per account **and** client IP, so nobody can lock out an
  account that is not theirs; a ceiling of failures across all IPs within an
  hour still locks the account (docs/adr/0007).
- FCM, Play Integrity and Play billing call Google as one service account
  (`GOOGLE_SERVICE_ACCOUNT_FILE`, `core/google_service_account.py`).
- Sentry is configured for sentry-sdk 3 (`data_collection`).
- Each part writes its guide in `docs/` and its rules into `AGENTS.md`.

Shared files (`main.py`, `config.py`, `docker-compose.yml`, `.env.example`,
`conftest.py`, `README.md`, `AGENTS.md`) get new `# moarch:` anchors, where
every option adds its lines, whether at `init` or later with `create`.
`docker-compose.yml` now shares one `x-app` block between the API and any
worker, and every service restarts on failure. SQLite connections enforce
foreign keys, so `ON DELETE CASCADE` works in the tests too. `.moarch-py.yaml`
records the broker.

**Existing projects:** the `create` commands for the new options need the new
anchors, so they work on projects made with this version. On an older
project, a missing anchor stops the command before it writes anything and
prints the lines to paste by hand.

## 0.2.2 — 22/11/2026

**Stricter typing in new projects.** Their Ruff config adds `ANN` (every
function annotated; `ANN401` bans `Any`) and `PGH` (no blanket
`# type: ignore` or `# noqa` without a code), on top of `mypy --strict`.
Every template passes them. `update` does not rewrite `pyproject.toml`, so
for an existing project add `"ANN", "PGH"` to `[tool.ruff.lint] select`
by hand and fix what `ruff check` then reports.

moarch-py's own code now runs `mypy --strict` over `src/` and `tests/` in
CI, with the same Ruff rules.

## 0.2.1 — 21/11/2026

**Mock responses:** every module gets `mocks.py`: sample data and a
`<Name>MockService` that answers like the real service, stores nothing and
needs no database. `MOCK_RESPONSES=true` (a new `Settings` field, refused in
production) switches every module to it, and every response then carries
`X-Mock-Response: true`. Each module gets `test_<name>_mocks.py`, and
`conftest.py` a `mock_client` fixture. Projects made before this need the
`mock_responses` setting in `core/config.py` before `create module`.

## 0.2.0 — 21/11/2026

Generated projects are now **modular monoliths**.

- `moarch-py create module <name>` replaces `create feature` (kept as a hidden
  alias). It writes `src/<pkg>/modules/<name>/` and `tests/modules/<name>/`.
- Each module gets `public.py`: the only file other modules may import. It hands
  out schemas and read functions (`find_<name>`), never models, and has its own
  tests.
- New projects get an import-linter `independence` contract in `pyproject.toml`
  (wildcards, so new modules need no config), `import-linter` as a dev
  dependency, a "Module boundaries" CI step and a `lint-imports` pre-commit hook.
- The AI guide teaches the module rules: `moarch-add-module` replaces
  `moarch-add-feature`, and `AGENTS.md`, `docs/ARCHITECTURE.md`, review,
  explain and write-tests cover `public.py` and `lint-imports`.
- `moarch-py create model <module> <name>` (the Flutter moarch's grammar): adds
  another model to an existing module (its class, Create/Update/Read schemas
  and repository, at new `# moarch:` anchors in that module's files),
  registers it in `db/models.py` and writes a repository test. No service or
  router: the module decides how it is used.
- `.moarch-py.yaml` records `modules:`; a 0.1.0 manifest's `features:` is still
  read.

**Breaking for 0.1.0 projects:** their code stays in `features/`, while new
modules go to `modules/`, and they have no import-linter contract. Move
`features/<name>/` to `modules/<name>/` (and the imports in `api/v1/router.py`
and `db/models.py`), or keep creating with 0.1.0.

## 0.1.0 — 21/11/2026

First version.

- `moarch-py init [name]`: interactive wizard (database; migrations, Docker,
  CI, pre-commit, AI guide), `--all`, `--db`, `--dry-run`, `--no-install`,
  `--force`. Runs `uv add`, formats with Ruff, starts a git repository and
  writes `.moarch-py.yaml`.
- `moarch-py create feature <name>`: model, schemas, repository, service,
  router, dependencies and API tests, registered at the `# moarch:` anchors.
- Generated projects: Python 3.12, FastAPI, SQLAlchemy 2 async, Alembic,
  pydantic-settings, multi-stage uv Dockerfile, docker-compose, GitHub
  Actions, pre-commit, Ruff (CLI, pre-commit, CI and VS Code on save), mypy
  strict, pytest on in-memory SQLite.
- AI agent guide: `AGENTS.md`, `CLAUDE.md` and six skills (add-feature,
  write-tests, fix-bug, review, make-readable, explain).
