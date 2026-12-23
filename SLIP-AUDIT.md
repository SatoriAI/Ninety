# Slip audit: conventions for Ninety

Internal. Paths in the "Slip path" column are relative to the Slip repository. Slip settles conventions only; technology follows
`docs/ARCHITECTURE.md`. ADOPT = take as is. ADAPT = take the idea, changed as stated. SKIP = do not take.
Practice was sampled against the stated rules; where Slip does not follow its own rule, the row says "Practice:".

## 1. Repo and gate
| Pattern | Slip path | Decision |
|---|---|---|
| One repo; each half owns its lockfile and config; root holds only Makefile, compose, env example, docs | `backend/`, `frontend/`, `Makefile` | ADAPT: three parts, `engine/`, `server/`, `app/`. Engine must install and test without server dependencies |
| `make check` is the only definition of green; CI calls the same make targets or npm scripts | `Makefile`, `.github/workflows/backend.yml` | ADOPT |
| Short verb targets with a why-comment: `dev db worker migrate seed test lint schema check hooks` | `Makefile` | ADOPT names; add `test-engine`, `client`, `contract-check`, `secrets`. SKIP `tunnel`, `lan`, `messages`, `invite` |
| Pre-commit: whitespace, YAML, large files, merge markers, ruff, codespell, then full `make check`; never `--no-verify` | `.pre-commit-config.yaml` | ADAPT: hook runs only fast steps (no database, no web build). Agents push often from short-lived machines; full `make check` before the PR, and CI enforces it |
| No secret scanning anywhere | `.pre-commit-config.yaml` | GAP: add a scanner to the hook and to CI. Ninety's rules require it |
| Tool versions pinned; the same tool kept level everywhere it is named | `Makefile` (`schema`, `comment-blocks`), `.github/workflows/repository.yml` | ADOPT |
| `.env.example`: every variable, safe local defaults, a comment saying what breaks without it; a test keeps one list in it true | `.env.example`, `backend/api/tests/test_scheduler.py` | ADOPT; Hevy client secret and token encryption key listed as empty names. Add a test that every settings field is documented |
| Compose for local stack; host ports offset; worker is its own service with restart and stop grace | `docker-compose.yaml` | ADAPT: `db`, `api`, `worker`. Expo runs on the host. Pick ports that do not clash with Slip's |
| `dev` with a stub for the paid outside service, so the whole path runs with no account | `backend/clients/stub.py` | ADOPT: a stub Hevy client. It is also what agents and CI use, since real Hevy is staging only |
| A comment says why; blocks of 8+ lines fail a custom script | `scripts/check_comment_blocks.py` | ADAPT: keep the rule and limit, skip the script until review shows a need |
| No dead code; helper on the third repetition; small single-purpose modules | `CLAUDE.md` ("The bar") | ADOPT |

