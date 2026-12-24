# Ninety

Percentage-program engine for Hevy. Ninety writes 5/3/1 routines into Hevy with every weight already calculated, then recalculates the next session after each workout.

## Run it locally

You need [uv](https://docs.astral.sh/uv/), Node 22.13 or later in the 22 line, Docker and `make`.

```
make install
make db
make check
make migrate
make dev
```

The app tests in `make check` need Chromium: run `npx playwright install chromium` in `app/` once, or set `PLAYWRIGHT_CHROMIUM_PATH` to a browser you already have.

The browser tests start the API of the checkout with a database of their own beside the development one, so they need `make db`. It serves the web build on a port between 20000 and 29999 that follows from the path of the checkout, so several checkouts can run them at once. They stop with an error when the port is taken; `APP_TEST_PORT=<port>` chooses another one, from 1024 to 65535.

`make migrate` brings the development database up to date for `make dev`; `make check` never touches that database. Every checkout shares it, so before you switch to a branch with fewer migrations, downgrade it to the newest revision that branch has, here `0001`:

```
uv run --project server alembic -c server/alembic.ini downgrade 0001
```

If you have already switched, Alembic cannot find the newer revision. Recreate the database instead, which deletes its data:

```
docker compose exec db psql -U ninety -d postgres -c 'DROP DATABASE IF EXISTS ninety WITH (FORCE)' -c 'CREATE DATABASE ninety'
make migrate
```

The API answers on `http://localhost:8810/health`.

Without `HEVY_CLIENT_ID`, signing in goes through a stand-in for Hevy's consent page that the API serves itself. No Hevy account is involved.

To run the app in a browser with reload, start it beside `make dev` with `cd app && npm start` and open `http://localhost:8081`. Its server forwards the API's paths to port 8810, so the browser sees one origin and signing in works. It forwards them only for a browser on this machine that uses a loopback address; from anywhere else they are refused. A `.env` from before this needs the two values `.env.example` has now: `EXPO_PUBLIC_API_URL=` and `PUBLIC_URL=http://localhost:8081`.

## Deploy it

`make docker-build` builds the one image: the API, which also serves the web app from its own origin. The host is configured outside this repository and needs:

| Setting | Value |
| --- | --- |
| Build | `Dockerfile` at the root |
| Pre-deploy command | `alembic -c server/alembic.ini upgrade head` |
| Start command | None: the image's own command listens on `0.0.0.0:$PORT` |
| Health check path | `/health` |
| Daily job | `python -m server.worker.clean_up`: deletes webhook recordings older than 14 days, expired sessions and expired sign-ins. Nothing else deletes recordings and sessions, so without it they stay |
| Variables | `ENVIRONMENT`, `DATABASE_URL`, `PUBLIC_URL`, `HEVY_CLIENT_ID`, `HEVY_CLIENT_SECRET`, `TOKEN_ENCRYPTION_KEY` and, behind a proxy that sets `X-Real-IP`, `BEHIND_PROXY=true`; described in `.env.example`. A missing one of the first six stops the start. `ENVIRONMENT` must be `production`: a local run signs anybody in through the stand-in for Hevy. It refuses a public `PUBLIC_URL` and a database on another machine, but where the database is on the same machine, or reachable as `db`, nothing stops a deployment that says it is `local` |
| Hevy OAuth app | Redirect URI `<PUBLIC_URL>/api/v1/auth/hevy/callback`, webhook URL `<PUBLIC_URL>/webhooks/hevy` |
| Processes | One. The rate limit of the operations that need no session is counted in the process: 20 requests a minute for each operation and client address |

`/api`, `/mcp` and `/webhooks` belong to the API: an unknown path below them is a JSON 404. Any other unknown `GET` is the web app's page.
