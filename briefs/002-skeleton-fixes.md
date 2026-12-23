# Task 002: close the gaps found in the skeleton review

**Goal.** Fix five small defects in the server and engine skeleton. No new features.

**You may change:** `server/` (not `server/openapi.yaml`, not `server/pyproject.toml`, not lock files) and `engine/src`, `engine/tests`. Nothing else; in particular not `Makefile`, `.github/` or `docker-compose.yaml` (another task owns them right now).

**Deliver.**
1. `server/api/errors.py`: `handle_http_error` must never raise. An `HTTPException` whose `detail` is not a string, or whose status is not in `HTTPStatus` (e.g. 499), still answers in the one error shape with that status. Decide and state in the PR how a domain error will later carry its own `code` (a 409 with a deliberate code is coming); keep it minimal.
2. `server/config/settings.py`: a secret made only of whitespace counts as missing outside local mode.
3. `server/tests/conftest.py`: two checkouts of this repository (git worktrees on the same machine, sharing one Postgres container) must be able to run `make test-server` at the same time without breaking each other. The test database name must be unique per checkout and stable for it; no leftover databases pile up across runs.
4. `server/contract_check.py`: a test for the failing path (a schema that differs is reported with a diff and exit status 1, and the contract file is not written).
5. `engine/src/ninety_engine/weights.py`: `parse_weight` refuses NaN, Infinity and negative values.

**Constraints.** Each fix ships with a test named for the behaviour; delete each guard once and watch its test fail, and list that in the PR. Technical content only: the repository is public.

**Done when** `make check` passes and CI is green on the pull request.
