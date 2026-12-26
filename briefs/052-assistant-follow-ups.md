# Task 052: what the review of the assistant's tools left over

**Goal.** An assistant that repeats itself can neither fill the user's list nor slow the user's app much, and does not present sample weights as real. `server/` and `docs/` only.

**Read first:** `CLAUDE.md`, `docs/CONVENTIONS.md`, the review comment on PR #60 (`gh api "repos/SatoriAI/Ninety/issues/60/comments?per_page=100" --jq '.[-1].body'`; suggestions 1 to 6) and suggestion 5 of the comment on PR #59, `server/mcp/tools.py`, `server/api/routes/mcp.py`, the admission code, and how proposals become stale in `server/domain/changes/`.

**Deliver.**
1. **Stale proposals of an assistant are bounded.** When an assistant's new proposal is stored, in the same transaction and under the same lock, all but the account's 20 newest stale proposals of assistants are deleted. Never touched: proposals of the user or of a workout, pending, applied or rejected ones, and any that a change, a workout or anything else refers to. No migration and no clean-up job. The contract says it where it describes stale proposals, if anything there would become untrue otherwise. A cursor or an ID of a deleted one behaves as one that never existed.
2. **A smaller share for `/mcp`.** Of the account's five places a request to `/mcp` can hold at most two at once; the third waits as any request without a place does, and gets 429 with `Retry-After` in the end. The app keeps all five when no assistant is busy. Measure, with four looping calls, how long accepting a proposal and reading the program take before and after.
3. **Demo.** The descriptions of `preview_next_session` and `explain_weight` say that `get_program` tells whether the program is a demo with sample weights, and that such weights are not the user's own.
4. The description of `propose_training_max` says that a finished workout or a change of the user's for that lift can end the proposal before the user decides.
5. `docs/DECISIONS.md`, "Every tool takes the account's lock": a lock on the session's row alone deadlocks with signing out everywhere (30 of 40 rounds when measured), so nobody should take the lock away from the reads for speed without removing `mark_stale` from them first.
6. The test that the cause of a refused argument stays, so that the log names fields and no values; and a fault in the token lookup is logged as one of `/mcp`, not of "an unmatched route".

**Constraints.** About 120 lines of source. Each guard deleted once with its test failing. Full `make check` before every push, never on a red gate; no force-push. Technical content only.

**Done when** `make check` passes and CI is green on the pull request.
