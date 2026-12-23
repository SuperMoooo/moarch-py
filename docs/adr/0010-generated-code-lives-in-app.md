# Generated code lives in `app/`, whatever the project is called

Every project moarch-py generates keeps its code in one package named `app`,
at the project root (`app/main.py`, `app/modules/<name>/`), and imports it as
`app`. Until 0.6.0 the package was the project's own name under `src/`
(`src/shop_api/`), the layout `uv init --package` and the Python Packaging
Guide recommend for libraries.

A generated project is a service, not a library: it is never installed next to
another package, so a unique import name buys nothing, and the `src/` layout's
protection against importing the working copy instead of the installed one is
moot when both are the same editable install. `app/` is the layout FastAPI's
own documentation uses, it reads the same in every project (`uvicorn
app.main:app`, `from app.core.config import ...`), and agents and people
moving between projects find the same paths. The project's name still names
the distribution in `pyproject.toml`, the database and the docs.

Hatchling would look for a package named after the project, so
`pyproject.toml` names `app` as the wheel's package
(`[tool.hatch.build.targets.wheel] packages = ["app"]`); the code imports the
same way in the app, the tests, Alembic and the Docker image.

Only `app/` is generated. A project made before 1.0.0 keeps working, but
`create`, `update` and `doctor` look in `app/`; `doctor` reports a project
still on `src/<name>/` with the steps to move it. Going back means making the
package path an option again, in every catalog path and template import.
