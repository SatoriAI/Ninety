# Decisions

One dated entry per decision: the decision, why, and what was rejected. Newest first.

## 2026-12-23: The engine types are frozen

The types in `engine/src/ninety_engine/` (`weights`, `program`, `prefs`, `state`, `plans`) and the signatures in `core` are the contract the core, the server and the tests are written against. Changing a field, a member or a signature is its own pull request with an entry here. Not a change of shape, and so allowed in ordinary tasks: function bodies, methods and read-only properties on `Weight` for exact arithmetic and for text (each computed weight made through one private constructor that takes a finite, non-negative `Decimal`), validation, an engine-owned JSON codec, and tests.

A definition carries a `revision` and a state records the revision it was written under. Changing any value of a published definition, or any arithmetic that changes a plan, needs a new revision and a migration of stored states; the core refuses a state written under another revision. A test pins the content of `FIVE_THREE_ONE` at its revision: when it fails after a real change of value, bump the revision; when it fails after a change of spelling only (a renamed or reordered field), re-pin without a bump.

Known limits of the program format, recorded instead of solved: a rule that adds weight when the total reps of a session reach a number (GZCLP T3), and more than one bar or plate set in one program.

## 2026-12-23: Recorded webhook requests live for 14 days

The webhook receiver keeps each raw request (headers without credentials, and the body, which carries a workout ID and a user ID) so that a delivery can be replayed while the loop is being built and debugged. A recording is deleted after 14 days and when its user disconnects. The privacy page discloses it. Rejected: keeping recordings indefinitely, and not recording at all, which would leave a failed delivery impossible to reproduce.

## 2026-12-23: Disconnecting removes everything, not only account deletion

The Hevy developer terms require deletion when a user disconnects, so disconnect and account deletion run the same removal and it covers every row tied to the user. The change log stores the routine as it was before each write; because Hevy copies a finished workout's values into the routine, that snapshot can contain weights and reps from the last workout, and the privacy page says so.

## 2026-12-23: Calculations are written to Hevy as pinned notes

The explanation for each exercise goes into `pinned_notes` on the routine exercise. The `notes` field is deprecated in the Hevy API and sets carry no note field. Rejected: the routine-level note, which `GET` does not return and so cannot be verified by reading back.

## 2026-12-23: Scopes are `read-workout`, `modify-routine`, `read-exercise`

`modify-routine` includes `read-routine`, so the fourth scope was redundant. `read-profile` is not requested: the display unit is a Ninety setting, and the fewer scopes the consent screen lists, the better. Scopes appear to be fixed when the OAuth app is created, so this is settled before the app exists.

## 2026-12-23: One deployed environment, on Railway, one origin

Ninety runs as services named `Ninety-*` in the owner's existing shared Railway project, in its single `production` environment, on the Railway-provided domain. There is no separate staging environment: wherever the documentation says "staging", it means this deployment. The API service also serves the exported web app, so the browser talks to one origin and the server needs no CORS. Rejected: a project of its own (the owner keeps his services in one project), a second environment (nothing to protect yet), and separate UI and API services (two origins, CORS, and a second domain for the OAuth redirect).

Railway settings are made through the Railway API for now and listed in `README.md`. Settings as code, applied on merge, would need a project token in this repository whose reach is the whole shared environment; that is revisited when the service set is stable.

## 2026-12-23: 5/3/1 advances each lift on its own

Every lift keeps its own week counter, so the routine for a lift is recalculated as soon as that lift's session is done, and a skipped day holds back only its own lift. Rejected for now: advancing the whole week together, where three workouts out of four change nothing in Hevy and one missed day blocks the week. It may return as a selectable mode once the first mode is complete.

## 2026-12-23: Server persistence is SQLAlchemy 2 with Alembic

`docs/ARCHITECTURE.md` names FastAPI and Postgres and leaves the data layer open. SQLAlchemy with Alembic is the common pairing and gives a migrations check for the gate. There is no admin screen.

## 2026-12-23: The contract is written first

`server/openapi.yaml` is authored by hand and the FastAPI app is checked against it, instead of generating the schema from code. Three clients (app, MCP tools, tests) are built in parallel against the contract before the server exists.
