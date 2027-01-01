# moarch-py

A CLI that scaffolds and grows modular-monolith FastAPI projects. These are the
words it uses for what a generated project can have.

## Project shape

**Module**:
One business area of a generated project, with its own layers and a `public.py`
that is the only thing other modules may import.
_Avoid_: Feature (kept only as a hidden alias), app, domain

**Capability**:
One thing a module does, in a folder of its own: refunds in orders. It is
private to its module and makes no sense without it.
_Avoid_: Submodule, feature, part, use case

**Flat module**:
A module from before capabilities, with every file at its top.
_Avoid_: Old module, legacy module

**Checklist option**:
One thing `init` can generate, ticked or not, that a project either has or does not.
_Avoid_: Flag, feature toggle, add-on

**Preset**:
A kind of app `init` can start from; it only pre-ticks and locks checklist
options and is never recorded in the project.
_Avoid_: Template, project type, profile

**Checklist**:
One titled group of checklist options in the `init` wizard: What to generate,
Auth, Security, Background & realtime, Services, Observability.
_Avoid_: Section, step, page

**Required option**:
A checklist option a preset locks on, because that kind of app cannot do without it.
_Avoid_: Mandatory, forced option

**Anchor**:
A `# moarch:<name>` comment in a generated file, marking where `moarch-py`
adds lines later; the owner keeps it when editing around it.
_Avoid_: Marker, hook, placeholder

**Needed option**:
A checklist option ticked automatically because another ticked option cannot
work without it, shown as "(needed by …)".
_Avoid_: Dependency, prerequisite, implied option

## Keeping a project current

**Refresh**:
Rewriting an untouched generated file from the current templates.
_Avoid_: Regenerate, sync, upgrade

**Edited file**:
A generated file whose content no longer matches what moarch-py last wrote.
_Avoid_: Modified, dirty, changed file

**Needs review**:
An edited file whose template has also changed since moarch-py last wrote it;
it is shown, never overwritten unless the owner forces it.
_Avoid_: Conflict

## Auth

**Access token**:
A short-lived token a client sends on every request to say who it is.
_Avoid_: JWT, bearer, session token

**Refresh token**:
A long-lived, single-use token a client trades for a new access token and a new
refresh token.
_Avoid_: Long token, renew token

**Token reuse**:
A refresh token presented after it was already traded, taken as a sign of theft.
_Avoid_: Replay, double refresh

**Social sign-in**:
Signing in with a Google or Apple account, where the client proves the account
and the backend issues its own tokens.
_Avoid_: OAuth login, SSO, third-party auth

**Session**:
One sign-in on one device, from signing in until it ends by signing out, a
password change or reset, or a misused refresh token.
_Avoid_: Login, family, device

**Zero-tap sign-in**:
An app opening already signed in on the user's new Android phone, with nothing
to tap or type.
_Avoid_: Auto login, silent sign-in, session transfer

**Restore key**:
The key pair Android keeps for one app and copies to the user's next phone,
which proves to the backend who was signed in.
_Avoid_: Passkey, restore token, backup key

**Emailed code**:
A single-use code of a few digits sent to an address, which the user enters in the app to
verify it, move their account to it or reset their password.
_Avoid_: OTP, magic link, token

**Linked identity**:
One Google or Apple account attached to a user, known by the provider's own ID
for that account; a user can have several.
_Avoid_: Social account, provider account, connection

**Password policy**:
The rules a new password must meet (length, and whether symbols, numbers or
capitals are demanded), set per project.
_Avoid_: Password rules, complexity rules

**Lockout**:
A temporary refusal of sign-in to one user from one client after too many
failed attempts from it, or from every client once the account-wide ceiling
is reached.
_Avoid_: Ban, suspension

**Block**:
One user hiding another: neither sees what the other publishes or can reach them.
_Avoid_: Mute, ban

**Report**:
A user's complaint about another user or about something users published,
waiting for review.
_Avoid_: Flag, complaint

**Entitlement**:
What a verified store purchase gives a user: one product, one purchase, one account.
_Avoid_: License, subscription, unlock

**Verified user**:
A user who has proved they own their email address.
_Avoid_: Confirmed, active, activated user

## Remote config

**Remote config**:
What an app reads from the backend when it starts, and its owner changes
without a release: maintenance, app version, flags and app info.
_Avoid_: App config, settings

**Maintenance**:
A state in which apps show a message in place of their screens while the
backend keeps answering.
_Avoid_: Downtime, offline mode

**App info**:
An app's public details: who publishes it, who to write to, and where its
legal pages and store pages are.
_Avoid_: App config, constants, metadata

**Minimum version**:
The oldest version of an app its backend still accepts. An older one stops
until it is updated.
_Avoid_: Required version, force update

**Latest version**:
The newest version in the stores, which an older app suggests and never
requires.
_Avoid_: Soft minimum, recommended version

**Feature flag**:
A named switch or value the backend hands to apps to change what they do.
_Avoid_: Toggle, setting

## Background and realtime

**Broker**:
The message server that carries background tasks between the API and the
worker: RabbitMQ, Redis, or none.
_Avoid_: Queue, message bus, MQ

**Task**:
A unit of background work the API hands off and a worker runs later.
_Avoid_: Job, background job, celery task

**Scheduled task**:
A task the scheduler puts on the broker at fixed times, such as a nightly cleanup.
_Avoid_: Cron job, periodic job

**Worker**:
The separate process that runs tasks taken from the broker.
_Avoid_: Consumer, runner, daemon

## Security

**Audit log**:
An append-only record of who did what to which record, and when.
_Avoid_: Activity log, history, event log

**Idempotency key**:
A client-chosen value on a write request so that retrying it does the work only once.
_Avoid_: Request ID, dedupe key

## Observability

**Telemetry**:
What a running project reports about itself so the people operating it can see
what it did: log lines, traces and metrics.
_Avoid_: Events, monitoring data, analytics

**Request ID**:
The ID that ties together every log line, trace and task one request caused,
taken from the caller when it sends a well-formed one.
_Avoid_: Correlation ID, trace ID

**Pagination style**:
How a module's list endpoint hands out rows a page at a time: offset (numbered
pages with a total) or cursor (an opaque `next_cursor`, for infinite scroll).
_Avoid_: Paging mode, page type
