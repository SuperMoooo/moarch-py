# moarch-py

Creates the backend of an app for you: a FastAPI project that already runs, with
a database, tests and the parts most apps need.

## In short

An app on a phone needs a server behind it: somewhere to keep the data, check
passwords and send emails. That base is much the same every time. moarch-py
writes it for you, and you add what makes your app different.

**Example:** you are making a shop.

```bash
uv tool install moarch-py
moarch-py init shop-api                 # 1. answer a few questions
cd shop-api
moarch-py create module orders          # 2. add "orders"
```

```text
your answers  →  a project that runs  →  add modules  →  write your rules
(database,       (sign-in, tests,        (orders,        (what makes
 sign-in…)        Docker, CI)             products…)      your shop yours)
```

- **A module** is one part of your business, such as orders or products. Each
  has its own folder, so the project stays tidy as it grows.
- **The code is yours.** It is normal Python, and updates never replace a file
  you changed unless you force them.
- **It fits the app.** The [Flutter moarch](https://pub.dev/packages/moarch)
  makes the phone app, and the two work together as generated.

The rest of this page is for developers.

## Install

```bash
uvx moarch-py init my-api          # run once without installing
uv tool install moarch-py          # or install the `moarch-py` command
```

You need [uv](https://docs.astral.sh/uv/). Generated projects use Python 3.12+,
SQLAlchemy 2 (async), Alembic and Pydantic v2.

## Quick start

```bash
moarch-py init shop-api             # asks for the database and the options
cd shop-api
docker compose up -d db
uv run alembic upgrade head
uv run fastapi dev app/main.py      # http://localhost:8000/docs

moarch-py create module orders
uv run alembic revision --autogenerate -m "create orders"
uv run alembic upgrade head
uv run python -m pytest
```

## Commands

`moarch-py <command> -h` lists every flag. `--dry-run` shows the files without
writing them.

| Command | What it does |
| --- | --- |
| `init [name]` | Creates a project. No name: the current folder. `--all` takes the defaults; `--preset`, `--db`, `--broker` and `--pagination` answer a question in advance |
| `create module <name>` | A business area, with its table, endpoints and tests. With sign-in, callers must be signed in unless you add `--public` |
| `create capability <module> <name>` | One more thing a module does: `orders refunds` |
| `create model <module> <name>` | Another table in a module |
| `create auth` | Users and sign-in: `--google`, `--apple`, `--zero-tap`, `--no-refresh` |
| `create security <name>...` | `rate-limit`, `audit-log`, `idempotency`, `headers`, `lockout`, `integrity` |
| `create worker` | Background tasks: `--broker redis\|rabbitmq`, `--schedule` |
| `create realtime <name>...` | `websockets`, `sse` |
| `create service <name>...` | `email`, `cache`, `storage`, `push`, `moderation`, `purchases`, `remote-config` |
| `create observability <name>...` | `tracing`, `sentry`, `metrics`, `all` |
| `update [name\|group]` | Refreshes generated files you have not edited. `--list` shows them, `--diff` what would change |
| `doctor [--fix]` | Finds problems in the project, and repairs the simple ones |
| `release bump <major\|minor\|patch>` | Raises the version; `--changelog` adds an entry. Never commits or tags |

Adding an option later gives the same result as ticking it at `init`.
`moarch-py --install-completion` adds Tab completion.

> **`create module` checks that the caller is signed in, not that the row is
> theirs.** Any signed-in user can change any row until you filter by `user.id`.

## Start from a kind of app

`init` first asks what you are building. A preset ticks the usual options and
locks the ones that kind of app cannot do without; the rest stays yours to
change.

| `--preset` | For | Required | Also ticked | Broker |
| --- | --- | --- | --- | --- |
| `fintech` | Banking, payments | auth, refresh tokens, lockout, rate limiting, audit log, idempotency, security headers, device integrity | Google, Apple, email, scheduler, tracing, Sentry, metrics | RabbitMQ |
| `ecommerce` | Shops, marketplaces | auth, idempotency, email | refresh, Google, Apple, rate limiting, headers, cache, storage, push, tracing, Sentry, metrics | Redis |
| `social` | Communities | auth, storage, WebSockets, report & block | refresh, Google, Apple, email, push, cache, rate limiting | Redis |
| `health` | Health, fitness | auth, refresh tokens, audit log, security headers, lockout | email, push, scheduler, tracing, Sentry, metrics | Redis |
| `field` | Field work, delivery | auth, storage | refresh, push, server-sent events | Redis |
| `content` | News, media | auth, cache | refresh, Google, Apple, email, storage, push, server-sent events, purchases | none |
| `mvp` | A first version | auth | refresh, Google, Apple, email | none |

Every preset also ticks zero-tap sign-in, remote config, migrations, Docker, CI,
pre-commit and the AI agent guide. `--preset` cannot be combined with `--all`.

## The options

Each one writes its own guide in the project's `docs/`, and its tests need no
server. What instances of the API must share is kept in Redis, added for you.

| Option | What you get | Left for you |
| --- | --- | --- |
| **Auth** | Register, sign in, sign out, account, password change; argon2id passwords, 15-minute access tokens, refresh tokens that work once | `JWT_SECRET` |
| **Google, Apple** | Sign-in checked with the provider | Your client IDs; revoking Apple's tokens |
| **Zero-tap sign-in** | The user's next Android phone opens signed in; Google Play requires it from April 2027 | Your domain and signing certificate |
| **Security** | Rate limits, audit log, safe retries (`Idempotency-Key`), headers and CORS, account lockout, device integrity (Play Integrity) | Apple's App Attest |
| **Background tasks** | A [taskiq](https://taskiq-python.github.io/) worker on Redis or RabbitMQ, and a scheduler | |
| **Realtime** | WebSockets (`/ws`) and server-sent events (`/events`) | |
| **Email** | HTML and text emails over SMTP; with auth, 6-digit codes to verify an address or reset a password | A mail server |
| **Cache, storage** | Redis cache; files on disk or any S3-compatible bucket | A bucket |
| **Push** | Notifications through Firebase | A Google service account |
| **Report & block** | `/moderation`, which both stores require for user content | |
| **Purchases** | Google Play receipts checked; a purchase unlocks one account only | The App Store check |
| **Remote config** | Maintenance mode, minimum version and flags, changed with one command and no deploy | |
| **Observability** | OpenTelemetry traces, Sentry, Prometheus `/metrics` | |

Every project, with or without options, has `/health` checks, a request ID on
every response and log line, and **mock mode**: with `MOCK_RESPONSES=true` it
answers from sample data, so an app can be built before any real data exists.
Production refuses it.

## What it generates

```text
shop-api/
├── pyproject.toml, uv.lock, .env.example
├── Dockerfile, docker-compose.yml
├── migrations/                 database changes, one file each
├── .github/workflows/          checks on every push, weekly vulnerability audit
├── AGENTS.md, .agents/skills/  rules and step-by-step guides for AI agents
├── docs/                       one guide per part; start with ARCHITECTURE.md
├── app/
│   ├── main.py                 puts the app together
│   ├── core/                   settings, logging, errors
│   ├── db/                     database session and the shared repository
│   ├── api/v1/router.py        every module's endpoints, under /api/v1
│   └── modules/orders/
│       ├── public.py           the only file other modules may import
│       ├── models.py, repository.py, router.py
│       └── crud/               a capability: router, schemas, service, mocks
└── tests/                      run on an in-memory database
```

**A request goes** `router → service → repository → database`. The router speaks
HTTP, the service holds the rules and commits, the repository is the only code
that queries.

**Modules stay apart.** `uv run lint-imports`, also in CI, fails when one reaches
into another past its `public.py`.

**Lists come in pages**, chosen with `--pagination` for the project or for one
module:

| | `offset` (default) | `cursor` |
| --- | --- | --- |
| Good for | Numbered pages | Infinite scroll: new rows are never skipped or repeated |
| Request | `GET /orders?offset=40&limit=20` | `GET /orders?cursor=…&limit=20` |
| Answer | `{items, total, offset, limit}` | `{items, next_cursor}`; `null` is the last page |

Packages are installed at their newest compatible versions and locked in
`uv.lock`. Ruff, mypy and the tests pass on day one.

## Updating a project

```bash
moarch-py update --dry-run    # what would change
moarch-py update              # refresh, then read `git diff` before committing
```

| A generated file is | `update` |
| --- | --- |
| Untouched, and the template changed | Refreshes it |
| Edited by you, and the template changed | Lists it as *needs review* and exits 1, so CI can notice. `--force` replaces it, **and your edits are lost** |
| New in this version | Lists it; `moarch-py update <name>` adds it |
| No longer generated | Lists it for you to delete |

- Commit `.moarch-py.yaml`: it is how `update` knows what you edited.
- Run `uv sync` first: `update` formats with the project's own Ruff.
- It never touches `pyproject.toml`, the files inside a module, or the two that
  list the modules (`api/v1/router.py`, `db/models.py`).

**A command that cannot finish safely** says why, exits 1 and changes nothing.
For example, `--force` stops when git has uncommitted changes in a file it would
replace, and a project written by a newer moarch-py is left alone.

**Older projects:** modules from before 2.0.0 keep working and are never moved.
Options that add sign-in code need a `users` module from 2.1.0 or later.

## Contributing

[AGENTS.md](AGENTS.md) explains the code, and the reasons are in
[docs/adr/](docs/adr/).

```bash
uv sync
uv run python -m pytest                 # every option and preset
uv run python -m pytest -m scaffold     # real projects: install, lint, test
```

Found a vulnerability? See [SECURITY.md](SECURITY.md) before opening an issue.

## License

MIT
