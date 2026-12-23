# Decisions

One dated entry per decision: the decision, why, and what was rejected. Newest first.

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
