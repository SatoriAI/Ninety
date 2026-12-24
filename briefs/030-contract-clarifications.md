# Task 030: contract clarifications

**Goal.** Bring `server/openapi.yaml` in line with decisions taken since it was frozen. Descriptions and one nullability; no operation added or removed, no new field. The contract is frozen (`docs/DECISIONS.md`): this pull request is the contract change, and it says so.

**You may change:** `server/openapi.yaml`, the generated client (`make client`, `app/src/api/schema.d.ts` - generated, never by hand), server schemas and routes only where a description or a nullability must follow for `make contract-check` to pass, their tests, `docs/API.md` (only to keep the two in step), `docs/DECISIONS.md` (one entry). Nothing else.

**The changes, each from a recorded decision:**
1. `ProposalStatus` / the `status` description: a proposal nobody accepts or rejects becomes `stale` 30 days after it was made, whatever its origin (`docs/API.md`).
2. `Workout.started_at` may be null: a workout that was never read from Hevy (`queued` for the first time, or `failed` before a read) has no start time. Say when it is null.
3. `Workout.can_count`: false for a workout that is `stale`, and for one held as `awaiting_decision`; a workout that waited for a proposal that was then accepted is `stale` and cannot be counted (`docs/API.md` "After a workout", `docs/RULES-531.md` 8.7). Remove any sentence that says such a workout can be counted by hand.
4. Workouts whose proposal became `stale` (expired, or the program moved): queued and judged again; no sentence may say `recalculate` is what counts them again.
5. `RoutineFailure`: describe `hevy_refused` so that it covers the case where Ninety could not write a routine because Hevy has no single built-in exercise for one of the lifts, or because a routine or folder in Hevy is in a state Ninety will not touch; do not add an enum value.
6. `RoutineWrite` / the effect of a proposal: say that an update of a Ninety routine replaces the whole routine in Hevy (title, exercises, sets, pinned notes, rest times), so changes the user made to it in Hevy are lost.
7. `Proposal.proposal_id` on a workout and the hand count by an assistant: state the rule as it is implemented literally (names only proposals of origin `workout` or `user`); if the text is already exact, leave it.

For each: quote the old and the new text in the PR. Where a description change would alter behaviour that is implemented and tested, stop and report instead of changing code. Run `make client`, `make contract-check` and the full `make check`; never push on a red gate; no force-push. Technical content only.

**Done when** `make check` passes and CI is green on the pull request.