## 2. Backend
| Pattern | Slip path | Decision |
|---|---|---|
| Layout: `config/` (settings), `apps/<area>/` (domain), `api/` (all HTTP), `clients/` (vendors) | `backend/` | ADAPT: `server/{config,domain/<area>,api,hevy,worker,mcp}`. Areas: `accounts`, `programs`, `changes`. Import as `server.*`: run with `server/` as import root, a folder called `mcp` would shadow the MCP SDK |
| Domain never imports the web framework (holds: no hits in `backend/apps`) | `backend/apps/`, `backend/api/errors.py` | ADOPT: no FastAPI or MCP import in `domain/`; `engine/` imports nothing of ours |
| Views authorize, parse, call the domain, serialize | `backend/api/views/` | ADOPT: routers and MCP tools are both thin callers of the same domain functions |
| `views/` and `serializers/` split per resource | `backend/api/` | ADAPT: `api/routes/<resource>.py` and `api/schemas/<resource>.py` (Pydantic) |
| Domain files named for the action, not `utils` (`queue.py`, `retaking.py`, `moving.py`) | `backend/apps/receipts/` | ADOPT: e.g. `proposing.py`, `applying.py`, `undoing.py` |
| Access scoping is one mechanism, never a check written in a view | `backend/api/scoping.py` | ADAPT twice: one dependency that scopes rows to the user, and one function that every Hevy write passes through and that checks routine ownership |
| 404 for someone else's row; 401 signed out; 403 refused; 409 with a code for "state moved" | `backend/api/errors.py`, `backend/api/authentication.py` | ADOPT; a stale proposal is a 409 |
| Vendor types stop at the boundary; one ours/theirs exception pair (`ProviderError`, `ProviderUnavailable`); explicit timeout | `backend/clients/base.py`, `backend/clients/anthropic.py` | ADOPT for `server/hevy/`: only it knows Hevy payloads |
| Queue is Postgres: `FOR UPDATE SKIP LOCKED`, stall reclaim with a cap, backoff through `not_before`, attempt number as a lease | `backend/apps/receipts/queue.py` | ADOPT the design, rewritten for the new stack |
| A failure that is ours defers the job; it does not spend it | `backend/apps/receipts/queue.py` (`defer`) | ADOPT: Hevy 429, outage, token refresh in progress |
| Lock the row, then re-check state before writing after a slow outside call; save named fields only | `backend/apps/receipts/queue.py` (`no_longer_held`) | ADOPT: also the model for one token refresh at a time per user |
| Invariants are database constraints, not one code path | `backend/apps/receipts/models.py` (`one_receipt_per_client_id`) | ADOPT: unique workout ID per user for webhook idempotency |
| Worker is a separate process, stops cleanly on SIGTERM, survives a database blip | `backend/apps/receipts/management/commands/run_receipt_worker.py` | ADOPT |
| Status commands plus a scheduler that pings a dead-man's switch | `backend/apps/ops/management/commands/run_scheduler.py` | ADAPT: one queue-age check at first; no scheduler service |
| Tokens never reach a log; the route template is logged, not the path | `backend/config/logging.py`, `backend/api/errors.py` | ADOPT; also redact `Authorization` and OAuth `code`/`state` |
| Settings read in one file; a deployment refuses to start on a missing secret | `backend/config/settings.py` | ADAPT: one Pydantic settings class |
| `Decimal` for money, parsed from strings, never float | `backend/apps/receipts/models.py`, `frontend/src/lib/decimal.ts` | ADOPT for weights; strings (or integer grams) on the wire |
| Dev-only routes for testing, guarded twice | `backend/api/dev.py` | ADAPT: webhook replay and dry run on staging, same double guard, left out of the contract |
| Ruff `E F I UP B C4 DJ RUF`, 100 columns; mypy with full annotations in domain modules | `backend/pyproject.toml` | ADAPT: drop `DJ`; mypy strict for `engine/`, and for `server/` except glue |

## 3. API contract and client
| Pattern | Slip path | Decision |
|---|---|---|
| Schema is generated from code, committed, and `git diff --exit-code` catches drift | `backend/schema.yaml`, `Makefile` (`schema-check`) | ADAPT, direction reversed: `server/openapi.yaml` is written first. `contract-check` exports the FastAPI schema to a temp file and compares parsed documents; it never overwrites the contract |
| Typed client generated, committed, never hand-edited, generator pinned | `frontend/src/api/schema.d.ts` | ADOPT at `app/src/api/schema.d.ts`, generated from `server/openapi.yaml` |
| Full `/api/v1/...` paths live in the schema; headers are set once in client middleware | `frontend/src/api/client.ts` | ADOPT the path prefix. ADAPT: native has no same origin, so the client needs a `baseUrl`; the session token is attached in middleware |
| Closed sets are slugs on the wire; unknown slug shown as is | `frontend/src/features/receipts/failure.ts` | ADOPT for change status, program and failure reasons |

## 4. App data layer
| Pattern | Slip path | Decision |
|---|---|---|
| Every query is a `queryOptions` factory in one file, with hierarchical keys in one `keys` object | `frontend/src/api/queries.ts` | ADOPT: `['program']`, `['program','preview',...]`, `['changes']` |
| `unwrap` for bodies and `ensureOk` for 204 turn every failure into `ApiError` | `frontend/src/api/errors.ts` | ADOPT |
| A 401 anywhere ends the session in the cache; 4xx is never retried; one client factory shared with tests | `frontend/src/api/queryClient.ts` | ADOPT; also delete the stored token |
| `gate()` picks loading, error, empty or content; failed refetch keeps old data | `frontend/src/lib/gate.ts` | ADOPT, with its tests |
| A feature's writes live in one hook module. Practice: mostly; four sheets hold their own mutation | `frontend/src/features/spaces/useSpaces.ts`, counter-example `CreateSpaceSheet.tsx` | ADOPT, strictly |
| Mutation bodies typed from `components['schemas']`; no `any`, no suppressions (holds: none found) | `frontend/src/api/queries.ts` | ADOPT |
| Sign-in and sign-out clear the cache; navigate first, then invalidate | `frontend/src/features/auth/useAuth.ts` | ADOPT |
| A write without a connection is paused and the button says so (`MutationButton`) | `frontend/src/components/ui.tsx` | ADAPT: do not queue "apply" and "undo" offline; fail them, since the proposal can go stale |
| No global state library: server state in the query cache, view state in the URL, little context | `frontend/src/` | ADOPT |

