# Task 051: "Look for new workouts", and what the reviews of the app left over

**Goal.** A person whose workout Hevy never announced can have Ninety look for it. The rest are small faults the reviews found. `app/`, and in item 5 one entry in one server test.

**Read first:** `CLAUDE.md` (rules 2, 5), `docs/CONVENTIONS.md` (App), the operations `recalculate` and `dry_run` in `server/openapi.yaml` without a workout, `docs/ARCHITECTURE.md` ("Judging a workout", automatic mode), the last review comments on PR #58, #60, #61 and #62, and `app/src/features/workouts/`.

**Deliver.**
1. **"Look for new workouts"** on the workouts list. What it does, before the button and in plain words: Ninety asks Hevy for workouts it was not told of; only those since the program was created are looked at; how many at once, as the contract says. With automatic mode on, or unreadable, several changes can be written into Hevy at once without a preview: said before the button, and two steps. With it off, one step, and the settings are read again right before sending (`JudgingAction` already does all this). The answer in words: how many were found and what became of them, from the API's answer and never counted from the list before and after; nothing found is said plainly; when there can be more, say that it can be pressed again. A lost answer, a refusal, both 503 sentences and 429 as elsewhere. While Ninety is paused, what the API allows, no more.
2. **The home page:** late reads push "Sign out" to where "Sign out everywhere" was. The rule of the workouts screens holds here too: nothing that acts stands where another action will appear, and nothing read later moves one.
3. **The settings screen:** when the settings fail first and are read later, the switches come in above "Delete account" and over "Go to the home page". Same rule.
4. **A proposal that is gone** when it is accepted or rejected (404): the screen says that it no longer exists and that nothing was changed, with a link to the proposals or the home page, instead of "Not Found".
5. **An assistant's undecided request** (after PR #61 is merged): the privacy page names its 10 minutes. `assistantRequestMinutes: 10` in the retention table, and in `KEPT_BY_THE_SERVER` of `server/tests/test_privacy_page.py` its counterpart, `accounts.assistant_requests.REQUEST_LIFETIME`.
6. **The gesture tests** (after PR #61): the consent screen's and the assistants list's two-step actions join the shared lists, the one that moves the page under the hand included.
7. **An unreliable test:** `a try whose change cannot be read after it, by a browser that is offline, claims nothing` (`accepting.browser.test.ts`) fails about 1 of 24. "Read again" can vanish between the check and the tap. Fix the cause; if it is the app's (a control that vanishes under the finger), fix the app. 40 of 40 afterwards, no retry and no longer timeout.

**Tests.** Each item with one that fails without it. For item 1 against the real API in local mode with the stand-in for Hevy holding workouts Ninety was never told of: none, one, several, more than are looked at at once, one older than the program, one of another app; automatic mode on (written, applied by Ninety), off, turned on elsewhere in between; the gesture set. Items 2 and 3 with the walk of `places.browser.test.ts` extended to those screens. 390 x 844 and 1280.

**Constraints.** About 300 lines of source. English through the i18n module, short and calm, no em-dash. Full `make check` before every push, never on a red gate; no force-push. Screenshots of the list with the new action (one step, second step, an answer) and the home page. Technical content only.

**Done when** `make check` passes and CI is green on the pull request.

## Addendum, 26 December

8. **An old page and the session.** A page restored from the browser's back/forward cache keeps the session token it had in memory. After signing out and in again, an action there is answered 401, and the app then clears the newer token of the tab too: the person is signed out without having asked. Reproduce it first, with the cache switched on (PR #61 has such a test). Then: a restored page takes the tab's present token, and a 401 clears a stored token only when it is the one that was refused. A page of an account that is no longer signed in shows nothing of that account. Say what Safari on iOS would do as far as its documentation tells.
9. **CI installs the full Chromium** for the back/forward cache tests, instead of relying on the Chrome of the runner: the one line in `.github/workflows/ci.yml`, only if the time of a shard does not grow by more than half a minute; otherwise report it and leave the file alone.
