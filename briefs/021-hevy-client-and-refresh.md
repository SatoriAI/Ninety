# Task 021: the authenticated Hevy client and token refresh

**Goal.** One place through which the server reads from Hevy on behalf of an account: it opens the account's sealed tokens, refreshes them when needed without two workers ever spending one refresh token, and offers the read calls the next tasks need. No write to Hevy in this task.

**You may change:** `server/hevy/` (the client, its stub), `server/domain/accounts/` (connections: reading, refreshing and marking a connection lost), `server/tests/`, `docs/HEVY-API-NOTES.md` (what you verify in the documentation). No route, no migration (if a column is missing, stop and report it), no dependency change, no `engine/`.

**Read first:** `CLAUDE.md` (rules 2, 3, 4, 6, 9), `docs/CONVENTIONS.md` (the Hevy boundary; a function that calls Hevy opens its own short transactions), `docs/HEVY-API-NOTES.md`, `docs/API.md`, `server/hevy/oauth.py` and `oauth_stub.py`, `server/domain/accounts/` in full. Verify every Hevy fact against the current documentation at `developers.hevy.com` (reachable from this machine) and record it in the notes with the date; never call the real API and never obtain a token.

**Deliver.**
1. Refresh: `HevyOAuth.refresh(...)` in the real client and the stub, by the documented grant, under the same deadline and the same no-quoting rules as `exchange`.
2. A function that gives a usable access token for an account: opens the sealed tokens; when the access token is still valid, returns it; otherwise refreshes. Concurrency is the point: the connection row is locked for the decision, the lock is not held while Hevy answers unless you can show that is the only correct way, and what was read is checked again before the new tokens are stored, because a sign-in can replace the tokens meanwhile. Two workers must never send the same refresh token twice, and a refresh that fails must not destroy tokens that a concurrent sign-in just stored. State the design and its proof by test in the PR.
3. Failure rules: Hevy unavailable leaves the connection as it is; Hevy refusing the refresh token marks the connection lost (`lost_at`) and never deletes anything; `SealedWithAnotherKey` and `DamagedTokens` are reported to the caller and never trigger a deletion or a mark by themselves. No token, sealed or plain, in any log or exception.
4. The client for reads, typed, vendor shapes stopping at `server/hevy/`: exercise templates (paged), routine folders and routines (paged, as the one-time copy before the first write will need them), one workout by ID, and the user's identity if the documentation has it. `HevyError` / `HevyUnavailable` only; a 401 from Hevy on a fresh token is treated as the refusal above; rate-limit answers honoured as documented. No method that creates, changes or deletes anything exists in this client yet, and a test asserts that the client sends only GET (and the token POST).
5. Tests against the stub and a local fake HTTP server: every failure rule; the concurrency cases with real threads and real Postgres (two refreshes at once; refresh racing a sign-in that replaces the tokens; refresh racing `remove_account`); expiry margins; paging; each guard deleted once with `python -B` to watch a named test fail.

**Constraints.** About 500 changed lines of source; split reads (4) into a second pull request if it grows past that, refresh first. Technical content only.

**Done when** `make check` passes and CI is green on the pull request.