## 5. App structure and routing
| Pattern | Slip path | Decision |
|---|---|---|
| `src/{api,components,features/<area>,i18n,lib,pages}` | `frontend/src/` | ADAPT: `pages/` becomes the Expo Router route directory `app/src/app/`, with thin route files only; tests and helpers stay outside it |
| `PascalCase.tsx` components, `camelCase.ts` logic, `useX.ts` hooks, named exports only | `frontend/src/features/receipts/` | ADOPT; the default export exists only in route files, because Expo Router needs it |
| Pure logic never lives in a `.tsx` file | `frontend/src/features/receipts/showsQuantity.ts` | ADOPT (display logic only; no weight arithmetic in the app) |
| One table of routes, one auth guard that remembers `from`, unknown path goes home | `frontend/src/routes.tsx`, `frontend/src/features/auth/RequireAuth.tsx` | ADAPT: a `(signed-in)` route group with a layout guard; demo and preview without login sit outside it; keep `from` |
| Router params are read with coercion, never cast | `frontend/src/lib/routerState.ts` | ADOPT for search params |
| Every screen sets a title, specific part first | `frontend/src/lib/useDocumentTitle.ts` | ADAPT: Expo Router `Head` or screen title |
| Back controls name their destination; a finished flow replaces its history entry | `frontend/src/components/HistoryTrail.tsx` | ADAPT: keep the behaviour, use `replace`/`dismissTo`; no custom trail |
| Preloaded chunks, service worker, update narration | `frontend/src/components/preloadable.tsx`, `frontend/src/features/updates/` | SKIP: PWA work with no need yet |
| All colours and type sizes are tokens in one place; shared primitives in `ui.tsx`; no component library | `frontend/src/index.css`, `frontend/src/components/ui.tsx` | ADAPT: one token file and one primitives file. Ninety gets its own look; no Slip colours, fonts or marks |
| 48px controls, visible focus, two-step confirm that names the cost | `frontend/src/components/ui.tsx` (`ConfirmAction`) | ADOPT: undo and account deletion |
| No toasts; errors sit beside the control | `CLAUDE.md` | ADOPT |

## 6. Errors
| Pattern | Slip path | Decision |
|---|---|---|
| One module maps domain exceptions to responses; no `try` in views | `backend/api/errors.py` | ADOPT as FastAPI exception handlers |
| Body is `detail` plus `codes`; field errors are top-level keys | `backend/api/errors.py` | ADAPT: `{detail, codes, fields}` with field errors under `fields`; override FastAPI's 422 list so there is one shape. Belongs in the first `openapi.yaml` |
| Client branches on `codes`, never on a sentence | `frontend/src/api/errors.ts` (`hasCode`) | ADOPT |
| `errText(error, t)` is the only path from error to screen; `fieldText` for one field; HTML and long bodies refused | `frontend/src/api/errors.ts` | ADOPT |
| Unhandled exception is a JSON 500 with a neutral sentence | `backend/api/errors.py` | ADOPT |

## 7. i18n and copy
| Pattern | Slip path | Decision |
|---|---|---|
| Every UI string is a key named by screen and role; placeholders are type-checked | `frontend/src/i18n/messages/en.ts`, `frontend/src/i18n/t.ts` | ADAPT: one English catalogue and a small typed `t`. No second language, provider, plural forms beyond English, or split catalogue |
| Backend translations by `Accept-Language` | `backend/locale/` | SKIP: UI is English only |
| Formatters take an explicit locale; dates are built in local time | `frontend/src/lib/format.ts` | ADOPT; the unit (kg/lb) is passed the same way |

## 8. Tests
| Pattern | Slip path | Decision |
|---|---|---|
| Test names are sentences (`test_a_non_member_cannot_rename_a_space`); one behaviour each | `backend/api/tests/test_space_access.py` | ADOPT |
| Backend tests in one folder, one file per behaviour area, against real Postgres; fixtures in `conftest.py`, factories as `make_x` | `backend/api/tests/`, `backend/conftest.py` | ADAPT: `engine/tests/` and `server/tests/` |
| A guard counts only if deleting it makes a named test fail | `CLAUDE.md` ("The bar") | ADOPT: ownership, signature, proposal and undo checks |
| Fixtures use the real path (`enqueue`, `claim_next`), not hand-made states | `backend/api/tests/conftest.py` | ADOPT |
| Frontend tests sit beside the file: `x.test.ts` in node for logic, `X.browser.test.tsx` in real Chromium at phone size with touch; no jsdom | `frontend/vitest.config.ts`, `frontend/vitest.browser.config.ts` | ADAPT: keep the split and the names; the runner is an open question below |

