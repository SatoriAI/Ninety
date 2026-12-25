# Task 037: `delete_account`, and the leftovers of undo

**Goal.** The last operation of the contract: a person deletes their account and everything Ninety holds about them. Plus four small leftovers from the review of undo. `server/` and `docs/` only; the contract is served as it stands.

**Read first:** `CLAUDE.md` (rules 3, 4, 6, 7, 9), `docs/CONVENTIONS.md`, `docs/ARCHITECTURE.md` (tables and what is kept), `docs/API.md`, `delete_account` in `server/openapi.yaml`, `remove_account` in `server/domain/accounts/`, the account lock and `AccountGone`, the workers (`server/worker/`), the review comment on PR #43.

**Deliver.**
1. **`delete_account`** exactly as the contract says (who may call it - a user's session, never an assistant's unless the contract says so; the confirmation it asks for; codes; the answer). It deletes every row of the account in every table: tokens, sessions, settings, the program, proposals, workouts and their recordings, changes and their routine records, the ownership records and the copy of the routines, push tokens, anything else - by one path (`remove_account` if it already does this; extend it, do not write a second). A test walks the whole schema and fails when a table that has an account column, or references one that has, keeps a row; a new table added later must fail that test until it is handled.
2. **What happens in Hevy.** Ninety deletes nothing in Hevy (it has no delete, and the routines are the user's to keep): the routines and the folder stay as they are, and the answer or the docs say so in the contract's words. If the contract promises to revoke or forget Hevy's tokens, do what it says; never call anything of Hevy that is not documented.
3. **While things are running.** A request in flight, an accept or an undo writing, the two workers, the clean-up and the sign-in callback each either finish before the deletion or find the account gone and do nothing: no row is created for a deleted account afterwards, no write reaches Hevy after the deletion committed (the hold and the lock decide; say how), and a delivery that Hevy announces later for that user is dropped without a record that names them. Signing in with Hevy again afterwards makes a new, empty account.
4. Logs: the account ID and the outcome, nothing else. `docs/ARCHITECTURE.md`; remove the operation from `server/not_implemented_yet.txt` (the file then lists nothing).
5. **Leftovers of undo:**
   - `dry_run` judges an undone workout as `recalculate` would (the 8.7 exception), so that "what it would do" is what it does.
   - Tests for the three unheld guards: the `counted` filter when a workout becomes `undone` (`undoing.py`), and the two in `judging.py` (the account in the query, excluding the undos themselves) - or show that no test can observe them and say so beside the guard.
   - Row (a) of what an undo writes compares two plans as JSON (`finishing.py`): make the comparison independent of how a plan is serialised or of engine output that changes between releases (compare what was recorded as written against what Hevy was last known to hold, by content), or state the limit beside the code and in `docs/ARCHITECTURE.md` if it cannot be done in a few lines.
   - `docs/ARCHITECTURE.md` lists the limits of undo truthfully: an edit the user made on top of a change Hevy never confirmed is not restored (it stays in the undone change's record); after undoing a count by hand the workout cannot be counted by hand again; a downgrade of migration 0010 drops what undos wrote.

**Tests.** As above, plus: another account is untouched by a deletion; the deletion is all or nothing; two deletions at once; deletion against each running thing in item 3; the contract over HTTP. Delete each guard once with `python -B` and see a named test fail.

**Constraints.** Never call the real Hevy API. About 400 lines of source. Full `make check` including `make secrets` before every push, never on a red gate; no force-push. Another pull request is open on automatic mode (`server/domain/changes/automatic.py`, `allowing.py`, one check in `accepting.py`): merge `origin/main` when it lands. Technical content only.

**Done when** `make check` passes and CI is green on the pull request.
