# Task 033: the worker that finishes what a change owes (026 b2)

**Goal.** A routine that an accepted change owes and Hevy does not hold yet is written without the user asking again, for 24 hours, and then ends as failed. Plus one correction to what a write records. `server/` only (and `docs/`); no route, no contract change.

**Read first:** `CLAUDE.md` (rules 2, 3, 4, 6, 9), `docs/CONVENTIONS.md`, `docs/ARCHITECTURE.md` (changes and writes), `docs/API.md`, the `RoutineWrite` and `Change` text in `server/openapi.yaml`, `/home/user/Ninety-internal/briefs/026-writing-to-hevy.md` with its addendum, the two review comments on PR #35 (sections "What the retry worker and undo must not get wrong"), `server/domain/changes/`, `server/domain/hevy_routines/`, and `server/worker/` as the workouts task left it.

**Deliver.**
1. **The first reading is kept.** Today a later try overwrites `replaced`. Keep what the routine held before this change first touched it beside the newest reading (a column of its own; migration **0008**), never overwritten once set. `replaced`, `read_at` and `differed` keep meaning the newest reading right before the write. Document which one an undo writes back: the first reading, unless it is absent. Test: a write arrives without an answer, the user trains, the accept is sent again - the routine from before the change, with the user's own exercise, is still in the record.
2. **`python -m server.worker.finish_changes`**: rounds, like the workout worker. Each round finds routines whose `program_routines.hevy` is `pending`, a bounded number, fairly across accounts, and tries each once through `finish_routine` with a gate built from the row's account. It honours the hold (`writing_since`, 15 minutes) and never treats a held routine as failed. Backoff between tries of one routine (say when; nothing in a tight loop against Hevy).
3. **24 hours.** Counted from `pending_since`, which a retry never resets. After that the routine ends `failed` with `hevy_unavailable`, in the change's row and the program's, and nothing more is tried until the user accepts again.
4. **A routine a newer change took over**: the older change's row can no longer be written. End it truthfully (what the contract's states allow; say which and why) so that no `pending` stays for ever.
5. **Tokens that Hevy no longer accepts, a missing connection, a paused account, a removed account**: each ends or waits as the contract says (`hevy_not_connected` and so on); an account being removed is not written to.
6. **Assistant-made changes** are finished by the worker whatever `mcp_writes` says now: the switch gated the request that accepted (decided; `docs/ARCHITECTURE.md` says so).
7. Logs: slug, status, account ID; no token, no routine content.
8. `docs/ARCHITECTURE.md` and the deployment note in `README.md` or wherever services are listed, if that file is in `docs/`; otherwise report what the orchestrator must add.

**Tests.** Every write path keeps proving the ownership check (the gate); the worker never writes a routine Ninety does not own, never a workout; two workers at once write a routine once; a crash at each step leaves nothing `pending` for ever and nothing written twice; 24 hours by a moved clock; the first reading; migration 0008 up, down, up with rows. Delete each guard once with `python -B` and see a named test fail.

**Constraints.** Never call the real Hevy API. About 500 lines of source. Full `make check` including `make secrets` before every push, never on a red gate; no force-push. Technical content only.

**Done when** `make check` passes and CI is green on the pull request.
