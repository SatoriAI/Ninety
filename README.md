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

`make worker` lists the background processes of a deployment and the targets that run each of them against the development database. Set `TOKEN_ENCRYPTION_KEY` in `.env` first: without it every process makes a key of its own, and a worker cannot open the tokens that `make dev` stored. The stand-in for Hevy is in the memory of one process, so a worker sees nothing of what `make dev` wrote to it.

To run the app in a browser with reload, start it beside `make dev` with `cd app && npm start` and open `http://localhost:8081`. Its server forwards the API's paths to port 8810, so the browser sees one origin and signing in works. It forwards them only for a browser on this machine that uses a loopback address; from anywhere else they are refused. A `.env` from before this needs the two values `.env.example` has now: `EXPO_PUBLIC_API_URL=` and `PUBLIC_URL=http://localhost:8081`.

## Deploy it

`make docker-build` builds the one image: the API, which also serves the web app from its own origin. A deployment runs four services from it, all on the same database:

| Service | Command | What it does | What it needs |
| --- | --- | --- | --- |
| API | None: the image's own command listens on `0.0.0.0:$PORT` | Serves the REST API, Hevy's webhook and the web app | Always on, reachable from the internet, with the pre-deploy command below. At most 40 connections to Postgres |
| Judging | `python -m server.worker.judge_workouts` | Looks every 5 seconds for workouts Hevy announced, reads them from Hevy and turns what they move into proposals. Where the user has switched automatic mode on, it accepts those, which writes to Hevy. It also ends proposals that are 30 days old | Always on. At most 8 connections. Without it a workout is judged only when the user asks for it or changes the program |
| Finishing | `python -m server.worker.finish_changes` | Looks every 5 seconds for routines of a change or an undo that Hevy did not take, and tries each again for 24 hours before it is `failed` | Always on. At most 8 connections. Without it a routine stays `pending` until the user asks again |
| Clean-up | `python -m server.worker.clean_up` | Deletes webhook recordings and records of workouts that were not Ninety's to judge after 14 days, copies of what a user had in Hevy after 30 days, and expired sessions and sign-ins. Deletes an account, with everything about its user, 30 days after Hevy access was lost, unless the user signed in again. It ends when it is done | Once a day. Without it they stay, except for sign-ins, which starting a new one deletes too |

Every service needs the same variables, with the same `TOKEN_ENCRYPTION_KEY`; only `BEHIND_PROXY` is the API's alone. The two workers stop on SIGTERM after the round they are in, which can take minutes when Hevy is slow; killing them is safe: the next one goes on, and a proposal that automatic mode had not accepted yet is left to the user. More than one of each worker can run.

The host is configured outside this repository and needs:

| Setting | Value |
| --- | --- |
| Build | `Dockerfile` at the root |
| Pre-deploy command | `alembic -c server/alembic.ini upgrade head`, once, before any service runs the new code: that code writes columns and values that the older tables and their constraints refuse, such as the reasons for a failed routine that migration 0011 adds |
| Health check path | `/health`, of the API |
| Variables | `ENVIRONMENT`, `DATABASE_URL`, `PUBLIC_URL`, `HEVY_CLIENT_ID`, `HEVY_CLIENT_SECRET`, `TOKEN_ENCRYPTION_KEY` and, behind a proxy that sets `X-Real-IP`, `BEHIND_PROXY=true`; described in `.env.example`. `MCP_CLIENT_HOSTS` lists the hosts an AI assistant may identify itself from; while it is empty no assistant can be connected. A missing one of the first six stops the start. `ENVIRONMENT` must be `production`: a local run signs anybody in through the stand-in for Hevy. It refuses a public `PUBLIC_URL` and a database on another machine, but where the database is on the same machine, or reachable as `db`, nothing stops a deployment that says it is `local` |
| Hevy OAuth app | Redirect URI `<PUBLIC_URL>/api/v1/auth/hevy/callback`, webhook URL `<PUBLIC_URL>/webhooks/hevy` |
| Processes of the API | One. The rate limit of the operations that need no session is counted in the process: 20 requests a minute for each operation and client address |

`/api`, `/mcp` and `/webhooks` belong to the API: an unknown path below them is a JSON 404. Any other unknown `GET` is the web app's page.