## 9. CI and deploy
| Pattern | Slip path | Decision |
|---|---|---|
| A workflow per half, cheapest step first, database job after static checks; read-only token, timeouts, cancel superseded runs, no persisted credentials | `.github/workflows/` | ADOPT |
| `paths:` filters on workflows; the file itself warns they block required checks | `.github/workflows/backend.yml` | ADAPT: no path filters, because Ninety wants protected `main` |
| Actions pinned by SHA, weekly grouped Dependabot, shared composite setup actions, `--locked` installs | `.github/dependabot.yml`, `.github/actions/` | ADOPT |
| Version bump guard and `CLAUDE.md` line budget | `scripts/version_guard.sh`, `.github/workflows/repository.yml` | SKIP for now: cost without a current problem |
| Railway settings as code: plan comment on the PR, applied on merge, destructive plans refused, secret values stay on the host | `.railway/railway.ts`, `.github/workflows/railway.yml` | ADAPT if Railway is chosen: a separate Railway project, since the deploy token covers a whole environment; no personal values in the file, as the repo becomes public; keep the fork guard |
| Deploy waits for CI; migrations run before the release; health check | `.railway/railway.ts` | ADOPT for staging. Note: a failed Dependabot run also blocks the deploy |

## 10. Commits, PRs and docs
| Pattern | Slip path | Decision |
|---|---|---|
| Squash merge, one commit per PR; subject is one imperative sentence about the effect, no `feat:` prefix, no full stop, `(#N)` added by GitHub | `git log` | ADOPT |
| PR body: What or Why, How, Tests (including guards deleted), Deploy notes, known limits. No template file exists | `git log -4` | ADAPT: add `.github/pull_request_template.md` with those headings plus the task brief; technical content only |
| Rules in `CLAUDE.md`, reasoning elsewhere; conventions updated in the same PR | `CLAUDE.md`, `docs/decisions/` | ADAPT: rules in `docs/CONVENTIONS.md`; `CLAUDE.md` stays short |
| One decision file per area with an index. Practice: the index misses two files | `docs/decisions/README.md` | ADAPT: a single `docs/DECISIONS.md`, one dated entry each: decision, why, rejected options. Split only if it gets long |
| README order: status, quick start, configuration table, workflows, structure, operations | `README.md` | ADOPT |

## Differences to ask the owner about

Until answered, `docs/ARCHITECTURE.md` holds; "default" is what it says, or my suggestion where it is silent.

1. **Session:** Slip uses cookies and keeps session tokens away from JavaScript; Ninety returns a session token to the app. Default: token, in secure storage on native. Open: an HttpOnly cookie on web?
2. **Backend stack:** Django, its ORM, migrations and admin against FastAPI. Default: FastAPI with SQLAlchemy and Alembic (suggestion). There will be no admin screen.
3. **Client stack:** React, Vite and React Router against Expo and Expo Router. Default: Expo.
4. **Styling:** Slip uses Tailwind v4. Default: React Native `StyleSheet` plus a token file (suggestion); the alternative is NativeWind.
5. **TypeScript lint and format:** Slip uses oxlint and no formatter (no semicolons, single quotes, about 100 columns, by hand). Default: oxlint and the same style, but enforced by a formatter, since several agents write code (suggestion).
6. **App tests:** Vitest in node and Chromium against Expo's usual Jest setup. Default: Vitest for logic, Playwright on the web build for flows (suggestion).
7. **Versions:** Slip runs Python 3.13, Node 22, Postgres 17, uv and npm. Default: the same, once Node is checked against Expo SDK 58.
8. **Hosting:** Slip is on Railway; Ninety allows Railway or Fly.io. Default: Railway, in its own project (suggestion).

## Proposed gate for Ninety

`make check`, cheapest first. CI runs the same targets; the pre-commit hook runs steps 1 to 3.

1. `make secrets`: secret scan of the change (CI: full history).
2. `make lint`: ruff check, ruff format check, mypy over `engine` and `server`; TypeScript lint and `tsc --noEmit` in `app`.
3. `make test-engine`: engine unit, spreadsheet and Hypothesis tests. No database or network.
4. `make contract-check`: FastAPI schema equals `server/openapi.yaml`; regenerated TypeScript client has no diff.
5. `make migrations-check`: models and migrations agree (needs Postgres, `make db`).
6. `make test-server`: server tests on real Postgres with the stub Hevy client, including the ownership test for every write.
7. `make test-app`: app logic tests, then `make build-web` (Expo web export), then browser tests on that build.
