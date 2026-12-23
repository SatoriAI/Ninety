# Task 001: repository skeleton and gate

**Goal.** Give the repository its three-part skeleton and the `make check` gate described in `docs/CONVENTIONS.md`, with CI running the same targets. No product code.

**You may change:** repository root (`Makefile`, `.gitignore`, `.pre-commit-config.yaml`, `.env.example`, `docker-compose.yaml`, `README.md` stub), `.github/`, `engine/`, `server/`, and the "Commands" section of `CLAUDE.md`. Shared files are explicitly yours in this task. Do not create `app/` (separate task) and do not edit `docs/`.

**Deliver.**
1. `engine/`: installable Python package `ninety_engine` (uv, Python 3.13, own `pyproject.toml`, no server dependencies), one placeholder module, one pytest test and Hypothesis wired in. mypy strict.
2. `server/`: package imported as `server.*` (FastAPI, uvicorn, pydantic-settings, SQLAlchemy 2, Alembic, psycopg 3; depends on the engine by path). Layout from CONVENTIONS: `config/` (one settings class, refuses to start when a required secret is missing outside local mode), `api/` with `GET /health` returning `{"status": "ok"}` and the single error shape `{detail, codes, fields}` including the 422 override and the JSON 500 handler, empty `domain/`, `hevy/`, `worker/`, `mcp/` packages. Alembic initialised with an empty baseline migration `0001`. Tests against real Postgres for `/health`, the 422 shape and the 500 shape. A test that every settings field appears in `.env.example`.
3. `server/openapi.yaml` containing only `/health` and the error schema, and `make contract-check` that compares the app's schema with it (parsed, not textual) and fails on any difference without overwriting the file.
4. `Makefile` targets: `install db migrate dev worker test-engine test-server lint secrets contract-check migrations-check check hooks`. `test-app` and `client` exist and print that the app is not there yet. `docker-compose.yaml` with Postgres 17 on a non-default host port.
5. `make secrets` with gitleaks (pinned version); pre-commit hook running secrets, lint and test-engine.
6. `.github/workflows/ci.yml`: one workflow, jobs for static checks, engine tests, server tests with a Postgres service, contract check, secret scan over full history. Read-only token, timeouts, concurrency cancel, actions pinned by SHA, no `paths:` filters, `--locked` installs. Plus `.github/pull_request_template.md` (Task brief / What and why / How / Tests / Deploy notes) and a weekly grouped Dependabot config.
7. `CLAUDE.md` "Commands" section filled in.

**Constraints.** About 400 changed lines excluding lock files; if it cannot fit, stop after items 1-5 and say so. Verify current versions and CLI flags against documentation (package registries are reachable), do not recall them. Technical content only in commits and text: this repository will be public.

**Done when** `make check` passes locally from a clean clone with only `make install` and `make db` run first, and you have watched `contract-check` fail after a deliberate schema change and the settings/.env.example test fail after removing a line.
