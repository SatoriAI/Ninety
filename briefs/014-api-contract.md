# Task 014: the first full version of the REST contract

**Goal.** Design `server/openapi.yaml` for the whole committed scope, so that the server, the app and the MCP tools can be built against it in parallel. After merge the contract is frozen: a change is its own pull request with an entry in `docs/DECISIONS.md` and a list of the tasks it affects. This is a design task; spend the effort on the shape.

**You may change:** `server/openapi.yaml`; `server/contract_check.py` and its test; the generated `app/src/api/schema.d.ts` (by `make client`, never by hand); a new `docs/API.md` if a page of prose is needed to explain flows the schema cannot; `Makefile` only if the check needs a new argument. No route implementations, no models, no migration, nothing in `engine/`.

**Read first, all of it:** `CLAUDE.md` (the nine non-negotiable rules), `docs/ARCHITECTURE.md`, `docs/CONVENTIONS.md` (API contract, Server, App), `docs/DECISIONS.md`, `docs/RULES-531.md` (sections 3, 5, 8, 9 and 13: every user action and every preference in the rules needs a way in through the API), `docs/HEVY-API-NOTES.md`, `engine/README.md` and the engine types in `engine/src/ninety_engine/` (the API mirrors their vocabulary; the engine's JSON format for weights is `{"amount": "<digits>", "unit": "kg"|"lb"}`), and the privacy screen's text in `app/src/i18n/en.ts` (what the product promises about data).

**What the contract must cover.**
1. Session: starting the Hevy OAuth flow from the web app and returning with a Ninety session (one origin; decide cookie versus bearer token for the web app and state why - `docs/ARCHITECTURE.md` says the app returns with a Ninety session token, native builds come later and cannot rely on a same-site cookie; Hevy tokens never appear in any response); reading the current session; signing out.
2. Onboarding and settings: the programs on offer with their choices (supplemental variants, TM ratios, warm-up rule), creating a program for the user from training maxes entered directly or derived from a tested or estimated 1RM (the server calls the engine; the client never computes), units, bar and plates, rounding, automatic mode, MCP writes on or off, pause.
3. The program: its current position per lift, the routines as planned with every weight and its explanation, and what is written in Hevy versus pending.
4. Proposals: after a workout, or after "recalculate now", the server holds a proposal (the verdict per lift, the new plans, the calculation, the diff against what is in Hevy). List, read, accept, reject. Accepting writes to Hevy; a stale proposal is a 409 with a code. In automatic mode proposals are applied by the server and appear in the change log.
5. The user actions the rules define: skip a lift's week, count a held workout anyway, set a training max, change unit. Each produces a proposal or an applied change by the same path.
6. Change log and undo: list changes with before and after and the calculation; undo the last change.
7. Dry run: recalculate from a past workout without writing anything.
8. Preview without login: stateless, a program, training maxes and preferences in, a planned week with explanations out. No account, nothing stored.
9. Demo mode for an account with no history.
10. Disconnecting Hevy and deleting the account, both removing everything.
11. Errors: the one body `{detail, codes, fields}`; every deliberate `code` a client can act on is enumerated in the contract (stale proposal, not connected, Hevy unavailable, free-plan routine limit reached, and the ones you find).

**Rules for the design.** Paths carry the `/api/v1/` prefix; `/health` stays. Weights are objects with a decimal string and a unit, never numbers. Closed sets are slugs. Lists that can grow are paginated the same way everywhere. Nothing in a response lets a client compute a weight: every number arrives with its explanation. Operation IDs are stable names (they become TypeScript and MCP tool names). The webhook receiver is not part of this contract. Read tools and write tools of the MCP server will call these same operations: mark in the description of each operation whether it reads or writes to Hevy, and make sure "apply" can only refer to a proposal that already exists.

**The check during build-out.** `make contract-check` today requires the running app's schema to equal the contract exactly, which a contract written ahead of the server cannot satisfy. Change the check so that: every operation the app serves must match the contract exactly; an operation in the contract that the app does not serve yet is allowed only while it is listed in a committed "not implemented yet" list that can only shrink (an entry for an operation the app does serve fails the check, and so does a served operation missing from the contract); the check still never writes the contract. Tests for each of those cases.

**Deliver** the contract, the changed check with its tests, the regenerated client, and in the pull request: a table of every operation with one line on what it is for and which scope item it serves; every decision you made where the documents were silent, with the alternative you rejected; and the questions the owner must answer. Keep to about 400 changed lines outside `server/openapi.yaml` and the generated client; the contract itself is as long as it needs to be.

**Done when** `make check` passes, CI is green on the pull request, and the generated client type-checks in the app.
