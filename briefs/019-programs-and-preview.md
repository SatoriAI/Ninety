# Task 019: the programs list and the preview without signing in

**Goal.** Serve `list_programs` and `preview_program` exactly as `server/openapi.yaml` has them: the programs Ninety offers, and the routines a program would produce for given training maxes and preferences, computed by the engine, for a caller with no session. Nothing is stored and Hevy is not called.

**You may change:** `server/api/routes/` (a new module), `server/api/schemas/` (a new module), `server/api/app.py` (include the router only), `server/domain/` (a new package for turning contract shapes into engine values and back, if needed), `server/not_implemented_yet.txt` (remove the two IDs), `server/tests/`. Not `engine/`, not `server/openapi.yaml`, no migration, no dependency change. If the contract cannot be served with the engine as it is, stop and report the exact mismatch.

**Read first:** `CLAUDE.md` (rules 1 and 5), `docs/CONVENTIONS.md`, `docs/API.md` ("From nothing to a program"), the two operations and their schemas in `server/openapi.yaml`, `engine/README.md`, `docs/RULES-531.md` sections 3, 9 and 10, and `server/api/routes/session.py` with `server/api/deps.py` for the patterns in use (error shape, rate limit, docstrings).

**Deliver.**
1. Both operations with every status, body and error code of the contract; the rate limit the contract states for operations open to anybody.
2. No training arithmetic in the server: every weight, line and note comes from `ninety_engine` (`initial_state`, `plan`, the training max helpers, the JSON codec where it fits). The server only converts shapes and turns the engine's `ValueError` into the contract's 422 with the field it concerns.
3. Tests over HTTP: the examples of `docs/RULES-531.md` 10.1-10.3 and the week 1 notes of 9.3 come back number for number and line for line through `preview_program`; kilograms and pounds; every refusal the contract lists; a body the engine refuses is a 422 and never a 500 (include malformed weights, huge values, unknown program, missing lifts); the response carries no account data and writes no row. Each guard deleted once to watch a named test fail.

**Constraints.** About 400 changed lines of source. Technical content only in commits and PR text.

**Done when** `make check` passes and CI is green on the pull request.
