# Task 004: browser test for the app and review follow-ups

**Goal.** Put a real-browser test of the exported web build into the gate and close the review suggestions left on the app skeleton.

**You may change:** `app/`, `Makefile` (targets `test-app`, `build-web` only), `.github/workflows/ci.yml` (the `app` job only), `.github/dependabot.yml`. Nothing in `engine/`, `server/` or `docs/`.

**Deliver.**
1. One Playwright test against the exported web build (`app/dist` served statically, unknown paths answered with `index.html`), Chromium at 390x844 with touch, `/health` stubbed by route interception: the status is shown for a 200; the API's own sentence for a 409; the neutral sentence for an HTML 502; the unreachable sentence for an aborted request. Tracing off. The browser path comes from an environment variable so the dev machine uses the preinstalled Chromium (`/opt/pw-browsers/chromium`, never run `playwright install` there) and CI installs its own. `make test-app` runs it after the build. A starting patch is at the end of the description of pull request #4 (`gh api repos/SatoriAI/Ninety/pulls/4 --jq .body`); review it before using it.
2. `app/src/api/errors.ts`: an error that is neither an `ApiError` nor a network failure (for example a successful answer that is not JSON) must not be shown as "the server cannot be reached"; it gets the unexpected-error sentence. Tests in `errors.test.ts`; move the existing `errText`/`ApiError` tests there from `unwrap.test.ts`.
3. `app/src/api/queryClient.ts`: the lower bound of the refusal check is either covered by a test that fails without it or removed.
4. The production build must not serve Expo Router's `/_sitemap`, and an unknown path shows our own not-found screen with strings from `i18n/en.ts` and a link home. Verify the mechanism against docs.expo.dev.
5. `.github/dependabot.yml`: a weekly grouped npm entry for `app/`.

**Constraints.** About 400 changed lines excluding lock files. Technical content only: the repository is public.

**Done when** `make check` passes locally including the browser test, CI is green on the pull request, and each new guard was deleted once to watch its test fail.
