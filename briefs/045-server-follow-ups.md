# Task 045: three small server follow-ups

**Goal.** Three items left by reviews, each small. `server/openapi.yaml`, `server/`, `docs/`, the generated client through `make client`; no app code (the app must still compile and pass its tests untouched).

**Read first:** `CLAUDE.md`, `docs/CONVENTIONS.md` (contract), `server/openapi.yaml` (`accept_proposal`, `undo_last_change`, `start_sign_in`, `create_session`, `RoutineChange`, `Verdict`, the error texts), `server/api/errors.py`, `server/api/schemas/`.

**Deliver.**
1. **The 503 sentence.** `accept_proposal` and `undo_last_change` answer 503 `hevy_unavailable` with a sentence that says nothing was changed. That is true of the program and of Hevy, but workouts that waited can have been judged first. Make the sentence the server sends, and the contract's text for it, say what is true: the program and the routines were not changed; try later. Where the same code is answered by operations that judge nothing, keep one sentence that is true for all, or give the two operations their own; say which.
2. **A body limit on the two sign-in operations.** `start_sign_in` and `create_session` take a body and have no limit. Give them the same limit as the other operations (413 `content_too_large`), listed in the contract; the test that walks operations with a body holds them.
3. **`RoutineChange.replaces` and `Verdict.name` become required** in the contract. The server always sends them and the app's fixtures now carry them (PR #48). Confirm the app compiles and its tests pass with the regenerated client before you push; if a fixture lacks one, stop and report it instead of touching app code.

**Tests.** One per item, failing without the change. `make contract-check`; the regenerated client committed.

**Constraints.** Additions, rewording and the one tightening in item 3; nothing removed or renamed. About 100 lines of source. Full `make check` including `make secrets` before every push, never on a red gate; no force-push. Another pull request is open in the contract (`assistant-requests`, `assistants`): merge `origin/main` when it lands and keep out of its texts. Technical content only.

**Done when** `make check` passes and CI is green on the pull request.
