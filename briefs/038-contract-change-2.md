# Task 038: the second contract change

**Goal.** `server/openapi.yaml` says what the server does and gives the clients the few facts they have had to infer. Contract first, then the server follows it, then the client is regenerated. `server/openapi.yaml`, `server/`, `docs/`, and the generated `app/src/api/schema.d.ts` only (`make client`); no change to app code - if a renamed or removed field would break the app's build, do not rename or remove it: this change only adds fields, adds enum values and rewords.

**Read first:** `CLAUDE.md`, `docs/CONVENTIONS.md` (contract), `docs/API.md`, `docs/ARCHITECTURE.md`, the whole of `server/openapi.yaml`, `server/api/schemas/`, and how PR #34 did the first contract change (its description quotes every text old and new: do the same).

**Changes, each decided. Where one cannot be done as written, stop and report that one and do the rest.**
1. **`Proposal.first_change`** (boolean, required): true when accepting this proposal would be the first change of the account - the one that takes the copy of the user's routines and that Ninety cannot undo. The server knows; the app stops inferring it. Say in `accept_proposal` that such a change cannot be undone.
2. **`Proposal.demo`** (boolean, required): true when accepting it makes or keeps a demo program (from the stored `demo_after`).
3. **`Effect.replaces`** (boolean per `RoutineChange`, required): true when accepting writes over a routine that exists in Hevy, so a client warns from a fact and not from the presence of `before`. Keep `before` as it is.
4. **`Verdict.name`**: the lift's display name beside its slug, as tracks have.
5. **409 `proposal_pending`** carries the ID of the proposal that holds the track, in the error body's details, wherever that code is answered (`propose_*`, `propose_count_anyway`); the error schema gains the optional field.
6. **`RoutineWrite.failure` / `ProgramRoutine.failure`** gain two values, and the server uses them: `taken_over` (a newer change owes this routine now; this one will never write it) and `not_written_by_ninety` (Ninety itself declined: no single built-in exercise for a lift, or a routine or folder it will not touch) - today both hide under `hevy_unavailable` or `hevy_refused`. `hevy_unavailable` again means only that Hevy did not answer for 24 hours. A migration only if a stored constraint lists the values (number **0011**); existing rows keep what they have.
7. **`Change.applied_by`** and the change of kind `undo`: say in the schema what an undo's fields mean (`undoes`, no `proposal_id`, finishing it is sending `undo_last_change` again), so a client need not guess.
8. **`recalculate` in automatic mode** - text and behaviour together: a workout whose proposal the user rejected, or whose change was undone, is never accepted by the server when it is judged again; it gets a proposal that waits. Everything else as today. Change `server/domain/workouts/` accordingly, with tests, and the test from PR #44 that expects the old behaviour.
9. **`propose_count_anyway`**: 422 on `track` when the workout cannot be counted for that track (the server does this already). And: after a count by hand was undone, the workout can be counted by hand again - `can_count` and the server follow the 8.7 exception for the undone workout (the lift still stands where it stood before the undone change). Text, code, tests.
10. **`dry_run`**: say that it can answer `paused` and `awaiting_decision`, that without a workout it skips a newest workout it cannot read, and that for an undone workout it says what `recalculate` would do (the server change for that is in another open pull request; only the text here).
11. **Lists**: say what `list_workouts`, `list_changes` and `list_proposals` are sorted by (Ninety's own ID, newest first).
12. **Errors every operation can answer**: 413 for a body over the limit, 429 `rate_limited` with `Retry-After`, 503 `hevy_unavailable` where an operation reads Hevy (also when Hevy refuses or answers in a shape Ninety cannot read) - listed once in the document and on the operations, as the server already answers them.
13. **A 503 from `accept_proposal` or `undo_last_change`** can have judged workouts that waited (they keep their verdicts); the proposal and the program are unchanged. One sentence each.
14. **`written`**, `pending` texts: keep as they are unless 6 makes a sentence false.

**Deliver.** The contract; the server serving every new field and value with tests per item; `make client`; `docs/API.md` and `docs/ARCHITECTURE.md` in step; the PR description quoting every changed text, old and new, and listing every added field and value.

**Constraints.** Nothing removed or renamed; no operation added. `make contract-check` passes; the regenerated client compiles with the app unchanged (`make lint`, `make test-app`). About 500 lines of source apart from the contract. Never call the real Hevy API. Full `make check` including `make secrets` before every push, never on a red gate; no force-push. Another pull request is open in `server/` (`delete_account`, `dry_run` for an undone workout, `docs/ARCHITECTURE.md`): merge `origin/main` when it lands. Technical content only.

**Done when** `make check` passes and CI is green on the pull request.
