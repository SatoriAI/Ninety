# Task 041: response headers for the pages and the API

**Goal.** The web app is served by the API from its own origin and holds a session token in the tab. Its pages and the API's answers get the headers that limit what a mistake or an injected script can do. `server/` and `docs/` only (and a browser test in `app/` if that is where the exported build is tested against the real server; say what you touched).

**Read first:** `CLAUDE.md` (rules 6, 9), `docs/CONVENTIONS.md`, `docs/ARCHITECTURE.md`, `server/api/web_app.py`, `server/api/app.py`, how the exported web app loads its scripts, styles and fonts (`app/dist` after `make build-web`: inline scripts? hashed bundles? fonts from where?), the sign-in return page and its fragment handling, the settings for `PUBLIC_URL` and `BEHIND_PROXY`. Verify header semantics against current documentation (MDN is not reachable from here; use what the standards texts on github.com give, and say what you could not verify).

**Deliver.**
1. On every HTML page and asset the API serves: a `Content-Security-Policy` that allows exactly what the exported build needs and nothing else - `default-src 'none'`; scripts and styles from the app's own origin only (hashes or nonces where the build has inline ones; no `unsafe-inline` for scripts, no `unsafe-eval` unless the build cannot run without it, and then say so with the evidence); `connect-src` the app's own origin; `img-src`, `font-src` as the build needs; `frame-ancestors 'none'`; `base-uri 'none'`; `form-action 'self'` or `'none'`. `X-Content-Type-Options: nosniff`; `Referrer-Policy: no-referrer` (already there); `Cross-Origin-Opener-Policy: same-origin`; `Permissions-Policy` denying what the app does not use; `X-Frame-Options: DENY` for older browsers.
2. On every API answer (JSON): `X-Content-Type-Options: nosniff`, `Cache-Control: no-store` where the contract says so and nowhere removed, a CSP of `default-src 'none'; frame-ancestors 'none'`, `Cross-Origin-Resource-Policy: same-origin`.
3. `Strict-Transport-Security` only outside local mode and only when the deployment is served over HTTPS (`PUBLIC_URL` is https); one year, no `preload`, no `includeSubDomains` (the host's domain is shared).
4. No CORS: the API answers no cross-origin preflight with permission. A test holds that.
5. The webhook and the sign-in callback keep working (they are called by Hevy and by a browser redirect); the health check too.
6. `docs/ARCHITECTURE.md`: the headers and why each is there, in a short table.

**Tests.** Server tests for each header on each kind of answer (page, asset, JSON, error, 404, the webhook, the callback, health) in local mode and with a production-like configuration. A browser test on the exported build served by the real API: every screen that exists loads and works with the policy and the browser reports no CSP violation (collect `securitypolicyviolation` events and console errors across the existing browser suite if that can be done in one place; otherwise on the main paths: preview, sign-in and return, home, set-up, proposal, accept, change). A test that an inline script injected into a page does not run. Delete each guard once and see a named test fail.

**Constraints.** No new dependency. About 250 lines of source. Full `make check` including `make secrets` before every push, never on a red gate; no force-push. One server pull request is open (`delete_account`) and one app pull request is being written (undo): stay out of their files, merge `origin/main` when they land. Technical content only.

**Done when** `make check` passes and CI is green on the pull request.
