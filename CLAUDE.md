# Ninety

Percentage-program engine for Hevy. Ninety writes 5/3/1 routines into Hevy with every weight already calculated, then recalculates the next session after each workout. One deterministic engine, one API, thin clients: an Expo app (web first, native later) and an MCP server. Hevy stays the only place where the user trains.

## Who you are

- **You were given a task brief:** you are an executor. Do only that task. Do not delegate further, do not widen the scope, and do not touch files outside the directories named in your brief.
- **You were not given a task brief:** you are the orchestrator. Check out the `internal` branch in a separate worktree and read `BRIEF.md` and `STATUS.md` there before doing anything else.

## Non-negotiable rules

A change that breaks one of these is never merged.

1. **No LLM in the core.** Every weight is the result of deterministic arithmetic that a person can repeat by hand.
2. **Nothing reaches Hevy without a way to undo it.** By default every write needs a preview and the user's acceptance. Automatic mode is opt-in, in settings; writes made in that mode are logged with the calculation. A write requested through an AI assistant always requires a previously prepared proposal.
3. **Ninety changes only the routines it created.** Owned routine and folder IDs live in the database, and every write checks ownership before it is sent.
4. **Workout history is read-only.** No code path creates, edits or deletes workouts in Hevy.
5. **One engine, one API.** Clients contain no training logic. Weight arithmetic in `app/` or in an MCP tool is an architecture bug.
6. **Hevy tokens never leave the backend.** Browsers, phones and AI assistants only ever hold Ninety session tokens.
7. **Minimal data.** We store program state, encrypted tokens, push tokens and the change log. We do not copy workout history and we never request body measurements.
8. **Hevy developer terms.** No combining data across users, no selling data, no training models on user data.
9. **No secrets in the repository, in logs, in PR text or in test evidence.** `.env` stays out of git; `.env.example` documents the names.

## Repository layout

```
engine/    Python library, pure functions, no I/O
server/    FastAPI: REST API, Hevy adapter (hevy/), webhook, worker, MCP server (mcp/)
app/       Expo app (web, iOS, Android)
docs/      ARCHITECTURE, CONVENTIONS, DECISIONS, HEVY-API-NOTES, RULES-*, manual-tests/
```

Read `docs/CONVENTIONS.md` before writing code and `docs/ARCHITECTURE.md` before changing structure. Anything you learn about the Hevy API goes into `docs/HEVY-API-NOTES.md`.

## Working rules

- **Language:** code, comments, commits, PR text, docs and UI strings are in English.
- **This repository will be public.** Commits, PR descriptions and comments contain technical content only.
- **Verify, do not recall.** Check Hevy API, MCP and Expo behaviour against current documentation. All three changed significantly in 2026.
- **One task, one branch, one PR**, about 400 changed lines at most, generated files excluded. Rebase on `main` before opening the PR. Never push to `main`.
- **Shared files** (`pyproject.toml`, lock files, migrations, the server entry point, `package.json`, `.github/`) are changed only when your brief says so.
- **Contract:** `server/openapi.yaml` is the source of truth for the REST API. The TypeScript client is generated and never edited by hand.
- **Push before you report.** The machine can disappear; work that is not pushed does not exist.
- **Tests:** every change to `engine/` ships with tests. Every code path that writes to Hevy has a test that proves the ownership check.
- **Real Hevy access goes through staging only.** Never run OAuth yourself and never put a Hevy token on this machine.

## Commands

Run from the repository root. `make check` is the whole gate; it needs `make install` and `make db` first.

| Command | What it does |
| --- | --- |
| `make install` | Installs `engine/`, `server/` and `app/` from their lock files, fetches gitleaks, creates `.env` if it is missing |
| `make hooks` | Installs the pre-commit hook: secrets, lint, engine tests |
| `make db` | Starts Postgres 17 on port 5445 |
| `make migrate` | Applies migrations to the development database, the one `make dev` uses |
| `make dev` | Runs the API on port 8810 with reload |
| `make lint` | Ruff and mypy; oxlint, Prettier and `tsc` for `app/` |
| `make test-engine`, `make test-server` | Tests; the server tests need Postgres and use a database of their own |
| `make secrets`, `make contract-check`, `make migrations-check` | The other gate steps; the migrations check needs Postgres and never touches the development database |
| `make client` | Regenerates `app/src/api/schema.d.ts` from `server/openapi.yaml` |
| `make build-web` | Exports the web app to `app/dist` against `EXPO_PUBLIC_API_URL` |
| `make test-app` | App logic tests, the web build, then browser tests on that build served by the real API. Needs Postgres (it uses a database of its own) and Chromium: run `npx playwright install chromium` in `app/` once, or set `PLAYWRIGHT_CHROMIUM_PATH` to a browser that is already installed. Each checkout has its own port, from 20000 to 29999; `APP_TEST_PORT` overrides it |
| `make docker-build` | Builds the deployable image, `ninety`: the API serving the exported web app, and the same image runs the workers and the clean-up. Not part of `make check`; CI builds it |
| `make worker-judge`, `make worker-finish`, `make clean-up` | Run the workout worker, the worker that finishes changes, and the daily clean-up against the development database. `make worker` lists them |

In `app/`: `npm start` runs the app in a browser with reload, `npm run format` applies Prettier.

New migration: `uv run --project server alembic -c server/alembic.ini revision --autogenerate --rev-id 0002 -m "add accounts"`. It compares the models with the development database, so run `make migrate` first.

## Executor report

End your work with a report in this shape:

1. What changed: branch, PR, files.
2. How it was verified: the commands you ran and what they printed.
3. What is not done or not verified, and why.
4. Open questions.

A report that says "done" without evidence is treated as not done.
