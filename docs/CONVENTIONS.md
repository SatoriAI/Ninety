# Conventions

How code in this repository is written. Technology and versions are in `docs/ARCHITECTURE.md`; the reasons behind a choice are in `docs/DECISIONS.md`. When you establish, change or retire a convention, update this file in the same pull request.

## The bar

- Small, single-purpose modules with obvious names. A file is named for what it does (`proposing.py`, `undoing.py`), never `utils`.
- No speculative abstraction. A repeated shape becomes a helper on its third occurrence. A repeated guard becomes one function at once, because a copy that lacks it is the bug.
- No dead code and no commented-out code.
- Types at every boundary. TypeScript `strict`, no `any`, no inline lint suppressions. Python is fully annotated; mypy is strict for `engine/` and for `server/`.
- A comment says why, never what. Longer than seven lines belongs in `docs/DECISIONS.md`.
- A guard counts only if deleting it makes a named test fail. This applies above all to the ownership check, the webhook signature check, the proposal check and undo.
- Tests read as documentation: one behaviour per test, named as a sentence (`test_a_partial_workout_does_not_advance_the_program`).

## Gate

`make check` is the only definition of green. CI runs the same targets. Cheapest first:

1. `make secrets`: secret scan.
2. `make lint`: ruff check, ruff format check, mypy; TypeScript lint and `tsc --noEmit`.
3. `make test-engine`: no database, no network.
4. `make contract-check`: every operation the app serves equals its definition in `server/openapi.yaml`, every operation it does not serve yet is listed in `server/not_implemented_yet.txt`, and the regenerated TypeScript client has no diff.
5. `make migrations-check`: models and migrations agree.
6. `make test-server`: real Postgres, stub Hevy client.
7. `make test-app`: logic tests, the web build, browser tests on that build.

The pre-commit hook runs steps 1 to 3. Run the full gate before opening a pull request. Never `--no-verify`. Tool versions are pinned and kept level everywhere they are named.

`.env.example` lists every variable with a safe local default and a comment saying what breaks without it. Secrets appear there as empty names. A test holds the list to the settings class.

## Engine (`engine/`)

- Pure functions. No network, no database, no clock, no randomness. It imports nothing from `server/` and installs without server dependencies.
- Weights are `Decimal`, built from strings or integers. A `float` anywhere near a weight fails review.
- A program is data. Adding a program adds a definition and tests, never a branch in the core.
- Every number is produced together with its explanation. There is no second pass that reconstructs one.
- The engine implements `docs/RULES-*.md`. A behaviour not written there is added to the document first.
- Every change ships with tests: fixture tables from the rules document plus Hypothesis properties.

## Server (`server/`)

Layout, imported as `server.*`:

```
server/config/        settings (one Pydantic class), logging
server/domain/<area>/ accounts, programs, changes: business rules and models
server/api/           all HTTP surface: routes/<resource>.py, schemas/<resource>.py, errors.py, deps.py
server/hevy/          the only code that knows Hevy payloads
server/worker/        queue and worker process
server/mcp/           MCP tools
server/tests/
```

