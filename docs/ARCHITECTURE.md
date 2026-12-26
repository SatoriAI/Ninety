# Architecture

Status: starting defaults, December 2026. Technology and version choices below hold until a decision in `docs/DECISIONS.md` replaces them. Code conventions come from `docs/CONVENTIONS.md`.

## Overview

One small Python service with a single engine and a single API. The Expo app and the MCP server are thin layers over that API. Hevy stays the only place where the user trains.

```
Hevy app ──workout.created──▶ webhook ──▶ queue + worker ──▶ engine
   ▲                                                           │
   └──── Hevy API (PUT routines) ◀── Hevy adapter ◀────────────┘
                                          │
                    Postgres: program state, tokens, change log
                                          ▲
              REST API ◀── Expo app (web, iOS, Android)
              /mcp     ◀── the user's AI assistant
```

## Engine (`engine/`)

A pure library: no network, no database, no clock. It takes a program definition, the program state and a workout result, and returns the new state, the routine plans and the explanations.

```python
def plan(program: ProgramDefinition, state: ProgramState, prefs: UserPrefs) -> list[RoutinePlan]: ...
def advance(program: ProgramDefinition, state: ProgramState, prefs: UserPrefs, result: WorkoutResult) -> Advance: ...
# Advance = the new state, the routine plans, a verdict with its explanation for each lift the workout touched, and whether anything advanced
```

- Programs are declarative definitions (data), interpreted by one core. Adding a program must not require changes to the core.
- Weights are computed without floating point (`Decimal` or integer grams) and rounded to the plates the user has, in kg and lb.
- Every number in a plan carries an explanation generated together with it, for example `TM 100 kg x 85% = 85 kg`.
- The exact program rules live in `docs/RULES-531.md` and `docs/RULES-GZCLP.md`. The engine implements those documents and nothing else.
- Tests: unit tests on cases taken from the original spreadsheets, plus property-based tests (Hypothesis). Example invariants: every weight minus the bar is a whole multiple of twice the smallest plate; a higher training max never gives a lower weight; processing the same workout twice gives the same state; a partial workout returns `advanced = False`.

## Backend (`server/`)

