# Task 032: workouts that still wait in the queue are judged before a change is applied

**Goal.** Rules 8.7: before a manual change, a change of unit or any other proposal that is not a workout's own is applied, the server judges the workouts of that account that are announced and not yet judged, so that a workout done on the old numbers is not made `stale` by a change accepted a moment before the worker reached it. `server/` and `docs/` only; no contract change, no migration.

**Read first:** `CLAUDE.md`, `docs/CONVENTIONS.md`, `docs/RULES-531.md` 8.6 and 8.7, `docs/API.md` ("After a workout"), `docs/ARCHITECTURE.md`, `accept_proposal` in `server/openapi.yaml`, `server/domain/changes/accepting.py`, `server/domain/workouts/` (draining, judging, queueing, recalculating, asking), the note in the description of PR #35 on what is missing.

**Deliver.**
1. In `server/domain/workouts/`: one function for one account that records nothing new by itself but takes that account's `queued` workouts whatever their `not_before`, oldest first, reads each from Hevy and judges it exactly as the worker does (the same code path, not a second one), with no transaction open while Hevy answers, and says whether any is still unjudged (Hevy unavailable, unreadable). Bounded (say the bound; what is beyond it stays for the worker and counts as unjudged).
2. `accept` calls it after Hevy was reached and before `apply`, for every proposal except one whose origin is `workout` (its own workout is already judged) - follow the rules' text for which changes it concerns and say which you covered. If a workout is still unjudged afterwards, the acceptance answers 503 `hevy_unavailable` and nothing is changed. If judging made the proposal `stale` or displaced it (an assistant's proposal displaced by the workout's own), the acceptance answers what the contract says for that state.
3. The same before `undo_last_change` only if that operation is on `main` when you start; otherwise list it for that task.
4. A workout the worker claims at the same moment is judged once; an account's judging holds the account lock only as the worker does.
5. `docs/ARCHITECTURE.md`: remove the documented gap and say what happens now.

**Tests.** The case from PR #35: an assistant's training-max proposal, a workout for that track announced and still queued, the proposal accepted - the workout is judged first and displaces the proposal, nothing is `stale`; the same for a preferences change and a change of unit by the user; Hevy unavailable gives 503 with no row changed; a workout's own proposal is accepted without the extra read; the worker and the acceptance at once; another account's queue is never read; no connection or transaction held while Hevy answers. Delete each guard once with `python -B` and see a named test fail.

**Constraints.** Never call the real Hevy API. About 300 lines of source. Another open task works in `server/domain/changes/` (undo): keep your change to `accepting.py` to the one call and its handling. Full `make check` including `make secrets` before every push, never on a red gate; no force-push. Technical content only.

**Done when** `make check` passes and CI is green on the pull request.