- Routes and MCP tools authorize, parse, call the domain, serialize. Both call the same domain functions. `server/domain/` imports neither FastAPI nor the MCP SDK.
- **Row scoping is one dependency.** No route writes its own "does this belong to the user" check. Someone else's row is a 404.
- **Every write to Hevy goes through one function, which checks ownership before sending and records the state before and after.** Nothing else in the codebase may call the adapter's write methods; a test enforces this.
- **Vendor types stop at `server/hevy/`.** It raises only `HevyError` (theirs: the request is wrong) and `HevyUnavailable` (ours to retry: 429, outage, timeout), and every call takes an explicit timeout.
- **The queue is Postgres**: `SELECT ... FOR UPDATE SKIP LOCKED`, stalled jobs reclaimed a capped number of times, backoff through `not_before`. `HevyUnavailable` defers a job; it does not spend an attempt.
- After a slow outside call, lock the row and re-check state before writing, and save named fields only. Token refresh follows the same shape: one refresh at a time per user.
- **A route gets its database session from `SessionDep`** (`server/api/deps.py`): one transaction per request, committed before the response is sent and rolled back when the route raises. Routes and domain functions never commit. The one exception is a function that calls Hevy: while Hevy answers it holds no transaction and no connection of the pool, so it opens short transactions of its own before and after the call. What has to be kept out meanwhile is kept out by an advisory lock (`try_advisory_lock` in `server/domain/accounts/advisory_locks.py`), as for a token refresh and for each write to Hevy. That lock has a connection of its own, outside the pool, and a request holds one at a time. Routes that use a session are plain `def`, not `async def`. A session used after its request has ended (a background task, a streaming response) raises; such work opens its own session from the factory.
- **Nothing in a request waits for a connection.** `SessionDep` and `SessionFactoryDep` give the request a place first (`server/api/admission.py`), and there is a connection for every place. So a route takes one of the two and never both, which a test holds, and never gets at the factory in another way. An MCP tool is admitted through `Admission.admit`. A dependency that reads the body itself comes before them. A new kind of slow work gets a lane of its own, and all lanes together stay at 30 of the 40 worker threads or fewer. A dependency that does not block is `async`, so that it takes no thread.
- **A route that waits for Hevy** takes `SessionFactoryDep` and learns who is asking from `CurrentCaller`, or `UserCaller` where assistants are refused. It takes nothing built on `SessionDep` (`CurrentSession`, `UserSession`, `AccountRowsDep`), whose transaction would stay open while Hevy answers. Its domain function has one transaction before the call, asks Hevy with none open, and has one after it. Two sessions are never open at once. Ownership is checked inside those transactions.
- **No value from a row reaches a log.** The engine rewrites every database error to its type, SQLSTATE and constraint name where the error is created. That covers bound values only: a value is always bound, never interpolated into SQL text, which is still printed.
- An invariant is a database constraint, not one code path. Webhook idempotency is a unique constraint on the user and workout ID.
- The worker is its own process. It stops cleanly on SIGTERM and survives a database blip.
- Settings are read in one place. A deployment refuses to start on a missing secret.
- Tokens, `Authorization` headers and OAuth `code`/`state` never reach a log. The route template is logged, never the path.
- **An MCP tool is a REST operation:** it gives `answer` (`server/mcp/tools.py`) the route function and returns the contract's model. It computes nothing, opens no session of its own and never sees the token. `offered` gives it its description, annotations and scopes; its name is that of its function and is written nowhere else. The endpoint and `AssistantTools` both refuse a call without the scopes. `server/tests/mcp_tools.json` pins what is listed. A tool whose operation waits for Hevy needs a lane of its own first.
- **The OAuth endpoints answer in the shapes of their RFCs,** never in the error body of the contract, also where a shared limit refuses: their route class (`OAuthRoute`) turns it. What a stranger sends them is read by an `async` dependency that comes before `SessionDep`, so a request that is refused, or waits for a client's host, has no place and no connection. Every answer to a redirect address is built by `with_answer`, which is what puts `iss` in it.
- Staging-only routes (webhook replay, dry run switches) are mounted only when enabled and re-check the flag at request time. They are not part of the contract.
- Ruff rules `E F I UP B C4 RUF`, 100 columns.

## API contract

