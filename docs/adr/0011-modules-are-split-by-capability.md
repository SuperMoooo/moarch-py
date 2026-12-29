# A module is split by capability, not by layer

`create module orders` puts what the whole module shares at the top
(`public.py`, `models.py`, `repository.py`, `router.py`) and its endpoints in a
`crud/` folder. `create capability orders refunds` adds a folder beside it with
its own router, schemas, service, mocks and test. The `users` module auth
writes, which reached 20 files with every option on, is split the same way
(`sign_in/`, `refresh/`, `social/`, `email/`, `push/`). Until 1.1.0 every file
of a module lay at its top.

The alternative was a folder per layer (`services/`, `schemas/`, `routers/`).
That spreads each change over five folders and leaves no single thing to delete
when a capability goes. Tables and queries are not split: capabilities of one
module read and write the same rows, so a table owned by one of them would be
imported by the others.

A capability's router is mounted before `crud`'s. FastAPI takes the first route
that matches, so `/orders/{order_id}` would otherwise answer for
`/orders/refunds`.

moarch-py never moves a project's code. A module from before 2.0.0 stays flat:
`create model` and `create capability` work on it, and `create module --force`
refuses it. Options that add sign-in code refuse a flat `users`, because the
files they write import folders it does not have. The `audit`, `integrity`,
`moderation` and `purchases` modules stay flat too: each does one job.