- **FastAPI and Postgres.**
- **Contract:** `server/openapi.yaml` is the source of truth. CI checks that the FastAPI app matches it and generates the TypeScript client.
- **Hevy adapter (`server/hevy/`):** OAuth, token refresh serialized per user (the refresh token is single-use, so two parallel refreshes invalidate the session), retry on 429, mapping lifts to `exercise_template_id`, routine writes with `PUT`.
- **Webhook:** verify the signature on the raw body, answer 200 in under 5 seconds, enqueue. Idempotent on the workout ID because Hevy retries delivery. Raw requests are recorded for replay and removed after 14 days.
- **Queue and worker:** the workouts that wait to be judged are the queue, in Postgres. See [Judging a workout](#judging-a-workout).
- **Change log and undo:** every write to Hevy has a record with the routine and program state before and after. Undo restores both from the record.
- **Ownership:** IDs of the folder and routines created by Ninety are stored; every write checks them first. See [Writing to Hevy](#writing-to-hevy).
- **Program state and proposals:** see [Tables of a program](#tables-of-a-program).
- **Dry-run mode:** recalculate from a past workout or a recorded webhook request and return the proposal without writing to Hevy. Used for testing and for "recalculate now" previews.
- **Demo mode:** a user with no history gets sample training maxes and can walk the whole path.
- **Preview without login:** program, training max and a generated week with the calculation, with no Hevy account involved.
- **Disconnect and account deletion** are one operation. It removes everything stored about the user: tokens, program state, the change log, prepared proposals, the Hevy user ID and workout IDs, recorded webhook requests, sessions and push tokens. Routines already written stay in the user's Hevy account; the API has no delete.

### Requests at once

A request that uses the database holds its connection until the commit, and in between it needs a worker thread twice or more. If more of them start than there are connections, those that wait for a connection take every thread, and those that have one find no thread to finish in. So `server/api/admission.py` holds one rule: **a request gets a place before it takes a thread that can wait for a connection, there are as many places as connections, and more threads than places.** Whoever is inside uses at most one thread and one pooled connection at a time, so it always finds both. Whoever waits holds neither.

| Places | For | One account at most |
| --- | --- | --- |
| 15 | routes with `SessionDep` | 5 |
| 10 | routes with `SessionFactoryDep`, which keep a thread while Hevy answers | 5 |
| 5 | `/webhooks/`, which so never waits behind people | |

- That is 30 connections for one process, opened when they are needed, and 30 of its 40 worker threads. The other 10 are for what uses no database, `/health` among it. Refreshing a Hevy token takes one connection more, outside the pool, and so does each request that changes something in Hevy, for the lock that is held while Hevy answers. A route does one of the two at a time: 40 at the very most. Measured with every lane full: 10 requests at Hevy at once, 35 connections at most, 24 of the pool's 30. Postgres allows 100 by default, for every process together.
- **Waiting** for a place is in order of arrival and ends after 4 seconds with 429 `rate_limited` and `Retry-After`. It ends at once when the client hangs up, and the request is then never carried out. A request that is inside is finished.
- **An account counts as one** whatever number of sessions it uses. The server learns whose token it is from the first request that shows it, and forgets it when a request with it is refused. A token it does not know, whether new, made up or ended, counts by the address it comes from, so a flood of them is one client. Requests that already wait move to the right line when that changes. All requests without a token count as one client.
- **An account's assistants together hold two of its five places at most** (`MOST_OF_ASSISTANTS`). They wait for one of the two first and hold nothing meanwhile, so the app keeps three when an assistant repeats itself, and all five when none is busy.
- A request that waits for its account's lock keeps its place, and that has no time limit. The bound per account is what leaves the other places free.
- All of this is per process. A second one doubles the places, the connections and what one account can hold.

### Response headers

`server/api/response_headers.py` sets them, around the whole application, so that the answer to an error of ours has them too. A page is what `web_app.py` serves: the exported page and its files. An answer is everything else.

| Header | On | Why |
| --- | --- | --- |
| `Content-Security-Policy` | pages | `default-src 'none'`, and then only what the build needs. `script-src 'self'`: its bundles, no inline script and no `eval`. `style-src` with two hashes: the style element of the exported page, and the empty one that React Native Web adds and fills through its sheet. `connect-src 'self'`: no request goes to another origin. A script that did run could still open another address with the token in it, and no directive stops that; what protects the token is that such a script does not run. `base-uri`, `form-action` and `frame-ancestors` are `'none'`; none of the three falls back to `default-src`. |
| `Content-Security-Policy` | answers | `default-src 'none'; frame-ancestors 'none'`: JSON that somebody opens as a page loads nothing. |
| `X-Content-Type-Options: nosniff` | all | Nothing is taken for a script or a style that was not sent as one. |
| `Cross-Origin-Resource-Policy: same-origin` | answers | No other origin can load an answer, not even without reading it. |
| `Cross-Origin-Opener-Policy` | not sent | Signing in leaves the tab for Hevy and comes back, and its verifier waits in the storage of the tab. With this header a browser changes the group of the tab on the way, and one that empties the storage then would break signing in. It would protect little: the app opens no window and reads no `window.opener`. It can be added once signing in with it was verified in Firefox and Safari on a deployment. |
| `Permissions-Policy` | pages | Denies the camera, the location and the other features the app does not use. |
| `Referrer-Policy: no-referrer` | pages, the sign-in callback | Addresses of the app, and the code in one of them, are told to nobody. |
| `X-Frame-Options: DENY` | pages | `frame-ancestors` for a browser that does not know it. |
| `Strict-Transport-Security: max-age=31536000` | all | Only in a deployment whose `PUBLIC_URL` is https. Without `includeSubDomains` and `preload`, because the domain is the host's. |

- **The hash of the page's style is calculated from the export when the server starts,** so it follows the build. An inline script is not given a hash: the build has none, and one that appears must be noticed. The browser tests fail when a browser reports a violation, in any of them.
- **When the app needs something new,** an image or a font say, a browser test reports it and the policy gets that one source.
- **A write to `insertRule` is what fills the second style element.** Chromium allows it under this policy. The text of the CSP standard would let a policy without `'unsafe-eval'` stop it, which is an open question there.
- **No CORS for the app and the REST API.** They have one origin, so no answer has an `Access-Control-` header and a preflight gets a refusal. The one exception is two OAuth endpoints, the authorization server metadata and the token endpoint: see [Authorizing an assistant](#authorizing-an-assistant).
- **`/docs` and `/redoc`** have no policy, because they load the scripts of others. They exist in a local run only.

### Authorizing an assistant

Ninety is the OAuth 2.1 authorization server of its own MCP endpoint. Three addresses in `server/api/routes/oauth.py` are the whole of it; none is in the REST contract, and each answers in the shape of its RFC through its route class, also when a limit shared with the REST API refuses (the rate limit of the sign-in operations per address, the wait for a place, the 8 KiB bound of a body). `docs/API.md` says what a client sends and gets ("Connecting an assistant").

| Address | What it does |
| --- | --- |
| `GET /.well-known/oauth-authorization-server` | The metadata (RFC 8414). `issuer` is `PUBLIC_URL`, read from `Settings.issuer`, which is also the `iss` of every authorization answer and what the MCP endpoint will name as its authorization server. |
| `GET /oauth/authorize` | Checks the request, stores it for 10 minutes and sends the browser to the app's `/connect` with the handle in the fragment. It knows no user. |
| `POST /oauth/token` | Exchanges the code of an approval for a token bound to `PUBLIC_URL/mcp`. |

- **A client is a document on a listed host.** `client_id` is an `https` address that the gate's parser (`assistant_addresses.py`) accepts, on a host named in `MCP_CLIENT_HOSTS`, without a port and with a path that is not `/` and has no dot segment: a listed host means that host on its default port, and the path is one every reader takes for the same. Nothing looks at what a listed host resolves to; the list is the defence. With the setting empty every request is refused and nothing is fetched. No client is stored.
- **The document is fetched by `server/api/client_documents.py`:** over `https` to the listed host only, one request that follows no redirect, 3 seconds for all of it, a body of at most 16 KiB, and only a 200 counts. It is a JSON object whose `client_id` equals the address character for character, with a `client_name` and `redirect_uris`. Nothing it names is fetched. A usable document is kept in memory for five minutes per `client_id`, the newest hundred; a refusal is not kept. The fetch runs on the event loop, in a dependency that comes before the one that gives the request a place, so whoever waits for a host holds no thread, no place and no database connection.
- **The redirect address must be one the document publishes,** compared as strings with neither side made uniform. For a loopback address the port is not compared, because a program on the user's device gets its port when it starts; what is stored, shown and answered at is the address the request named, port included.
- **Until client and redirect address are both known a refusal is a 400 page in plain text,** and the browser is sent nowhere. After that a refusal goes to the redirect address with `error`, `state` and `iss`. A `state` the gate would refuse is refused first and is in no answer. The gate (`store_request`) is what refuses a challenge, scopes or a resource that cannot be stored, and the endpoint maps the field it names to OAuth's error.
- **A refusal at the token endpoint commits.** The code is deleted by the statement that finds it, and the refusal is an answer of the route, so that transaction is committed before the answer is sent: one attempt, right or wrong. The route class turns what it catches into an answer before the transaction ends, so nothing in these routes refuses after it has written.
- **CORS, here only:** the metadata and the token endpoint answer with `Access-Control-Allow-Origin: *`, which OAuth 2.1 requires of an authorization server that supports clients running in a browser. Neither reads a cookie or a session, so the header gives an origin nothing of a user's. No preflight is answered: a form post and a plain GET need none. The authorization endpoint has no such header, as OAuth 2.1 requires: a browser is sent there, no script reads it.
- **A slash more is no such path.** `/oauth/authorize/`, `/oauth/token/` and the metadata path with a slash answer the JSON 404 of a machine root. The framework would otherwise redirect them to the same path on whatever `Host` was sent, query included, before any check.
- **Logged:** the client's host and the outcome. Never the address of the request or its query, `state`, the challenge, the verifier, the code, the handle or the token.

### Deleting an account

`remove_account` in `server/domain/accounts/removing.py` is the one way, for `delete_account` and for the daily clean-up, which deletes the accounts whose Hevy access was lost 30 days ago. It is one transaction, so all or nothing. Nothing is deleted in Hevy: it has no operation for it, and the routines and the folder are the user's to keep. Hevy's tokens are deleted here and not revoked there, because Hevy documents no way to.

1. **Wait for the write that is on its way to Hevy,** and let no other begin: an advisory lock, `hevy writes <account>`. `WriteGate` holds it, shared, around each single request and the check before it; the removal takes it alone. A request to Hevy ends after 20 seconds, so that is the longest wait, and a writer whose process dies lets go at once. Only one whose machine is gone without closing its connection keeps the lock longer: until the database ends the idle connection, 2 minutes after its last query (`ABANDONED_AFTER`). The deletion and its request wait that long then. A write that comes now is not sent. The holds of routines (`writing_since`) are not asked: one can be left by a dead process for 15 minutes.
2. **Delete the user's unfinished sign-ins.** They are found by the Hevy user ID. One that is being finished at this moment is waited for, and its session goes with the account.
3. **Lock the account,** by its ID. When it is gone, somebody else deleted it, and the user may already have a new one, which is left alone.
4. **Delete the recorded deliveries,** by the Hevy user ID, and then the account. Every other table references it with `ON DELETE CASCADE`.

What else is going on either ends before step 3 or finds nothing:

| What runs | What becomes of it |
| --- | --- |
| an accept, by a person or in automatic mode, an undo, or the worker that finishes changes | its next step locks the account and ends with `AccountGone`: 401 for a request, nothing for the worker |
| a request to Hevy that has been sent | is waited for. One whose answer never came can still be carried out by Hevy later |
| the worker that judges workouts | makes no record, because it locks the account first; what it has read is dropped |
| a delivery that is being recorded | holds the account (`FOR KEY SHARE`), so it is recorded first and deleted then. A later one finds no account and is not recorded |
| a token refresh | stores nothing: it only writes over the tokens it has read |
| a sign-in that is finished later | makes a new, empty account, like any first one |
| the clean-up | each of its steps is a transaction of its own, or it and a removal could wait for each other |
| a second deletion | 401 |

A request with a session of the account that begins later is 401. The log has the account's ID and that it was deleted. `test_nothing_of_the_account_is_left_in_any_table_and_every_other_row_is` lists the tables from the database itself, wants a row of the account in each, and compares every row that is left. So a new table fails it until the account of the test has a row in it, and then until that row is deleted with the account.

### Tables of a program

Every table hangs off `accounts` through foreign keys that cascade, so deleting the account deletes them. Engine values are stored in the engine's own JSON form (`engine/README.md`).

| Table | One row per | Holds |
| --- | --- | --- |
| `account_settings` | account that changed a switch | `automatic`, `mcp_writes`, `paused`. No row means all off. |
| `programs` | account | The state, the preferences, whether it is a demo, and `version`, which every write of the state or the preferences raises. The program slug and the definition revision are generated from the state. |
| `program_routines` | routine of the program | The change that owes it, how its last write ended, and the plan Hevy last took. After an undo also the routine that was put back in place of the plan. Accepting a program makes a row for every routine, also for one Hevy never answered for: `read_program` expects it. |
| `proposals` | proposal | Kind, origin, status and expiry; the workout it was calculated from; what was asked; the program before; and the whole program after, with the routines to write and the verdicts. |
| `changes` | change that was made | Like a proposal: the program before, the whole program after, the routines, the verdicts. Written once and never changed. An undo is a row of its own, which names the change it undoes. |
| `change_routines` | routine of a change | What became of its write, since when it is pending, and the whole routine as Hevy held it twice: before the change first wrote to it (`held_before`), and immediately before the last write (`replaced`). |
| `proposal_tracks` | track a proposal touches | A copy of the proposal's status, which the database keeps equal. A unique index allows one pending proposal per track. |

- **A proposal is calculated from one `programs.version`** and keeps it; 0 means there was no program. Whatever writes `programs` locks the account first (`lock_account`) and writes in that same transaction: without the lock it could be overwritten by a proposal that is being accepted. Whatever writes the state or the preferences also raises the version, even when it only moves an `opened_at` or migrates a state to a new revision. Such a migration also marks pending proposals of version 0 `stale`, because they have no program to raise the version of.
- **A proposal becomes `stale`** when the version has moved, when it is 30 days old, or when it was an assistant's and a newer one took one of its tracks. `mark_stale` locks the account's row and marks those that no longer hold. Whatever reads or decides proposals calls it first, so two requests at once see what the other did. Of an account's stale proposals of assistants the 20 newest are kept (`MOST_STALE_OF_ASSISTANTS`): the transaction that stores the next one deletes the older.
- **Accepting is one transaction in three steps**: lock the account, require the proposal to be `pending` and its version to be the program's, write the program. `decide` does the first two: `mark_stale` takes the lock and retires every proposal of another version, and the status then changes in an `UPDATE ... WHERE status = 'pending'`. When it answers false, the proposal was decided, displaced or outdated in the meantime and nothing is written. The version alone is not enough: a rejected proposal can have the current one. Rejecting goes through `decide` too, so of an accept and a rejection at once one wins.
- **A pending proposal can follow the program** when a proposal for other tracks is accepted. Its own tracks have not moved, because it holds them: they are taken from its `result`, the others from the new state, and the routines are planned again. This works for a workout's proposal too, whose logged sets are not stored. `asked` holds what a person asked for, to calculate the others from the start.

### Writing to Hevy

`write_routine` in `server/domain/hevy_routines/` brings one planned routine into Hevy. Every request that changes something goes through `WriteGate` in `gate.py`, the only file that may use the write methods of the adapter. `server/tests/test_what_hevy_can_be_sent.py` holds that in the source, and the transport refuses any address that is not on its list.

| Table | One row per | Holds |
| --- | --- | --- |
| `hevy_before` | account | The IDs of the routines and folders the user had before the first write. Kept as long as the account, and read only to tell the user's from Ninety's. |
| `hevy_copies` | account | The same routines and folders in full, for the user to have back if something goes wrong. Taken once, never changed, deleted after 30 days by the daily clean-up. Nothing in the product reads it yet. |
| `hevy_folders` | account | The ID of Ninety's folder, or when creating it was attempted. |
| `hevy_routines` | session of the program | The ID of the routine, its one-time code, when creating it was attempted, and when it first got its own name. |
| `hevy_exercises` | lift | The ID of the exercise in Hevy, found by its title. |

- **A routine is Ninety's only because `hevy_routines` names it.** The gate refuses, before anything is sent, a routine or folder ID that is not recorded for that account, one the user had before, and any write when it is not known what the user had. IDs are compared as text in one form: a folder ID, which Hevy documents as a number, is its plain digits, and an answer with anything else in its place is refused.
- **Creating is recorded before Hevy is asked.** The attempt is stored, the routine is created with a code in its title, for example `Squat (Ninety 4f7k2q9x)`, its ID is stored, and an update gives it its own name. A crash between any two of these steps is finished by the next call.
- **When the answer to a creation is lost,** the next call looks for the code. Exactly one routine with exactly that title is ours. None: no other is created until 10 minutes have passed since the attempt, and the routine stays `pending`. Anything else is ambiguous: the write is `failed` and nothing is picked. A routine is never recognised by its content.
- **A folder cannot carry a code,** because Hevy has no way to rename one. After a lost answer it is ours when exactly one folder is called `Ninety`, is not one the user had before and was created after the attempt began. Ownership of routines does not depend on it.
- **Limits.** A creation that Hevy finishes more than 10 minutes after the attempt, or lists later than that, is created twice; the first of the two keeps the code in its title and is recorded nowhere. Clocks that disagree can make a lost folder look older than its attempt, which ends as `failed`. An account that is deleted and signs in again starts anew: its old Ninety routines are then the user's own, and on a free account they take the four places.
- **What an update replaces.** The whole routine: its title, its folder, its exercises, their sets and their pinned notes. A name, an exercise, a set or a note the user added to a Ninety routine is gone after the next write. Ninety sends no rest time, no superset and no routine note, so what the user set there may be gone too: Hevy does not document what it does with what is left out. The user has to be told before accepting.
- **Migration 0005 is not downgraded once anything was written.** Without `hevy_before` and `hevy_routines` Ninety would take its own routines for the user's, and create new ones.
- **What was replaced is recorded before it is replaced.** `write_routine` reads the routine and hands it to its caller, who has to store it, and only then writes. That is what an undo puts back.

### Accepting a proposal

`accept` in `server/domain/changes/` commits one short transaction at a time, and none is open while Hevy answers.

1. **Look** (lock on the account): the proposal is this account's and pending, and an assistant may write.
2. **Ask Hevy for the routines.** If that gets no answer, nothing was changed: 503. A proposal that writes no routine skips this.
3. **Judge the workouts that wait,** unless the proposal is a workout's own. See below.
4. **Move the program** (lock on the account): look again, `decide`, write `programs` with `opened_at` of every track whose routine the change plans moved to now, record the change, make it the one that owes its routines, all `pending`, and calculate the other pending proposals again. From here on the change stands.
5. **For each routine:** take hold of it (lock on the account); let `write_routine` read what Hevy holds, store that, and write; then record the result (lock on the account). When it was written, that same transaction moves `opened_at` of its tracks to the time of the write, raises the version, and calculates the other pending proposals again.

- **A crash after step 4** leaves a change with `pending` routines. Accepting the same proposal again goes on with those it still owes. What Hevy already holds is recognised and not written again.
- **What was replaced is what the last write found.** Every try reads the routine and stores the reading right before it writes. A later try keeps the earlier reading in one case only: Hevy holds the whole plan of this change, because an earlier write arrived and its answer was lost, or because a finished workout left exactly that. Either way nothing is replaced any more, and an undo has to bring back what was there before. Anything less than the whole plan, a finished workout on top of it included, is read again as what was replaced. So when a write arrived without an answer and the user trained on it before the next try, `replaced` is the routine as they left it.
- **What the routine held before the change is kept too.** `held_before` is the reading before the first write of this change that can have arrived. An undo writes it back, and not `replaced`, which can hold the plan of the change itself. `may_have_written` says which reading that is. It becomes true with the reading, right before a write is sent, and goes back to what it was when Hevy refused the write or was not asked. While it is false, Ninety knows that it changed nothing: whatever the user does to the routine is what the change found, and `held_before` follows the newer reading. After silence, a crash or a creation that Hevy took, nobody knows or something is there, and it stays. It is null when Hevy had no such routine; a `replaced` beside it is then only what an unfinished creation had become. Rows from before migration 0009 count as written once they were read, and those from before 0008 have the last reading, the only one there was; a downgrade of 0008 drops the first readings.
- **What counts as the plan being held:** the title and, in order, each exercise with its notes and its sets, with everything Hevy lets a set say. A rep range or a second note that the user added makes the routine differ.
- **The time of a write that is recognised later is the time it was recognised,** for `written_at` and for `opened_at`. When Hevy took it is not known. A workout done on the new routine in between is `stale`; the other choice, the time of the reading, could count one done on the old numbers.
- **One write of a routine at a time.** `program_routines.writing_since` is the hold. Another write leaves the routine `pending`. A hold older than 15 minutes belongs to a process that died and is taken over; whoever lost it records nothing. A write that takes longer than that and still reaches Hevy could overwrite a newer one: each request ends after 20 seconds, so that takes dozens of them in one write. Accepting again while a dead process has the hold answers with the routine `pending` and tries nothing. A creation that outlives its hold, with the proposal accepted again meanwhile, can leave one more routine in Hevy, with the code in its title and recorded nowhere.
- **A newer change takes a routine over** while an older one writes it: the older change records its result, the routine stays `pending` for the newer one, and no `opened_at` moves.
- **What waits follows the program** (`following.py`). No pending proposal touches a track that step 4 changes, because a track has one at most. The proposals for other tracks get the new version, so that `mark_stale` leaves them alone and the workouts behind them are not read again; one that counts the very workout this change counted ends, because a workout moves one lift. When a late write reopens a track, a proposal for that track goes on with the later `opened_at`, except one that judged a workout: that workout was done before the write, so it is `stale` by section 8.6 of the rules.
- **The first write to Hevy is the user's alone** (`the_user_wrote_first` in `allowing.py`). Beside `mcp_writes`, in both looks, an assistant is refused while there is no copy of what the user had (`has_copy`), because the next change would then take it and create the folder and the routines. That is the state before the first change, and after one that the user accepted and that ended before it had reached Hevy, because Hevy did not answer or has no exercise for a lift. An undo writes too, so an assistant's undo is refused in the same state. Automatic mode asks the same function. An assistant is refused the first change itself (`Proposal.first_change`) also once there is a copy, when it only sends the acceptance again: what is left of that change creates routines. One state remains where an assistant's request creates something: the user's first change took the copy and Hevy then did not answer for the folder or a routine. A later change that an assistant accepts under `mcp_writes` can then be the request that creates the folder, and its plan is written to that routine before the user's own, which ends `taken_over`. The copy and the existence of the folder and the routines are still what the user accepted, and the assistant's change can be undone.
- **`mcp_writes` is asked when a request begins and again when it moves the program,** each time with the account locked. A change that was accepted while it was on is written to the end by that request, also when the user switches it off meanwhile. Sending the acceptance again is a new request, and is refused then.
- **Judging before a change** (`judge_waiting` in `server/domain/workouts/`, section 8.7 of the rules) concerns every proposal but one of origin `workout`: a new training max, preferences, another unit, a skip, a count by hand and a new program, from the user or an assistant. It takes the account's workouts that Hevy has announced and nobody has judged, also those that are not due yet or that the worker is reading right now, and handles them exactly like the worker. Whoever is first has judged a workout.
  - An assistant's proposal gives way to a workout that moves its track, and accepting it is then `proposal_stale`. A proposal of the user holds its tracks, so the workout is held as `awaiting_decision` and, where the change plans its routine, is `stale` right after.
  - At most 10 workouts for one request, the oldest first. While any is unjudged, because Hevy did not answer for it, it could not be read, or there were more, the answer is 503 `hevy_unavailable` (403 `hevy_not_connected` without access) and the proposal waits. The next request goes on from there. A workout that could not be read is `failed` by then and holds up only the one request.
  - After such an answer the program, its routines and the changes are as they were. The workouts read before the one that failed are judged all the same: one can be held, or have a proposal of its own that displaced an assistant's.
- **Migration 0007 takes the programs with it when it is downgraded.** Their routines name changes that are gone, and nothing before it could make a program.

### Undoing a change

`undo` in `server/domain/changes/undoing.py` has the steps of accepting. An undo is a change: its routines have the same gate, hold, 24 hours and worker, and it takes them over from the change it undoes, whose plan nobody writes any more.

1. **Look** (lock on the account): the change is this account's, an assistant may write, and it is the newest one that is no undo and not undone. The first change is never undone, because Hevy has no delete. For a change that is already undone the answer is its undo, whose open routines are tried again.
2. **Ask Hevy for the routines,** unless none is to be written. No answer: 503, and nothing was changed.
3. **Judge the workouts that wait,** like before an accept. While one is unjudged: 503.
4. **Move the program back** (lock on the account): look again; write the state, the preferences and the demo mode from before the change, with a new version; record the undo; make it the one that owes the routines of the undone change.
5. **For each routine** what accepting does.

- **`opened_at`.** Every track whose routine the undo writes is opened at the undo and again at the write, like after any change, and no track is opened earlier than it was. So what was done on the undone plan is `stale`. The undone workout is the exception, in `undone_changes` of `server/domain/workouts/judging.py`: it is judged, or counted by hand, by the `opened_at` its lift had before the change, while the lift is in the same cycle and week with the same training max. The value is read from `changes.state_before`. For a workout that was counted and undone twice it is the one from before the first time.
- **What is written.** `held_before` of the undone change: the title, the exercises, their sets and their pinned notes. In three cases it is something else, and the first that applies counts:

  | The undone change | What the undo writes |
  | --- | --- |
  | came when Hevy did not hold the plan from before it, because an earlier change was never written | the engine's plan for the program before the change, or Hevy would hold older numbers than the program |
  | never read this routine, or read it and wrote nothing | nothing: whatever Hevy holds is the user's |
  | found no routine (`held_before` is null) | the engine's plan for the program before the change; the routine stays |

- **What Ninety last wrote** is two facts after an undo. `program_routines.written_plan` is the plan from before the change: the numbers the routine stands for, which `routines_before` and the `before` of an effect show. `written_routine` is the content the undo wrote, the user's version of that plan. It is null whenever the plan itself was written. `differed` compares with the content when there is one, so an undo does not make the next change say that the user changed something. Whether Hevy holds a write already is asked of the content that is being sent.
- **Whether Hevy held the plan from before the change** is what the write of the change before it says, the newest older one that planned the routine: `written` or not. No two plans are compared for it, because a release can word a plan differently, and then no record from before the release would equal any plan made after.
- **Limits.** Where Hevy did not hold the plan from before the change, an edit of the user is not put back; it stays in `held_before` of the undone change. That is the case after a change that Hevy never confirmed, also when it had taken it. A downgrade of migration 0010 drops what undos wrote, and the next change then says `differed` for a routine that has the user's version.
- **What follows, in the same transaction.** Pending proposals that touch a track of the undone change end as `stale`, and the workouts behind them are queued. The others are calculated again and go on. The workout behind the change is `undone`, and nothing but the user's `recalculate` judges it again. Where the undone change was a count by hand, it can be counted by hand again.
- **When a new program is undone,** `programs.created_at` goes back to the acceptance of the program before.

### Finishing what a change owes

The worker process `python -m server.worker.finish_changes` calls `finish_what_waits` (`retrying.py`) every 5 seconds. Any number of them can run. A round first ends what is over, then tries at most 20 routines through the same `finish_routine` as an accept, with a gate for the account of the row.

- **When a routine is tried.** It waits as long again as it already has since `pending_since`, at least 5 minutes and at most 1 hour: after 5, 10, 20, 40 and 80 minutes, then every hour. 5 minutes is what Hevy asks for after a 429, and longer than a request that accepted needs to get to its first try of the next routine. It is asked again under the lock, so a worker that comes second leaves the routine alone. A user who asks again does not wait.
- **Whose turn it is.** One routine of each account in a round, the one whose last try is oldest, and the accounts in that order too. An account that owes four does not go before one that owes one. While another routine of the account was tried in the last 5 minutes and is still `pending`, none of its others is tried: Hevy does not answer, or is being asked right now.
- **Somebody is writing it:** a routine with a hold younger than 15 minutes is neither tried nor given up. An older one belongs to a process that died, and is tried when it is due.
- **A `failed` routine that is asked for again** is `pending`, with 24 hours of its own, from the moment it is taken hold of. So when that request dies, the worker goes on with it, also when Hevy had taken it.
- **After 24 hours** from `pending_since`, which no try starts again, it is `failed` with `hevy_unavailable`, for the change and for the program. Only accepting again tries it once more, and gives it another 24 hours.
- **A routine that a newer change took over** ends for the older change in the next round as `failed` with `taken_over`, without waiting for the 24 hours. `pending` would say that the server is still writing it. If the older change is writing it at that moment, that write says how it ended.
- **No switch is asked.** `mcp_writes` gated the request that accepted, and `paused` only stops the judging of workouts.
- **Without tokens that Hevy accepts** a routine is `failed` with `hevy_not_connected` at once. The user signs in and accepts again. For an account that was removed nothing is left to write.
- **A mistake of ours** (`WriteRefused`, or a routine that cannot be described) is logged and leaves the hold, so it is tried again after 15 minutes at the earliest, and is `failed` after 24 hours.
- **At most 4 accounts are written for at once** by one process, with at most 8 connections, like the worker that judges workouts. Told to stop, it finishes the round, which can take minutes when Hevy is slow. Killing it is safe: the next one goes on after the hold.
- **The log** has the routine's slug, the account's ID and how the try ended.

### Judging a workout

`drain` in `server/domain/workouts/` turns what Hevy announces into judged workouts. The worker process, `python -m server.worker.judge_workouts`, calls it every 5 seconds.

| Column of `workouts` | Why it is there |
| --- | --- |
| `id`, `account_id` | Ninety's own ID, and whose it is. Deleting the account deletes it. |
| `source`, `hevy_id` | Where it came from, and what to ask Hevy for. Unique per account, so any number of deliveries is one record. A simulated workout has no `hevy_id`. |
| `started_at` | When it started. Null until Hevy was read once, because a delivery only names the workout. |
| `status`, `held` | What was decided, and why it moved nothing. `held` stays while a proposal to count it by hand waits. |
| `session` | The program's session whose routine it was started from, or null. Whether it can be counted by hand depends on the tracks of that session, and that is answered without asking Hevy. |
| `verdicts` | The engine's verdict for each track that was judged. The database takes only the four fields of a verdict, with no figure outside the engine's own line. |
| `recorded_at` | When Ninety was first told of it, which decides when a record nobody needs is deleted. |
| `queued_at`, `not_before`, `attempts` | The queue: since when it waits, when it is due, and how often it was tried. Empty once it left the queue. |

- **No exercise and no set is stored** (rule 7). To judge a workout again, it is read from Hevy again. The proposal it led to names the workout in `proposals.workout_id`, together with its account; the record does not name the proposal.
- **From a delivery to a record.** `queue_deliveries` makes a `queued` record for each announced workout that has none. The recording is not changed and is deleted when it is 14 days old; the record is what says that it was handled. A delivery for a user without an account, or with an ID that cannot be one of a workout, makes no record.
- **One handling.** Hevy is read first, with no transaction open. `judge_workout` then locks the account and decides in one transaction: `paused`, `no_program`, `awaiting_decision` when a pending proposal of a workout or the user holds a track of the session, and otherwise what the engine's `advance` says. A workout that moves a track becomes a proposal through `propose`.
- **Only a `queued` workout is judged,** which is checked under the lock. Whatever was decided about it stands when it is announced again. Workouts of one account that were read together are judged from the oldest to the newest.
- **When a proposal ends,** workouts follow in the same transaction. `decide` and `mark_stale` are the two ways to end one, and both call `follow_the_end`, once for each proposal.

  | The proposal | Its own workout | Workouts that waited for its tracks (`awaiting_decision`) |
  | --- | --- | --- |
  | applied | `counted` | `held` as `stale`, for good, where the change plans the routine of the track anew; otherwise `queued` and judged again |
  | rejected | `rejected` | `queued` and judged again, the oldest first |
  | `stale` | `held` or `undone` again if it was being counted by hand, otherwise `queued` | `queued` and judged again, the oldest first |

  An assistant's proposal changes its own workout only when it is applied, and none waits for it. A simulated workout is never queued again, because there is nothing to read: it ends `held` as `stale`, and the user simulates another one.
- **The worker ends proposals too.** Each round begins with `mark_all_stale`, so a workout whose proposal expired is judged again although nobody opens the app.
- **What is kept, and for how long.** A record of a workout from one of Ninety's routines stays as long as the account. A record of a workout from no such routine, or from before the program was created, only keeps a delivery from being read a second time. The daily clean-up deletes it once it is 14 days old and no recording of it is left, unless a proposal names it. So is one that `failed` before it was ever read, because nobody knows whose workout it was.
- **When Hevy does not answer,** the workout stays `queued` and waits as long again as it already has, from 1 minute to 1 hour, and at least as long as a rate limit asks. After 24 hours it is `failed`. It is `failed` at once when Hevy refuses the request, does not have the workout or no longer accepts the account's tokens.
- **When the worker dies or fails,** the workout is free again 10 minutes after it was claimed, and `failed` after 5 attempts.
- **At most 4 accounts are read at once** by one process. Each takes one connection from the pool at a time, and one outside it while its tokens are refreshed: 8 for one worker at the very most.

### Automatic mode

With `automatic` on, Ninety accepts the proposal a workout leads to, through the same `accept` as the route, as `ninety`. Everything that holds there holds here: the ownership check, the record with its calculation, one write of a routine at a time, and the worker that finishes what Hevy did not take.

- **What it accepts.** Only a proposal of origin `workout`, for an account that is not paused and for which the copy of what the user had in Hevy was taken (`has_copy`), which the first change the user accepted does. `ninety_may_accept` asks all of it with the account locked, before Hevy is asked and again in the transaction that moves the program. A count by hand, a skip, a training max, preferences, a program and whatever an assistant proposed always wait for the user.
- **When it accepts.** Right after the judging that made the proposal, with the switch on at that moment, and never later. In the worker that is only the first judging of a workout. In `recalculate` and `simulate_workout` the user asks for the workout now, so it can be one that was judged before. Never one that was turned down: `was_turned_down` looks for a rejected proposal of any origin for the workout, and for an undo, however long ago and whatever became of the workout since.
- **When it does not.** A proposal that Ninety did not accept then is the user's, for good: because Hevy did not answer or lets nobody in, because the process died, because the switch was off or was switched off in between, because the user decided first. Nothing tries again. A workout that comes back into the queue, after its proposal expired or because the proposal it waited for was rejected, is judged again and its proposal waits for the user. So does one that is judged while a user accepts something else.
- **Switching it on** accepts nothing that waits. **Switching it off** stops what has not moved the program yet; a change that was accepted is written to the end.
- **One after the other.** Each workout is judged and accepted before the next one of the account is judged. Accepting opens the track anew, so of two workouts for one lift that arrive together the older counts and the other is `stale`.
- **Nothing is open while Hevy answers,** in `simulate_workout` too: it judges in one transaction, accepts, and reads what became of the workout in another.
- **The log** has the proposal's ID, the account's and the outcome.

### Asking about workouts

- **Lists are sorted by Ninety's own ID,** the last recorded first, because a workout that was never read has no start.
- **What is derived and not stored** (`viewing.py`): `proposal_id` is the newest pending or applied proposal of origin `workout` or `user` that names the workout. `can_count` needs a workout held as `partial`, `off_plan` or `not_ninety`, or one that is `undone` after a count by hand, and a track of its routine (any track, when it is from none of ours) that nothing holds and that was opened before the workout started. `can_recalculate` is false while the workout is queued, proposed, counted or awaiting a decision, for a simulated one, and while the account is paused or has no program.
- **Whether a routine is written over** (`replaces`, in `server/domain/changes/replacing.py`) is asked of `hevy_routines` while a proposal waits, and of `held_before` once its change has read Hevy. In between, and for a proposal that came to nothing, it is whether Ninety had written the routine.
- **`recalculate` changes nothing until Hevy has answered.** With a workout it judges that one again. Without one it reads one page, the 10 newest workouts, and judges those that started after the program was created and were never judged: new to Ninety, still queued, `failed`, or held as `paused` or `no_program`. What the engine refuses stays in the queue for the worker.
- **`dry_run` is the same handling in a transaction that is always rolled back,** on a record made for it, so it cannot differ from what would happen and stores nothing.
- **A workout whose change was undone** is the one that is not judged by the program as it stands: see [Undoing a change](#undoing-a-change). `dry_run` judges it the same way.
- **`simulate_workout`** makes the sets from the plan, judges them and drops them.

## App (`app/`)

- Expo with Expo Router and TypeScript: one codebase for web, iOS and Android. Web is the first target and must be comfortable in a phone browser. Native builds come later.
- As of December 2026 the stable Expo SDK is 58; SDK 59 is in beta. Build on 58 and do not migrate before submission.
- Login: the app opens the system browser, the backend runs OAuth with Hevy, and the app returns with a Ninety session token.
- Screens: onboarding (program, training max, units, plates), week preview, proposed changes after a workout, change log with undo, settings (automatic mode, MCP writes, delete account and data).
- Push notifications (Expo Notifications) arrive with the native builds.

## MCP server (`server/mcp/`, path `/mcp`)

- Official MCP Python SDK (`mcp`, pinned), Streamable HTTP transport, same service as the REST API.
- Read the current specification before writing code. As of December 2026 the latest stable revision is 2026-07-28: no protocol-level sessions, no `initialize` handshake, Dynamic Client Registration deprecated. The server is stateless.
- Authorization per the specification: the server is a resource server with Protected Resource Metadata (RFC 9728); tokens are issued by our backend, which delegates user login to Hevy. See [Authorizing an assistant](#authorizing-an-assistant).

**As served.** `POST /mcp` answers each request with one JSON body and keeps nothing between two, so any process answers any request. The SDK serves the protocol, for clients of revision 2026-07-28 and of the handshake revisions alike; `create_app` runs its task group in the application's lifespan. The endpoint is a route of the API's own router (`server/api/routes/mcp.py`), never a mount, which would answer in the web app's place. What comes before the SDK is `McpEndpoint`, in the order that costs least first:

1. **Host and origin.** Only the host of `PUBLIC_URL` is answered (421 otherwise; a local run also answers at loopback names). A request that names any `Origin` is refused with 403, also a preflight: no client that runs in a page is supported, and the specification asks a server to refuse an origin it does not know. Behind a proxy that rewrites `Host`, every request would be 421. The switch for that is `validate_host=False` of the SDK's `TransportSecuritySettings`, built in `transport_security`; the origin is still checked then. It is not a variable of the environment today.
2. **A token at all.** Without `Authorization: Bearer` the answer is 401 with `WWW-Authenticate: Bearer resource_metadata="...", scope="ninety:read"`, before anything is read or looked up.
3. **The body,** at most 64 KiB, else 413.
4. **A place,** on the lane of the signed-in requests, as for the REST API: an account's assistant and its app share the account's five places, of which its assistants hold two at most, and waiting ends with 429 and `Retry-After`. The place is given back when the answer begins.
5. **Whose token it is:** `find_access` with exactly `Settings.mcp_resource`, in a thread and a transaction of its own. A user's session, a token for another resource, an expired or ended one: 401 with `error="invalid_token"`.
6. **The scope of the tool that is called.** A token that lacks it gets 403 with `error="insufficient_scope"` and every scope the tool needs, not only the missing one: a client that asks again for exactly those keeps what it had. `AssistantTools.call_tool` checks the same again, since it is the tool that must not run. The list of tools is the same for every token.

`GET /.well-known/oauth-protected-resource/mcp` names `Settings.mcp_resource` and `Settings.issuer`, the strings of the authorization server's own metadata. It is served at the path of the endpoint only: the specification asks for one of that, the root form and the challenge, and Ninety has the first and the last. The 413 and the 429 are the API's own error body, the 401 and the 403 of a scope are RFC 6750's, and what the SDK's check of the host and the origin refuses is a line of text. Every answer of `/mcp` says `Cache-Control: no-store`, except an error of ours. Nothing of a token is logged at any level, and nothing of a request's body as the server is started. Below its level the SDK writes a little of one: at info, why a tool refused a call, with the names of the fields and the operation's sentence; at debug, what is wrong with a body that is no message. The name of a tool that does not exist is written nowhere, because Ninety refuses it before the SDK does.

**A tool is the REST operation.** `server/mcp/tools.py` gives each tool the route function of the operation and returns the contract's model, which is also the tool's output schema. Two tools select from an answer: `preview_next_session` takes the routine that `Program.next_session` names, `explain_weight` one set of it by its place. `answer` runs the operation in one transaction with the assistant's session row; the token is never passed on.

- **What the endpoint found was true then.** So `hold_session` takes the account's lock and then a share lock on the session's row, for every tool. Signing out everywhere and deleting the account take the first, ending one assistant waits for the second. Whatever a tool stores is stored for an assistant that is still connected, or not at all.
- **Errors.** A refusal the contract names is a tool error with its code after the SDK's words `Error executing tool <name>: `, and so is an argument outside the contract, as `invalid_request` with the field. A session or an account that ended meanwhile is a protocol error, and the next request is 401; so is a tool that does not exist. Anything else is the SDK's neutral error, without a word of the cause.
- **The lane.** No tool waits for Hevy, so all of them are on the lane of the transactions. A test reads which operations each tool calls and fails when one of them waits for Hevy or when a tool calls none.
- **Proposing.** `propose_training_max` stores a proposal of origin `assistant`: it holds no track, the user's own and a workout's displace it, and so does the same call sent again, which is why it is not announced as idempotent. No tool accepts, rejects or undoes.

- Which revision and which client registration method Claude and ChatGPT support today is checked in a spike before the authorization is built. The result is recorded in `docs/DECISIONS.md`.
- The server has no model of its own. The user's own assistant answers.

The tools the project committed to. The last two are not served yet; beside the others are the reads of the contract under their own names: `read_change`, `list_proposals`, `read_proposal`, `list_workouts`, `read_workout` and `read_settings`.

| Tool | Kind | Returns |
| --- | --- | --- |
| `get_program` | read | Current program, training maxes, week of the cycle |
| `preview_next_session` | read | The next session with weights and the calculation |
| `explain_weight` | read | Where one specific weight comes from |
| `list_changes` | read | The change log |
| `propose_training_max` | propose | A training max change as a proposal with the routine diff; writes nothing to Hevy |
| `apply_change` | write | Applies a previously prepared proposal |
| `undo_last_change` | write | Reverts the last change |

Read tools carry `readOnlyHint`; `propose_training_max` carries neither it nor `destructiveHint`. Write tools carry `destructiveHint`, apply only a proposal prepared earlier and go through the same path as the app. The user can switch MCP writes off in the app settings.

Fallback if remote authorization costs too much time: a local stdio server with a key generated in the app, documented in the README.

## Hosting

Railway or Fly.io, own domain, HTTPS, public addresses for the webhook and `/mcp`. `main` deploys automatically to staging.

CI on every pull request: engine tests, backend tests, lint, type checks, secret scan, contract check, web build.

## Privacy

Minimal OAuth scopes: `read-workout`, `modify-routine` (which includes reading routines), `read-exercise`. The privacy page states what is stored, where and for how long, and that data returned by MCP tools goes to the assistant the user connected.
