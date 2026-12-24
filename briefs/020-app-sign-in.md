# Task 020: signing in from the app

**Goal.** A person can sign in with Hevy from the web app and sign out again: the sign-in screen, the return page that finishes the sign-in, the session kept by the app, and a signed-in home that shows the session's state. `app/` only.

**You may change:** `app/` except `app/package.json`, its lock file and `app/src/api/schema.d.ts` (generated; `make client` must leave it unchanged). No new dependency: if one is truly needed, stop and report which and why.

**Read first:** `CLAUDE.md`, `docs/CONVENTIONS.md` (App), `docs/API.md` ("Signing in", "Leaving"), the six session operations in `server/openapi.yaml`, the existing screens and the typed client under `app/src/`, the browser tests under `app/`. Verify Expo Router and Expo SDK behaviour against current documentation (docs.expo.dev), not memory.

**Deliver.**
1. Sign-in screen: one action, "Continue with Hevy". It makes a verifier (43 or more characters from the platform's cryptographic random source) and its S256 challenge, keeps the verifier for this tab only, calls `start_sign_in` and sends the browser to the returned address.
2. Return page at `/sign-in/return`: reads `code` or `error` from the fragment, removes the fragment from the address and from history at once (before any request), calls `create_session` with the code and the verifier, discards the verifier, and goes to the signed-in home. Each `SignInError` slug and a refused code get a calm sentence and a way to start again. Opening the page with no fragment, twice, or after going back never sends a second request with a spent code.
3. The session: the token is held in one module, sent as the bearer by the typed client, never written to a URL, a log or an error report. Decide where it is stored on the web (memory plus `sessionStorage`, or `localStorage`), state the trade-off in the PR, and keep it behind one small interface so the native apps can use secure storage later. A 401 from any call ends the session in the app and returns to the sign-in screen.
4. Signed-in home: reads `read_session`; shows whether Hevy is connected or needs reconnecting (with the deletion date the contract gives); "Sign out" (`delete_session`) and "Sign out everywhere" (`delete_all_sessions`). No program features yet.
5. The app must work both as the exported build served by the API on one origin and under `npm start` against the API on port 8810; say in the PR how the second is configured.
6. Tests: logic tests for the verifier and challenge (against a known S256 vector), the fragment parsing and the session module; browser tests on the exported build against the real API in local mode with the stand-in for Hevy: approve, deny, a replayed return address, sign out, sign out everywhere, a 401 ending the session, and that no request URL, history entry or storage key other than the chosen one ever holds the code, the verifier or the token.

**Constraints.** No training logic and no Hevy token in the app. English UI strings through the existing i18n module. About 400 changed lines of source. Technical content only.

**Done when** `make check` passes and CI is green on the pull request.

## Addendum (24.12): shared files assigned to this task

The browser tests need the real API, so this task also changes, and only as far as that needs: `.github/workflows/ci.yml` (job `app`: the Postgres service and the uv step the `server` job has), `Makefile` (target `test-app`: an empty `EXPO_PUBLIC_API_URL`, its comment; `make test-app` then needs `make db` like `make test-server`), `.env.example` and `README.md` (development defaults so that `make dev` plus `npm start` can complete a sign-in through the dev-server proxy), `CLAUDE.md` (the `make test-app` row of Commands). `app/metro.config.js` is in scope. The token is kept in memory plus `sessionStorage`. The test API runs with its own database per checkout, never the development database.
