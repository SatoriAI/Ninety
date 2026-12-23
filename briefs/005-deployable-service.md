# Task 005: one deployable service that serves the API and the web app

**Goal.** Make the repository deployable as a single container: the FastAPI service answers the API and serves the exported web app from the same origin.

**You may change:** `server/` (including the entry point `server/api/app.py` and `server/pyproject.toml` with its lock file if a dependency is needed), `Dockerfile` and `.dockerignore` at the root (new), `Makefile` (a `docker-build` target only), `.github/workflows/ci.yml` (one job that builds the image), `.env.example`, `README.md`, the Commands section of `CLAUDE.md`. In `app/` only what same-origin serving requires (for example how the client gets its base URL) plus the three small items in point 5. Not `engine/`, not `docs/`, no migration.

**Deliver.**
1. `Dockerfile`, multi-stage: a Node stage exports the web app with an empty `EXPO_PUBLIC_API_URL` (the app then calls its own origin; verify how the client behaves with an empty or absent base URL and test it), a Python 3.13 stage installs engine and server from the lock files with uv and copies the export in. Runs as a non-root user. The start command binds `0.0.0.0:$PORT`, one process, no access log. Document beside it the pre-deploy command (`alembic upgrade head`) and the health check path (`/health`), since the host is configured outside this repository.
2. The server serves the export when a setting points at its directory (set in the image, unset locally so `make dev` and the tests do not need a build): static files as they are, `index.html` for any other `GET` that is not an API or webhook path, with hashed assets cacheable and `index.html` not. An unknown path under the API prefix stays a JSON 404 in the one error shape, never the page. Decide the prefix rule with `docs/CONVENTIONS.md` ("Paths carry the full `/api/v1/...` prefix"; `/health` stays where it is) and state it in the PR.
3. Tests for: a static file, the `index.html` fallback, an unknown API path staying JSON, `/health` unaffected, and the setting being absent. Each guard deleted once to watch its test fail.
4. CI builds the image on every pull request (no push to a registry). Locally: build it, run it against the compose Postgres, and show `/health`, `/`, a deep link and an unknown API path answering correctly with curl.
5. While in `app/`: `--bypass-lock` (or an equivalent you verify) so two `npm run test:browser` runs in a row do not fail on Vite's preview lock; a clear failure when the browser tests run without `EXPO_PUBLIC_API_URL`; one line in `README.md` on the browser the app tests need.

**Constraints.** About 400 changed lines excluding lock files. No secrets and no host names in the repository. Technical content only: the repository is public.

**Done when** `make check` passes, CI is green on the pull request including the image build, and the container was seen answering locally.
