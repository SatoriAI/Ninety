# Sign in with Hevy

**Needs:** the deployment configured with the Hevy OAuth application; an account on the application's list of allowed users.

| # | Who | Step | Expected |
| --- | --- | --- | --- |
| 1 | agent | Open the app's address without a session. | The sign-in screen; no request carries a token; the response headers forbid framing and caching of API answers. |
| 2 | owner | Press "Sign in with Hevy", approve in Hevy. | Back in the app, signed in, on the home page. The address bar holds no code and no token after the return. |
| 3 | owner | Reload the tab. | Still signed in. |
| 4 | owner | Open the app in a new tab. | The sign-in screen (the session lives in the tab). |
| 5 | owner | Start signing in and decline in Hevy. | Back in the app with one calm sentence saying the sign-in did not happen; if a session existed, it still works. |
| 6 | agent | With the session token from the owner, read the session (`read_session`). | 200 with the account's program slug or `null`; `Cache-Control: no-store`. |
| 7 | owner | "Sign out". | The sign-in screen; the token no longer works (agent: 401). |
| 8 | owner | Sign in on two devices, then "Sign out everywhere" on one (two steps). | Both are signed out; the second device learns it on its next request. A double tap on the first step signs nobody out. |
| 9 | agent | Twenty-one sign-in starts within a minute from one address. | The twenty-first answers 429 with `Retry-After`. |
| 10 | agent | Search the deployment's logs for the run. | No token, no code, no `Authorization` header, no e-mail address. |

**Result:** not run yet.
