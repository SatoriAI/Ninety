# Task 024: follow-up to the Hevy read client (from the review of PR #26)

**Goal.** Close what the review of the read client left as suggestions, before anything reads a real account. Small, in `server/hevy/`, `server/domain/accounts/` and their tests.

**You may change:** `server/hevy/`, `server/domain/accounts/hevy_access.py` and `asking_hevy.py`, `server/tests/`, `docs/HEVY-API-NOTES.md`. No route, no migration, no dependency change.

**Read first:** the two review comments on PR #26 (`gh api "repos/SatoriAI/Ninety/issues/26/comments?per_page=100"`), `docs/HEVY-API-NOTES.md`, `docs/CONVENTIONS.md` (the Hevy boundary), `CLAUDE.md` rules 3, 4, 7 and 9.

**Deliver.**
1. **Real data must not be refused for a value Ninety does not need.** Hevy documents no minimum or maximum for any number. Today one value outside Ninety's own bounds (a negative weight on an assisted exercise, fractional reps, a large custom metric) refuses a whole workout or the user's whole list of routines, which would block the one-time copy and every later read. Decide and implement: a routine is kept for the copy as Hevy sent it, with numbers checked only for being finite decimals of a sane length, never for range; in a workout, a set whose weight or reps are outside what judging can use is kept with that field as "not usable" (so the engine holds the exercise) and never fails the read. Bounds that protect memory and time stay. Tests with such values in tracked and untracked exercises.
2. **The stored expiry of an access token is never later than the documented hour from now**, for `exchange` and `refresh` alike, so that the rule "do not spend a refresh token on an access token issued moments ago" cannot strand a connection when Hevy states a longer lifetime. Test with two hours and with a year.
3. **The token request in `oauth.py` can go only to its host and path:** the source test fails for any other `send("POST", ...)` there. The test's failure message names the `VERBS` table and says that widening it is the review point for rules 3 and 4.
4. **Network libraries the source test does not list** and that are installed (`httpcore`/`httpcore2`, `asyncio.open_connection`, `xmlrpc.client`, `websockets`, the MCP SDK's HTTP client, `starlette.testclient`) are refused in product code under `server/`, with the places that legitimately use one named in the test; product code importing from `server/tests/` is refused.
5. **The two unheld guards:** a workout's `start_time` without a zone; the condition that the refused token is still the stored one (a sign-in that replaced a refused token with a just-issued one gets the new token).
6. `docs/HEVY-API-NOTES.md`: the first-real-read list from the round-2 review.

Each guard deleted once with `python -B` to watch a named test fail. Never call the real Hevy API. Never push when a gate step failed locally. About 300 changed lines of source. Technical content only.

**Done when** `make check` passes and CI is green on the pull request.
