# Task 010: webhook receiver that records raw requests

**Goal.** `POST /webhooks/hevy` accepts Hevy's `workout.created` delivery, records the raw request for replay, and answers 200 at once. Nothing is processed yet: no queue, no Hevy call.

**You may change:** `server/` (routes, a `domain/webhooks/` area with its model, `config/settings.py`, the entry point `server/api/app.py`, tests), migration **`0002`** (the number is assigned to you; no other migration), `.env.example`, `README.md`. Not `server/openapi.yaml` (the receiver is not part of the client contract: keep it out of the schema), not `engine/`, not `app/`, not `docs/`.

**Read first:** `docs/HEVY-API-NOTES.md` (webhook facts, verified section), `docs/ARCHITECTURE.md` (Webhook), `docs/DECISIONS.md` (recordings live 14 days; disconnect removes them), `docs/CONVENTIONS.md` (Server), `CLAUDE.md` rules 7 and 9.

**Deliver.**
1. The route: reads the raw body with a size limit (refuse above it), stores one row (received time, the body exactly as received, the headers with `Authorization`, `Cookie` and the signature value removed, whether the signature was valid, and the `workoutId` / `userId` parsed from the body when it is JSON of the expected shape), answers 200 with an empty JSON object. Only status 200 counts as delivered for Hevy, so every recorded request answers 200.
2. Signature: `Hevy-Signature` is `sha256=` plus the hex HMAC SHA-256 of the raw body keyed with the OAuth client secret. Setting `HEVY_CLIENT_SECRET` (a secret, required outside local mode once the OAuth task lands - for now optional everywhere, and say so beside it). With the secret set: a valid signature is recorded as valid; a missing or wrong one is answered 401 in the one error shape and NOT recorded. Without the secret: the request is recorded with validity unknown. Constant-time comparison; the secret and the signature never reach a log or a row.
3. Retention: a function that deletes recordings older than 14 days, with a test, called from one place that a scheduled job will use later (do not build a scheduler).
4. `/webhooks` joins the path roots that never fall through to the web app (see `server/api/web_app.py`), with a test.
5. Tests against real Postgres: valid, invalid and absent signature with and without the secret; an oversized body; a body that is not JSON (recorded, 200); the stored headers contain no credential; the same delivery twice is two rows (deduplication belongs to processing, not recording); retention. Each guard deleted once to watch its test fail, listed in the PR.

**Constraints.** About 400 changed lines excluding lock files. Identifiers in test data are obviously fake. Technical content only: the repository is public.

**Done when** `make check` passes and CI is green on the pull request.
