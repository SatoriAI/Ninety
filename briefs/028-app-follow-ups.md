# Task 028: follow-ups in the app (from the reviews of PR #23 and PR #29)

**Goal.** Small things the reviews of signing in and of the preview left open. `app/` only; no new dependency; nothing computed in the app.

**Deliver.**
1. **Preview, phone:** after "Use sample numbers" the plan is in view - the page scrolls so that the status line above the plan is at the top of the screen, not at its bottom edge; the test asserts the first card is visible within the viewport at 390 x 844, not only that the line is on screen. The same after "Preview the week".
2. **Preview, order on a phone:** "Use sample numbers" is reachable on the first screen at 390 x 844 (put the samples before the unit and week choices, or make those choices compact; choose the simpler).
3. **Preview, weeks:** once a plan is shown, choosing another week or unit asks for the plan again at once with the same numbers, instead of only removing the old one; a failure leaves no stale plan. The rule from before stays: a plan never stands under choices it was not made for.
4. **Preview:** the guard the review found unheld (`setAskedForSamples(false)` in `submit`) gets its test; focus after "Preview the week" lands on the status line like after the samples; the status line is not announced twice by a screen reader (it is focused or live, not both at once).
5. **Signing out everywhere:** after a failed "Sign out everywhere" the app reads the session again, so that it never says "you are still signed in" when the server did end every session (a slow answer); test with an answer that arrives after the time limit.
6. **Returning from Hevy while signed in:** a signed-in person who reconnects and declines, or whose sign-in fails, lands on the home page with one sentence saying nothing changed and why (the `SignInError` sentence), not silently.
7. **Dev proxy:** tests for the two unheld guards (the `^` anchor of the loopback host pattern, the `headersSent` branch).

Each guard deleted once to watch a named test fail. Never push when a gate step failed locally. No force-push. About 300 changed lines of source. New screenshots at 390 x 844 and 1280 wide (deviceScaleFactor 2) into the scratch directory. Technical content only.

**Done when** `make check` passes and CI is green on the pull request.
