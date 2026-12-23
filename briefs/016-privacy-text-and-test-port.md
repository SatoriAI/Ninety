# Task 016: bring the privacy page in line with the contract, and isolate the browser tests

**Goal.** Two small things in `app/`: the privacy text must say what the frozen contract makes true, and two checkouts must be able to run the browser tests at the same time.

**You may change:** `app/` only (`src/i18n/en.ts`, `src/features/privacy/`, `playwright.config.ts`, browser test setup, `package.json` scripts if needed), plus `README.md` and the Commands section of `CLAUDE.md` if a command changes. No dependency changes unless unavoidable (say why).

**Read first:** `docs/DECISIONS.md` (the newest entries: the contract freeze, recordings, disconnect), `docs/API.md`, `docs/ARCHITECTURE.md` (Privacy, Backend), `CLAUDE.md` rules 6-8, and review comment https://github.com/SatoriAI/Ninety/pull/15#issuecomment-8012197344 (`gh api repos/SatoriAI/Ninety/issues/comments/8012197344 --jq .body`), whose table "Privacy page sentences that must change" is the list for part 1.

**Deliver.**
1. Privacy text, each change traceable to a document above:
   - stored identifiers: also when each workout started and what Ninety decided about it, including workouts not started from a Ninety routine;
   - stored program: also the results of the weeks done, which quote the weight and reps of the last (AMRAP) set and of a missed set, and prepared proposals;
   - retention: sessions last 30 days; data is kept while Hevy is connected, and if Ninety loses access to Hevy everything is kept for 30 more days and then deleted unless you sign in again;
   - deletion: one action, "Delete account", disconnects Hevy and deletes everything; remove wording that treats disconnecting as a separate action, including in the recorded-notification item;
   - assistants: an assistant can read your program, workout records, calculations, proposals and the change log, prepare proposals and reject its own; it can apply a proposal or undo the last change only if you switch writes on, which is off unless you turn it on;
   - add: Hevy's sign-in also sends a username and a profile picture, which Ninety does not keep.
   Keep the three owner placeholders and the draft marker. Plain sentences, every string a key in `en.ts`. List in the PR each changed sentence with the document that supports it, and anything in the page you could not support.
2. Browser tests: `npm run test:browser` and `make test-app` use a port that is unique to the checkout (derive it from the checkout path, in a documented range) or an explicitly given one, and fail with a clear message instead of testing another checkout's build when the port is taken. Demonstrate with two git worktrees running `make test-app` at the same time: both pass, each against its own build (prove it, for example by changing a string in one).

**Constraints.** About 250 changed lines. Technical content only in commits and PR text: the repository is public.

**Done when** `make check` passes (`PLAYWRIGHT_CHROMIUM_PATH=/opt/pw-browsers/chromium` on the dev machine) and CI is green on the pull request.
