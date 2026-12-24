# Task 020, fixes after review round 1 (PR #23)

The author's session cannot be resumed (its worktree was replaced), so a new executor makes the fixes on the same branch, `task/020-app-sign-in`. The original brief is `briefs/020-app-sign-in.md`; the review comment is the last comment starting `Review 1/3` on PR #23.

1. **(blocking) The dev proxy** (`app/metro.config.js`) answers on every network interface while the API behind it listens on loopback only, and that API serves the stand-in for Hevy. The proxy forwards a request only when the peer address is loopback and the `Host` header names a loopback host; anything else gets a 403 and is not forwarded. Fix the crash path the reviewer read (`writeHead` after headers are sent). Tests for the proxy: the three paths forwarded, any other path not, a non-loopback peer and a foreign `Host` refused.
2. **(blocking) Signing out.** Decided: "Sign out" always ends the session in the app - the token leaves memory and storage and the person lands on the sign-in screen - whatever the request answers (network down, 500, 401). "Sign out everywhere" exists to end sessions at the server, so when its request fails the person stays signed in, is told plainly that it did not work and can try again; a 401 there ends the session in the app as everywhere. Tests for both, each with an aborted request and a 500.
3. **(blocking) Four behaviours no test holds:** the verifier kept only after `start_sign_in` answered; the double-submission guard on "Continue with Hevy"; the same guard on the sign-out buttons; a signed-in person opening `/sign-in` being sent home.

Suggestions to take: a signed-in person who reopens a return address is sent home and not told they are not signed in; signing in again while signed in ends the old session at the server first (best effort), so that no token is left held by nobody; the polyfill also covers `/sign-in/return/` with a trailing slash; `serveApp.test.ts` gets a timeout that fits its 2.5 seconds; tests for the remaining unheld guards (`token === null` in `finishSignIn`, the per-test `X-Real-IP` and `BEHIND_PROXY` in the harness), or remove what the suite does not need and say so.

Leave for a server task and list in the PR as known: the content security policy and other response headers for the app's pages (the reviewer's working policy is in the comment), and a length bound on `code`.

Scope as in the original brief and its addendum: `app/` and the shared files assigned there; nothing under `server/` or `engine/`.