- `server/openapi.yaml` is written first and is the source of truth. `contract-check` compares the running app's schema with it and never overwrites it. A change to the contract is its own pull request. A contract pull request that adds an operation adds its ID to `server/not_implemented_yet.txt`; implementing the operation removes it, and nothing else changes that list. `docs/API.md` explains how the operations fit together.
- Paths carry the full `/api/v1/...` prefix.
- Weights are decimal strings on the wire, always with their unit beside them.
- Closed sets (program, change status, failure reason) are slugs. A client prints an unknown slug as it came.
- Status codes: 401 signed out, 403 refused, 404 not found or not yours, 409 with a code when state moved (a stale proposal), 422 never in FastAPI's default shape.
- **One error body: `{detail, codes, fields}`.** `detail` is a sentence a person can be shown, `codes` is what a client branches on, `fields` maps a field name to its messages. Domain exceptions are mapped in `server/api/errors.py`; routes contain no `try`. An unhandled exception is a JSON 500 with a neutral sentence.

## App (`app/`)

```
app/src/app/          Expo Router routes: thin files, default export only here
app/src/api/          generated schema.d.ts, client, queries, errors
app/src/components/   shared primitives (ui.tsx), tokens
app/src/features/<area>/
app/src/i18n/         en.ts and a typed t()
app/src/lib/          pure helpers
app/browser-tests/    what serves the web build to the browser tests, on a port of the checkout
```

- `PascalCase.tsx` components, `camelCase.ts` logic, `useX.ts` hooks, named exports. Pure logic never lives in a `.tsx` file.
- **No training logic and no weight arithmetic.** The app prints what the API returned.
- The TypeScript client is generated from `server/openapi.yaml`, committed and never edited by hand. The session token and base URL are set once, in client middleware.
- Every query is a `queryOptions` factory in `api/queries.ts` with hierarchical keys from one `keys` object (`['program']`, `['program', 'preview']`, `['changes']`).
- Every `queryFn` and `mutationFn` wraps the result in `unwrap` (or `ensureOk` for a 204), which throws `ApiError`. A 401 anywhere ends the session: cache cleared, stored token deleted. A 4xx is never retried.
- Screens gate through `gate()`: loading, error, empty, content, in that order. A failed background refetch keeps the data it had.
- A feature's writes live in one hook module. Mutation bodies are typed from `components['schemas']`.
- "Apply" and "undo" are never queued offline. Without a connection they fail and say so, because a proposal can go stale.
- No global state library. Server state lives in the query cache, view state in the URL.
- Signed-in screens sit in a `(signed-in)` route group whose layout is the one auth guard; it remembers where the user was going. Preview without login and demo sit outside it. Route params are read with coercion, never cast.
- A finished flow replaces its history entry. A back control names its destination.
- Colours, spacing and type sizes are tokens in one file. Shared primitives live in `components/ui.tsx`. No component library.
- Every control is at least 48px high with a visible focus state. A destructive or hard-to-reverse action is a two-step confirm whose armed label names the cost.
- No toasts. An error renders through `errText(error, t)` beside the control that caused it, and never discards what the user typed. The client branches on `codes`, never on a sentence.
- Every UI string is a key in `i18n/en.ts`, named by screen and role. Formatters take the locale and the unit explicitly.
- Tests sit beside the file: `x.test.ts` for logic in node, browser tests against the web build in Chromium at phone size. No jsdom.

## CI and deploy

- One workflow per part, cheapest step first, read-only token, timeouts. A superseded run is cancelled on a pull request and never on `main`. No `paths:` filters. Actions are pinned by SHA. Installs use the lock file.
- The browser tests of the app run in shards, `app-browser`. `app` is the job to wait for: it fails when a part of it did not succeed, and when the shards together ran another number of tests than the suite has.
- `main` deploys to staging after CI passes. Migrations run before the release. The service exposes `/health`.
- Hosting settings live in the repository as code, without secret values.

## Commits and pull requests

- One task, one branch, one pull request, squash-merged.
- The subject is one imperative sentence about the effect, with no type prefix and no full stop: `Refuse a routine write when the routine is not owned`.
- The pull request body follows `.github/pull_request_template.md`: task brief, what and why, how, tests (including which guard was deleted to watch a test fail), deploy notes.
- Technical content only.

## Decisions

`docs/DECISIONS.md` holds one dated entry per decision: the decision, why, and what was rejected.
