# The API and the exported web app in one image. The host is configured outside this repository:
#   pre-deploy command  alembic -c server/alembic.ini upgrade head
#   health check path   /health

FROM node:22-slim AS web
WORKDIR /build/app
COPY app/package.json app/package-lock.json ./
RUN npm ci
COPY app .
# Empty, so the app calls the origin it was loaded from.
ENV EXPO_PUBLIC_API_URL="" EXPO_NO_TELEMETRY=1
RUN npm run build:web

FROM astral/uv:0.11.32-python3.13-trixie-slim AS python
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /srv
COPY engine engine
COPY server/pyproject.toml server/uv.lock server/
RUN uv sync --project server --locked --no-dev --no-editable --no-cache

FROM python:3.13-slim-trixie
WORKDIR /srv
COPY --from=python /srv/server/.venv server/.venv
COPY server server
COPY --from=web /build/app/dist web
ENV PATH="/srv/server/.venv/bin:$PATH" PYTHONUNBUFFERED=1 WEB_APP_DIRECTORY=/srv/web PORT=8810
RUN useradd --system ninety
USER ninety
# A shell only to read $PORT; `exec` hands its place to the server, so SIGTERM arrives there.
# No access log: it prints paths and query strings, which can carry tokens. No proxy headers: the
# app itself reads the one header it trusts, and only with BEHIND_PROXY.
CMD ["sh", "-c", "exec uvicorn server.api.app:create_app --factory --host 0.0.0.0 --port \"$PORT\" --no-access-log --no-proxy-headers"]
