# moarch-py

A Python CLI that scaffolds **modular-monolith FastAPI projects** on uv,
SQLAlchemy 2 (async), Alembic and Pydantic v2, with your conventions built in:
modules with enforced boundaries, layers, tests, Docker, CI, Ruff, mypy and an
AI agent guide.

It is the FastAPI sibling of [moarch for Flutter](https://pub.dev/packages/moarch)
and uses the same commands: `init` makes the project, `create` adds to it.

## Install

```bash
uvx moarch-py init my-api          # run once without installing
uv tool install moarch-py          # or install the `moarch-py` command
```

`moarch-py --install-completion` adds Tab completion to your shell.

It needs [uv](https://docs.astral.sh/uv/). Generated projects target
Python 3.12+.

## Quick start

```bash
moarch-py init shop-api            # wizard: database + what to generate
cd shop-api
docker compose up -d db
uv run alembic upgrade head
uv run fastapi dev app/main.py      # http://localhost:8000/docs

moarch-py create module orders     # public.py, model, schemas, repository, service, router, mocks, tests
uv run alembic revision --autogenerate -m "create orders"
uv run alembic upgrade head
uv run python -m pytest
uv run lint-imports                # modules talk only through public.py
```

## Commands

```bash
moarch-py init [name]               # interactive scaffold; no name = the current folder (after `uv init`)
moarch-py init --all                # default structure, no prompts
moarch-py init --db sqlite          # pick the database without the question (postgres | mysql | sqlite)
moarch-py init --preset fintech     # start the checklists from a kind of app (see below)
moarch-py init --broker rabbitmq    # pick the task broker without the question (none | rabbitmq | redis)
moarch-py init --pagination cursor  # how module lists page, without the question (offset | cursor)
moarch-py init --dry-run            # list every file it would write
moarch-py init --no-install         # write the files, skip `uv add`

moarch-py create module <name>      # a module: public.py, model, repository and crud/, registered at the # moarch: anchors
moarch-py create module <name> -p path/to/project --dry-run
moarch-py create module <name> --pagination cursor   # this module pages by cursor, whatever the project's default
moarch-py create module <name> --public       # open endpoints; with sign-in they otherwise need a signed-in caller
moarch-py create capability <module> <name>   # one more thing a module does (orders refunds): its own folder
moarch-py create model <module> <name>   # another model inside a module: class, schemas, repository, test

moarch-py create auth [--no-refresh] [--google] [--apple] [--zero-tap]   # users, sign-in, tokens
moarch-py create security <rate-limit|audit-log|idempotency|headers|lockout|integrity>...
moarch-py create worker [--broker redis|rabbitmq] [--schedule]   # taskiq worker, scheduler
moarch-py create realtime <websockets|sse>...
moarch-py create service <email|cache|storage|push|moderation|purchases|remote-config>...
moarch-py create observability <tracing|sentry|metrics|all>...
moarch-py create service --list     # every name a create command takes (also security, realtime, observability)
```

Every `create <option>` takes `-p <project>`, `--dry-run` and `--no-install`,
and adds exactly what ticking the option at `init` would have.

### Keeping a project current

```bash
moarch-py update                    # refresh every generated file you have not edited
moarch-py update ai                 # one group (update --list shows them all)
moarch-py update readme --diff      # one file: show what a refresh would change
moarch-py update --dry-run          # report only; write nothing
moarch-py update --force            # also overwrite files you edited (your edits are lost)

moarch-py doctor                    # check the manifest, files, anchors, .env, packages, uv.lock, module boundaries
moarch-py doctor --fix              # repair what needs no decision, then check again

moarch-py release bump <major|minor|patch> [--changelog]   # raise the version with uv
```

`update` compares each generated file with what moarch-py last wrote (the
hashes in `.moarch-py.yaml`) and with what the current templates render:

- **untouched**, template changed: refreshed;
- **edited**, template changed: *needs review*, listed and never overwritten
  without `--force`; `update` exits 1 while one is left, so CI can notice;
- **new** in this moarch-py version: listed; `moarch-py update <slug>` adds it;
- no longer generated: listed for you to delete.

It never touches `pyproject.toml`, nor `api/v1/router.py`, `db/models.py` and
the files inside a module, which `create` adds lines to
([ADR 0009](docs/adr/0009-update-leaves-module-registrations-alone.md)). It
needs the project's environment (`uv sync`), because it formats with the
project's own ruff before comparing. Run `git diff` after an update, before
committing.

`release bump` works in any uv project and never commits or tags.

### What a command refuses

A refused command says why, exits 1 and leaves the project as it was:

- `--force` stops while a file it would replace has changes git does not have;
  commit or stash them first. Outside a git repository there is no such check.
- `create module` and `create model` reject a name that would generate broken
  code (`classes`, `strings`), a model class the project already has, and a
  module an option wrote (`users` from `create auth`), even with `--force`.
- `create`, `update` and `doctor --fix` do not write to a project a newer
  moarch-py last wrote.
- `init` does not run in your home folder, and needs `--force` to replace
  `pyproject.toml` settings of your own such as `[tool.ruff]`.
- `--dry-run` exits 1 where the real run would stop on an existing file,
  marked `!` in the list.

Coming next, with the same syntax as the Flutter moarch:
`create auth --github`, `create version v2` and `create tests`.

`create feature` still works as a hidden alias of `create module` (its name in
0.1.0, and the Flutter moarch's word).

### Pagination

A module's list endpoint pages one of two ways, chosen at `init`
(`--pagination`, recorded in `.moarch-py.yaml`) and overridable per module
with `create module <name> --pagination`:

- **offset** (the default): `GET /orders?offset=40&limit=20` returns
  `{items, total, offset, limit}`, for numbered pages.
- **cursor**: `GET /orders?cursor=…&limit=20` returns `{items, next_cursor}`;
  send `next_cursor` back for the next page, and stop when it is `null`. Rows
  added between requests are never skipped or repeated, which suits infinite
  scroll. The cursor is opaque (`core/pagination.py`), and a forged one gets
  `400 invalid_cursor`.

Every project's `BaseRepository` has both reads: `list_page` (offset) and
`list_after` (cursor).

## What it generates

```text
shop-api/
├── pyproject.toml · uv.lock · .python-version (3.12) · .env.example · .moarch-py.yaml
├── Dockerfile · .dockerignore · docker-compose.yml      multi-stage uv build, non-root, healthcheck
├── alembic.ini · migrations/                            async env, ruff-formatted revisions
├── .github/workflows/ci.yml                             ruff, mypy, import-linter, pytest, migrations on a real DB, image build
├── .github/workflows/audit.yml                          known vulnerabilities in uv.lock, weekly and when it changes
├── .github/dependabot.yml                               monthly updates of packages, actions and the Docker image
├── .pre-commit-config.yaml                              ruff and import-linter through uv
├── .vscode/                                             Ruff as formatter + linter on save
├── AGENTS.md · CLAUDE.md · .agents/skills/ · .claude/   the AI agent guide
├── docs/ARCHITECTURE.md
├── app/
│   ├── main.py            create_app(): settings, engine, CORS, error handlers, routers
│   ├── core/              config (pydantic-settings), logging, errors (AppError → JSON)
│   ├── db/                Base + naming convention, session, BaseRepository[Model], models registry
│   ├── api/health.py      /health and /health/ready
│   ├── api/v1/router.py   every module router, under /api/v1
│   └── modules/<name>/    public · models · repository · router, and a folder per capability
│       └── crud/          router · schemas · service · dependencies · mocks
└── tests/                 a fresh in-memory database per test; no server needed
```

Each option in the wizard can be switched off: migrations, Docker, CI,
pre-commit, and the AI guide.

## Start from a kind of app

The first question `init` asks is what you are building. **Let me decide**
opens the checklists with the usual defaults. A preset pre-ticks them for that
kind of app and locks the options it cannot do without, shown as
`(required by …)`; everything else stays yours to toggle. Nothing records the
preset: a project only has options.

| Preset | `--preset` | Required | Also ticked | Broker |
| --- | --- | --- | --- | --- |
| FinTech / banking | `fintech` | auth, refresh tokens, lockout, rate limiting, audit log, idempotency, security headers, device integrity | Google, Apple, email, scheduler, tracing, Sentry, metrics | RabbitMQ |
| E-commerce / marketplace | `ecommerce` | auth, idempotency, email | refresh, Google, Apple, rate limiting, headers, cache, storage, push, tracing, Sentry, metrics | Redis |
| Social / community | `social` | auth, storage, WebSockets, report & block | refresh, Google, Apple, email, push, cache, rate limiting | Redis |
| Health / fitness | `health` | auth, refresh tokens, audit log, security headers, lockout | email, push, scheduler, tracing, Sentry, metrics | Redis |
| Field service / delivery | `field` | auth, storage | refresh, push, server-sent events | Redis |
| News / media / content | `content` | auth, cache | refresh, Google, Apple, email, storage, push, server-sent events, purchases | none |
| MVP | `mvp` | auth | refresh, Google, Apple, email | none |

Every preset also ticks zero-tap sign-in and remote config.

Every preset keeps migrations, Docker, CI, pre-commit and the agent guide.
`--preset <slug>` skips the question (and, without a terminal, every other
one too). `--all` cannot be combined with it.

## The options

After *What to generate*, the wizard asks four more checklists. Ticking one
that needs another ticks that too, shown as `(needed by …)`. Anything that
must be shared by every instance of the API (rate limits, realtime fan-out)
keeps its state in one shared Redis, added on its own, never in memory. Each
part writes its guide in `docs/` and its rules into the project's `AGENTS.md`,
and its tests use fakes (fakeredis, an in-memory broker, an email outbox), so
`uv run pytest` still needs no server.

**Auth** (`docs/AUTH.md`): a `users` module whose endpoints match the Flutter
moarch's REST auth client (`/auth/register`, `/login`, `/logout`,
`/logout/all`, `/me` to read, rename and delete, `/password/change`,
`/device-token`). Every sign-in is a session: signing out ends its refresh
tokens, push token and restore key together. argon2id passwords, a password policy in the
settings (NIST SP 800-63B defaults: length, no forced character mix), and 15
minute HS256 access tokens. Protect any endpoint with `user: CurrentUser`
from `users/public.py`.
- *Refresh tokens:* single-use, rotated on every `/auth/refresh`; a reused
  token revokes its whole session.
- *Google and Apple sign-in:* the app's ID token is checked against the
  provider's keys and your client IDs; a verified email links to an existing
  account, an unverified one never does.
- *Zero-tap sign-in:* the user's next Android phone opens signed in, which
  Google Play requires from April 2027. Restore keys are checked with
  [webauthn](https://pypi.org/project/webauthn/); set your domain and signing
  certificate to turn it on.
- With **email**: emailed codes that verify an address, change it or reset a
  password (`/auth/email/…`, `/auth/password/…`), as HTML and text templates in
  `app/emails/`, and `CurrentVerifiedUser`.

**Security** (`docs/SECURITY.md`): rate limiting per client in Redis (tight on
the auth paths), an append-only audit log module (auth events go in it too),
`Idempotency-Key` on writes, security headers with strict CORS in production,
account lockout (423 `account_locked`, with the minutes left), counted per
account *and* client IP so nobody can lock out an account that is not theirs,
with a ceiling across all IPs, and device integrity (`/integrity/challenge`
and `/verify`: Play Integrity checked with Google; App Attest left for you to
implement).

**Background & realtime:** a broker question (`none | rabbitmq | redis`)
gives a [taskiq](https://taskiq-python.github.io/) worker
(`docs/BACKGROUND.md`); *Scheduled tasks* add a scheduler, which purges
expired refresh tokens nightly when there are any. *WebSockets* (`/ws`, the
access token in the first message) and *server-sent events* (`/events`) share
a broadcaster over Redis pub/sub (`docs/REALTIME.md`).

**Services** (`docs/SERVICES.md`): email over SMTP, in HTML and text
(Mailpit in docker-compose), a Redis cache of Pydantic models, file storage on disk or any
S3-compatible bucket (MinIO in docker-compose), push notifications through
FCM's HTTP v1 API, report & block (`/moderation/…`, which both stores require
for user content), purchases (`/purchases/verify`: Google Play receipts
checked and acknowledged, one purchase per account; App Store left for you to
implement), remote config (`/config/maintenance`, `/app-version`, `/flags`,
`/app-info`: what apps read at startup, kept in the database and changed with
one command, without a deploy). FCM, Play Integrity and Play billing share one Google service
account (`GOOGLE_SERVICE_ACCOUNT_FILE`).

**Observability** (`docs/OBSERVABILITY.md`): every project gives each request
an `X-Request-ID` (the caller's, when well formed), returns it, and puts it on
every log line, including the background tasks the request sends; `LOG_FORMAT=json`
writes one JSON object per line with every `extra=` field (docker-compose sets
it), and `/health/ready` checks the broker too when there is a worker. The
*Observability* checklist adds OpenTelemetry tracing (trace IDs on log lines;
a task's spans join the trace of the request that sent it; Grafana's
`otel-lgtm` in docker-compose to look at it, scraping `/metrics` too), Sentry
(errors tagged with the request ID) and Prometheus `/metrics`. Domain events
(Kafka) are a separate, later design (docs/adr/0008).

The endpoints match what the Flutter moarch's services call (`/auth/…`,
`/config/…`, `/integrity/…`, `/moderation/…`, `/purchases/verify`, `/ws`), and its client
reads moarch-py's error body, `{"error": {"code", "message"}}`, so a moarch
app and a moarch-py API work together as generated.

**The modules:** each business area (orders, billing, users) is a package in
`modules/` with its own tables, rules and endpoints. Other modules may import
only its `public.py`, which hands out schemas and functions, never models. An
[import-linter](https://pypi.org/project/import-linter/) contract in
`pyproject.toml` enforces it: `uv run lint-imports` (in CI and pre-commit)
fails when a module reaches into another's internals. Its wildcards cover
every module, so a new module needs no config change.

**The capabilities:** inside a module, each thing it does is a folder with its
own router, schemas, service and mocks. `create module orders` starts with
`crud/`; `create capability orders refunds` adds `refunds/` at
`/api/v1/orders/refunds`. Tables and queries stay at the top of the module,
where its capabilities share them
([ADR 0011](docs/adr/0011-modules-are-split-by-capability.md)).

**Modules from before 2.0.0** have every file at the top. They keep working,
`create model` and `create capability` add to them, and moarch-py never moves
them. Options that add sign-in code (`create auth --google`, `create
security lockout`, `create service email` or `push`) refuse a `users` module
from before 2.1.0, whose access tokens name no session.

**Mock responses:** set `MOCK_RESPONSES=true` and every module answers from
the sample data in its `mocks.py` files instead of the database: the same URLs,
schemas and 404s, nothing stored, and an `X-Mock-Response: true` header. A
client app can be built and tested before any real data exists, or with no
database running. The settings refuse it in production.

**The layers**, inside each capability: `router → service → repository → session`. Routers speak HTTP
and return schemas; services hold the rules and commit; repositories are the
only code that queries, and only flush. See the generated
`docs/ARCHITECTURE.md`.

**Ruff everywhere:** the same Ruff version (from `uv.lock`) and rules
(`[tool.ruff]`) format and lint on save in VS Code, in pre-commit and in CI,
and moarch-py formats every file it writes, so a fresh project passes
`ruff format --check` and `ruff check` on day one.

**Packages are never pinned by moarch:** `init` runs `uv add`, so every new
project starts on the newest compatible releases, locked in `uv.lock`.

### The AI agent guide

`AGENTS.md` (read by Codex, Cursor, Copilot, Gemini CLI) states the project's
rules; `CLAUDE.md` imports it for Claude Code. `.agents/skills/` holds
step-by-step skills, with pointers in `.claude/skills/`:

| Skill | For |
| --- | --- |
| `moarch-add-module` | A new business module through every layer and its public.py, with its migration and tests |
| `moarch-add-capability` | One more thing an existing module does, in its own folder |
| `moarch-write-tests` | API and service tests on the in-memory database |
| `moarch-fix-bug` | Reproduce with a failing test first, fix in the owning layer |
| `moarch-review` | Review a diff against the architecture rules |
| `moarch-make-readable` | Clear names, one job per function, comments that explain why |
| `moarch-explain` | Teaches the Python, FastAPI, SQLAlchemy and Pydantic behind the code, step by step, with links |

## Contributing

See [AGENTS.md](AGENTS.md) for the architecture, and `.agents/skills/` for the
procedures (add a template, try a real scaffold, release).

```bash
uv sync
uv run python -m pytest                 # every option, preset and combination, under a minute
uv run python -m pytest --cov           # the same, with the lines no test reaches
uv run python -m pytest -m scaffold     # real projects: install, ruff, mypy, pytest
```

Found a vulnerability? See [SECURITY.md](SECURITY.md) before opening an issue.

## License

MIT
