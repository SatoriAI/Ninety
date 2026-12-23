# Decisions

One dated entry per decision: the decision, why, and what was rejected. Newest first.

## 2026-12-23: Calculations are written to Hevy as pinned notes

The explanation for each exercise goes into `pinned_notes` on the routine exercise. The `notes` field is deprecated in the Hevy API and sets carry no note field. Rejected: the routine-level note, which `GET` does not return and so cannot be verified by reading back.

## 2026-12-23: Scopes are `read-workout`, `modify-routine`, `read-exercise`

`modify-routine` includes `read-routine`, so the fourth scope was redundant. `read-profile` is not requested: the display unit is a Ninety setting, and the fewer scopes the consent screen lists, the better. Scopes appear to be fixed when the OAuth app is created, so this is settled before the app exists.

## 2026-12-23: Staging runs on Railway, in its own project

Railway is already in use by the owner, and a separate project keeps a deploy token from reaching anything else. The first public address is the Railway-provided domain; an own domain is attached later. Rejected: Fly.io, which would need a new account and a first deploy with no existing conventions.

## 2026-12-23: Server persistence is SQLAlchemy 2 with Alembic

`docs/ARCHITECTURE.md` names FastAPI and Postgres and leaves the data layer open. SQLAlchemy with Alembic is the common pairing and gives a migrations check for the gate. There is no admin screen.

## 2026-12-23: The contract is written first

`server/openapi.yaml` is authored by hand and the FastAPI app is checked against it, instead of generating the schema from code. Three clients (app, MCP tools, tests) are built in parallel against the contract before the server exists.
