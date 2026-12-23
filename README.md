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

The browser tests serve the web build on a port between 20000 and 29999 that follows from the path of the checkout, so several checkouts can run them at once. They stop with an error when the port is taken; `APP_TEST_PORT=<port>` chooses another one, from 1024 to 65535.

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

To run the app in a browser with reload, start it beside the API with `cd app && npm start`. It reads `EXPO_PUBLIC_API_URL` from `.env`.

## Deploy it

`make docker-build` builds the one image: the API, which also serves the web app from its own origin. The host is configured outside this repository and needs:

| Setting | Value |
| --- | --- |
| Build | `Dockerfile` at the root |
| Pre-deploy command | `alembic -c server/alembic.ini upgrade head` |
| Start command | None: the image's own command listens on `0.0.0.0:$PORT` |
| Health check path | `/health` |
| Daily job | `python -m server.worker.clean_up`: deletes webhook recordings older than 14 days, expired sessions and expired sign-ins. Nothing else deletes recordings and sessions, so without it they stay |
| Variables | `ENVIRONMENT`, `DATABASE_URL` and `HEVY_CLIENT_SECRET`, described in `.env.example` |

`/api`, `/mcp` and `/webhooks` belong to the API: an unknown path below them is a JSON 404. Any other unknown `GET` is the web app's page.
