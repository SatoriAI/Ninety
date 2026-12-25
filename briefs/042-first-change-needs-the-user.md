# Task 042: the first change of an account is always the user's own

**Goal.** The first change of an account takes the copy of what the user had in Hevy, creates the folder and the routines, and cannot be undone. It is accepted by the user in the app and by nobody else. Automatic mode already refuses it (`ninety_may_accept` requires the copy). An assistant does not: `look_up` in `server/domain/changes/accepting.py` checks only `mcp_writes`, and the contract says an assistant "may accept any proposal that exists" when the switch is on. No assistant session can be created yet, so nothing is exploitable today; this closes it before the MCP server exists. Contract text, the guard, tests, docs. `server/openapi.yaml`, `server/`, `docs/`, and the generated client through `make client`.

**Read first:** `CLAUDE.md` (rule 2), `docs/API.md`, `accept_proposal`, `Proposal.first_change`, the `mcp_writes` setting and `ErrorCode` in `server/openapi.yaml`, `server/domain/changes/accepting.py`, `allowing.py`, `server/domain/hevy_routines/copying.py` (`has_copy`), how `first_change` is derived for the contract.

**Deliver.**
1. **The guard, in the domain**, in the same place and under the same lock as the `mcp_writes` check, at the start of the request and again when the program moves: an assistant's request to accept a proposal that would be the first change of the account is refused. Use one definition of "first change" for the guard, for `Proposal.first_change` and for automatic mode, or show that the two existing ones (no program before; the copy not taken) cannot disagree and say which the guard uses and why. Sending an accept again to finish a first change that the user accepted stays possible for the user only.
2. **The code it answers.** Use an existing error code if one says it truthfully (`assistant_not_allowed` if the contract has it and its text fits); otherwise add one. 403.
3. **The contract**, every place that says an assistant may accept any proposal that exists (`accept_proposal`, the `mcp_writes` setting's text, the settings schema, `docs/API.md`): any proposal except the one that would be the first change of the account, which only the user accepts in the app. Additions and rewording only; nothing removed or renamed. `make client`; the app is not touched and must still compile.
4. **Undo** needs no change (the first change can never be undone), but add the test that an assistant cannot undo it either, if none holds that.
5. `docs/DECISIONS.md`: the decision, in two sentences. `docs/ARCHITECTURE.md` where it describes what an assistant may do.

**Tests.** With `mcp_writes` on: an assistant accepts a later proposal (allowed, as today) and is refused the first one, with nothing written to Hevy, no copy taken and no row changed; the user then accepts it; the same when the first change's routines all failed and it is sent again by an assistant; the switch flipped between the two looks. Delete the guard once with `python -B` and see a named test fail.

**Constraints.** Never call the real Hevy API. About 100 lines of source. Full `make check` including `make secrets` before every push, never on a red gate; no force-push. Two other pull requests are being written (response headers in `server/api/`; undo in the app): stay out of their files and merge `origin/main` when they land. Technical content only.

**Done when** `make check` passes and CI is green on the pull request.
