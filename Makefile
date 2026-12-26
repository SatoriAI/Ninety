.PHONY: install db migrate dev worker worker-judge worker-finish clean-up client hooks check docker-build
.PHONY: secrets lint test-engine contract-check migrations-check test-server build-web test-app
.PHONY: test-app-logic test-app-browser list-app-browser-tests

# Run from the repository root, because `server/` is itself the package.
SERVER := uv run --project server --locked
ALEMBIC := $(SERVER) alembic -c server/alembic.ini

GITLEAKS_VERSION := 8.30.1
GITLEAKS := .tools/gitleaks-$(GITLEAKS_VERSION)
GITLEAKS_PLATFORM := $(shell uname -s | tr A-Z a-z)_$(subst x86_64,x64,$(subst aarch64,arm64,$(shell uname -m)))
GITLEAKS_SHA256_linux_x64 := 551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb
GITLEAKS_SHA256_linux_arm64 := e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080
GITLEAKS_SHA256_darwin_x64 := dfe101a4db2255fc85120ac7f3d25e4342c3c20cf749f2c20a18081af1952709
GITLEAKS_SHA256_darwin_arm64 := b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5

APP_INSTALLED := app/node_modules/.installed

install: .env $(GITLEAKS) $(APP_INSTALLED)
	cd engine && uv sync --locked
	cd server && uv sync --locked

# The app's counterpart of `uv run --locked`: installs again only when the lock file changed.
$(APP_INSTALLED): app/package.json app/package-lock.json
	cd app && npm ci
	touch $@

.env:
	cp .env.example .env

$(GITLEAKS):
	mkdir -p .tools
	curl -fsSL -o $@.tar.gz https://github.com/gitleaks/gitleaks/releases/download/v$(GITLEAKS_VERSION)/gitleaks_$(GITLEAKS_VERSION)_$(GITLEAKS_PLATFORM).tar.gz
	echo "$(GITLEAKS_SHA256_$(GITLEAKS_PLATFORM))  $@.tar.gz" | shasum -a 256 -c -
	tar -xzf $@.tar.gz -C .tools gitleaks
	mv .tools/gitleaks $@
	rm $@.tar.gz

db:
	docker compose up -d --wait db

migrate:
	$(ALEMBIC) upgrade head

# No access log: it prints paths and query strings, which can carry tokens. No proxy headers: the
# server would believe an address that a client on this machine made up.
dev:
	$(SERVER) uvicorn server.api.app:create_app --factory --reload --reload-dir server --port 8810 --no-access-log --no-proxy-headers

worker:
	@echo "make worker-judge   judges the workouts Hevy announced, until it is stopped"
	@echo "make worker-finish  finishes the routines Hevy did not take, until it is stopped"
	@echo "make clean-up       deletes what is past its time, once"

worker-judge:
	$(SERVER) python -m server.worker.judge_workouts

worker-finish:
	$(SERVER) python -m server.worker.finish_changes

clean-up:
	$(SERVER) python -m server.worker.clean_up

client: $(APP_INSTALLED)
	cd app && npm run client

hooks:
	$(SERVER) pre-commit install

# The whole history, then what is staged and not yet part of it.
secrets: $(GITLEAKS)
	$(GITLEAKS) git --no-banner --redact .
	$(GITLEAKS) git --no-banner --redact --staged .

lint: $(APP_INSTALLED)
	cd engine && uv run --locked ruff check . && uv run --locked ruff format --check . && uv run --locked mypy .
	$(SERVER) ruff check server
	$(SERVER) ruff format --check server
	$(SERVER) mypy --config-file server/pyproject.toml server
	cd app && npm run lint

test-engine:
	cd engine && uv run --locked pytest

contract-check: $(APP_INSTALLED)
	$(SERVER) python -m server.contract_check
	cd app && npm run client:check

# In the tests' own database: the development one is shared with checkouts of other branches.
migrations-check:
	$(SERVER) pytest -c server/pyproject.toml server/tests/test_migrations_check.py

test-server:
	$(SERVER) pytest -c server/pyproject.toml server

build-web: export EXPO_NO_TELEMETRY := 1
build-web: $(APP_INSTALLED)
	cd app && npm run build:web

# Empty, so the build under test calls the address it is served from: the API of this checkout, on a
# Postgres database of its own.
test-app test-app-browser list-app-browser-tests: export EXPO_PUBLIC_API_URL :=
test-app: $(APP_INSTALLED)
	$(MAKE) test-app-logic
	$(MAKE) test-app-browser

# The parts of `test-app`, for CI, which runs the browser tests in shards: APP_TEST_SHARD=2/3 is the
# second of three.
test-app-logic: $(APP_INSTALLED)
	cd app && npm test

test-app-browser: build-web
	cd app && npm run test:browser $(if $(APP_TEST_SHARD),-- --shard=$(APP_TEST_SHARD))

list-app-browser-tests: $(APP_INSTALLED)
	cd app && npm run test:browser -- --list

# What the host builds: the API and the web app in one image.
docker-build:
	docker build --tag ninety .

check: secrets lint test-engine contract-check migrations-check test-server test-app
