# Decisions

One dated entry per decision: the decision, why, and what was rejected. Newest first.

## 2026-12-26: What an assistant that repeats itself costs

- **An account keeps the 20 newest stale proposals of its assistants.** The older ones are deleted by the transaction that stores the next. An assistant can propose the same again and again, and each proposal is about 4 KB and a line in the user's list. Nothing refers to a stale one: a change only ever names an applied one. Rejected: the daily clean-up, which bounds nothing within a day; and a limit on proposing, which would refuse the one the user wants.
- **An account's assistants hold two of its five places.** With four calls looping, accepting a proposal over HTTP took the user this long, as a median on one machine with nothing else running: 3.2 s before and 1.7 s after while they propose, 1.6 s and 0.9 s while they read the program, 0.6 s and 0.4 s while they read the settings, and 0.2 s with no assistant. Reading the program went from 0.39 s to 0.21 s, from 0.19 s to 0.11 s and from 0.08 s to 0.06 s; it is 0.04 s with no assistant. Rejected: one place, with which two assistants of one user would stand in line for each other; and a lane of their own, which would need connections of its own.

## 2026-12-26: The tools of an assistant

- **Every tool takes the account's lock and holds its session's row, the reads too.** One guard for all, so that none can lack it. The cost is that the calls of one assistant wait for each other and for the user's short transactions. Rejected: a check only where something is stored, which is a flag to forget; and a lock on the session's row alone for the reads, which deadlocks with signing out everywhere (30 of 40 rounds when measured), because a read then holds the row and waits for the account in `mark_stale`, while the sign-out does the opposite. Nobody should take the lock away from the reads for speed without removing `mark_stale` from them first.
- **The scopes are checked where every call passes,** in an override of the SDK's `call_tool`, under the name the call named. Rejected: the check in each tool, whose name would be written twice; the SDK's middleware, which its documentation calls provisional.
- **`preview_next_session` answers a `ProgramRoutine` and `explain_weight` a `SetPlan`,** both as `read_program` has them. A set is named by the `track` and its place in `sets`, because a lift can be trained in two tracks and a role or a weight can occur twice. Rejected: shapes of their own, a second contract.
- **`propose_training_max` is announced as neither read-only, destructive nor idempotent.** The same call again leaves a new proposal and a `stale` one.
- **Changes and proposals come five at a time unless asked otherwise.** Each holds whole routines before and after, and an assistant has to read all of it. The bounds, 1 to 100, are the REST API's own.
- **The list of tools is pinned as a file.** What an assistant reads there decides what it calls, so a changed word is reviewed as a change of the API.

## 2026-12-25: The MCP endpoint, as served

- **The SDK serves the protocol and nothing of the authorization.** `mcp` 2.4.1, pinned, with `streamable_http_app(json_response=True, stateless_http=True)`; its session manager's `handle_request` is the endpoint behind Ninety's own door. The SDK's resource-server half (its token verifier, its 401 and its metadata route) is not used: the token has to be looked up once, under admission, with exactly the configured resource, and the scope of a tool has to be refused with HTTP 403 before the tool runs, which needs the scopes in front of the SDK. Rejected: the SDK's verifier beside a second lookup in front of it; the SDK's embedded authorization server, as before.
- **A 401 asks for `ninety:read` only.** A client takes the scope of the challenge as what to request, and a client that only reads should not be given more. A tool that needs `ninety:propose` answers 403 with both scopes, and the client asks the user again.
- **Any `Origin` is refused, and no preflight is answered.** No client that runs in a page is supported. Rejected: a list of origins, until such a client exists.
- **No variable for a proxy that rewrites `Host`.** The host of `PUBLIC_URL` is the one that is answered. To be decided on the first deployment, where a 421 for every request would show it; the SDK's `validate_host=False` is then the change.
- **The body is parsed twice, by the same parser.** The scope is refused before the SDK is reached, so the door reads the name of the tool itself, with `pydantic_core.from_json` as the SDK does. Rejected: `json`, which raises another kind of error on a deeply nested body, and the `Mcp-Name` header, which clients of the handshake revisions do not send.
- **The dependency brings** `mcp-types`, `jsonschema` (with `attrs`, `referencing`, `rpds-py`, `jsonschema-specifications`), `pyjwt`, `python-multipart`, `sse-starlette`, and `httpx2` (with `httpcore2` and `truststore`), which was a development dependency before; `pywin32` on Windows only. Whatever else it needs was a runtime dependency already.

## 2026-12-25: The OAuth endpoints, as served

- **CORS on the metadata and the token endpoint, for any origin, and nowhere else.** OAuth 2.1 requires the token endpoint, and the metadata beside it, to be readable by a client that runs in a browser, and forbids it at the authorization endpoint. `*` is safe because neither endpoint reads a cookie or a session. No preflight is answered: a form post and a plain GET need none. Rejected: a list of origins, which would be a second list of clients to keep; and answering preflights for extra request headers, until a client is seen to need one.
- **The client document is fetched with what the standard library has:** `asyncio` streams for the connection and `http.client` to read the answer that arrived. Nothing installed for the running service fetches asynchronously, and the fetch is one GET with a deadline and a byte limit. Rejected: a new dependency for it; and a thread per fetch, which a slow host would hold.
- **A refused document is not kept; a usable one is, for five minutes.** The draft says not to cache errors. What bounds repeated fetches of a made-up `client_id` on a listed host is the rate limit per address.
- **The port is not compared for every loopback address the gate knows,** `localhost` included. OAuth 2.1 requires it for the IP literals and says that `localhost` works the same way and is not recommended.
- **The token request must name the `redirect_uri`,** as OAuth 2.0 has it and as the stored code is compared. OAuth 2.1 drops the parameter; a client that follows only 2.1 is refused with `invalid_request` and spends no code. To be decided again when such a client is seen.
- **A limit of the REST API is said in the endpoint's shape.** The token endpoint answers 429 with `temporarily_unavailable`, which OAuth defines for the authorization endpoint and has no counterpart for here.

## 2026-12-25: Answers about an account stay out of caches, refusals included

- **Every answer of the routers that hold something of an account carries `Cache-Control: no-store`,** an error like a success: the program, proposals, workouts, changes, settings, assistants and the session. It is set by a route class, `UnstoredRoute`. A dependency could not do it, because an exception replaces the response the dependency wrote to. Without it, as before: `read_health`, `list_programs`, `preview_program`, `delete_account`, and an error of the server's own, which is one neutral sentence.
- **`AssistantDecision.approve` is a JSON boolean and nothing else.** A string or a number in its place is 422 and leaves the request undecided: the field grants access, so nothing is read into it.

Tasks affected: none has to change. The app sends a boolean.

## 2026-12-25: The contract requires what is always sent, and a 503 says what it left alone

- **`Verdict.name` and `RoutineChange.replaces` are in `required`.** They were always sent, and the app's fixtures carry them now.
- **`accept_proposal` and `undo_last_change` have two sentences for 503 `hevy_unavailable`.** When Hevy could not be read at all, nothing was changed, and the sentence says that. When a workout that waited could not be judged, others can have been, so the sentence says that the program and the routines were not changed. The code is the same, because the client does the same: send it again.
- **The two operations that sign in have the body limit of the others,** 8 KiB, and answer 413 `content_too_large`.

Tasks affected: none has to change. A client can rely on the two fields.

## 2026-12-25: Ninety is the authorization server for its assistants

Four operations and their schemas are added to `server/openapi.yaml`: `look_up_assistant_request`, `decide_assistant_request`, `list_assistants`, `delete_assistant`. Nothing that exists is changed. They are listed in `server/not_implemented_yet.txt` until the storage arrives.

- **Ninety issues an assistant's token itself.** Hevy cannot be the authorization server: its OAuth has no PKCE and one redirect URI, and its tokens never leave the backend. Rejected: a hosted identity provider, a new vendor holding identities that would still delegate to Hevy; and the MCP SDK's embedded authorization server, which the SDK advises against and which sits outside the admission, error and contract rules here.
- **Consent is a screen of the web app, approved through the REST API.** There is no cookie, so the authorization endpoint cannot know the user. It stores the request and hands the browser to `/connect` with a handle; the app approves with the user's bearer token, which no foreign page can ride on. Rejected: a server-rendered page, which needs a cookie session built first.
- **Consent is asked every time.** A public client can be imitated, so an earlier approval skips nothing. The screen names the client, the host of its ID, the host of the redirect address and the scopes, and warns for a loopback address. For client metadata documents the MCP specification (2026-07-28) requires the redirect host to be shown and recommends the warning; its security guidance asks a consent page to name the client and the scopes. The lookup gives the hosts, in lower case and ASCII form, and the address the answer of this request goes to, port included, which is what the specification's security guidance asks a consent page to show; never the `state`. For a loopback client that registers an address without a port it is that address with the port the request named. The name is one line without control or direction characters.
- **A client is a metadata document from a listed host.** No client table and no registration endpoint; nothing about a client is stored beyond its ID and the name that was shown. Rejected for now: dynamic client registration, deprecated in the specification, which needs a table anybody can fill.
- **The token is a session of kind `assistant`, bound to `/mcp`, for 30 days, never extended, with no refresh token.** It is refused by every REST operation, and a user's session is refused at `/mcp`. Rejected for now: a one-hour token with a rotating refresh token, which adds a grant type, rotation and reuse detection for a token that can be revoked at any moment.
- **Three scopes, each including the narrower:** `ninety:read`, `ninety:propose`, `ninety:write`. The first two are granted from the start, because a proposal writes nothing to Hevy. `ninety:write` is named and not granted yet. The scope is the user's answer for one assistant; `mcp_writes` stays the account's switch. A write needs both and, as for any assistant, the user's own first write to Hevy before it. A list of scopes names each one; a broader one does not stand for the narrower.
- **The handle travels in a fragment and in request bodies, never in a path,** so it reaches no access log. A request has no owner until it is approved, so any signed-in user who holds the handle can read and decide it; without a user's session a handle does nothing. It is decided once and expires after 10 minutes. The code of an approval works for one attempt within 60 seconds.
- **Revocation is the user's:** one assistant, all at once with `delete_all_sessions`, or the account. No revocation endpoint for clients yet: a client that wants to disconnect drops its token.

Tasks affected: the storage and the four operations, the OAuth endpoints, `/mcp`, and the app's `/connect` screen and its list of connected assistants.

## 2026-12-25: The first write to a user's Hevy account is the user's own act

An assistant accepts and undoes nothing until a change the user accepted has taken the copy of what the user had in Hevy, whatever `mcp_writes` says, and it never accepts or finishes the change that makes the first program (`Proposal.first_change`); both answer 403 `assistant_not_allowed`, and automatic mode asks for the same copy. With that first write Ninety creates its folder and routines, which nothing takes back; asking only for `first_change` was rejected, because the user's first change can end before it has reached Hevy, and the next one would then be the first write.

## 2026-12-25: The contract gives the clients the facts they had to infer

Fields, enum values and sentences are added to `server/openapi.yaml`; nothing is removed or renamed, and no operation is added.

- **What accepting means is said by the server.** `Proposal.first_change` (the change that cannot be undone), `Proposal.demo`, and `RoutineChange.replaces`, which is true when a routine in Hevy is written over. While a proposal waits, `replaces` is what Ninety knows of its own routines; in a change it is what the write found. `before` stays the plan that was last written, and can be null for a routine that is there.
- **`Verdict.name` and `RoutineChange.replaces` are always sent and not in `required`.** Requiring them would stop the app from compiling before its own fixtures have them. The app task that uses them can make them required.
- **409 `proposal_pending` names the proposal** in `ErrorBody.proposal_id`, the oldest when several hold tracks. The field is absent from every other error.
- **Two reasons a routine was not written get a name.** `taken_over` was `hevy_unavailable`, and `not_written_by_ninety` was `hevy_refused`. Rows from before migration 0011 keep the reason they have.
- **Automatic mode never accepts a workout that had a proposal rejected or its change undone.** After either, `recalculate` prepares a proposal that waits. Rejected: accepting it because the user asked for it again, which would make a change from a click that promised a calculation. Every rejected proposal of the workout counts, an assistant's too: nothing stored says who rejected it, and where a case is open the server does not accept.
- **A count by hand that was undone can be made again.** The exception for the undone workout (`docs/RULES-531.md` 8.7) covers it. Without it the undo of a mistaken count could not be put right, because the undo opens the lift after the workout.
- **What any operation can answer is listed**: 413, 429 and 503. `content_too_large` joins `ErrorCode`; the server sent it already.

Tasks affected: the app screens that accept, show proposals, changes and failed routines, the MCP tools that do the same, and `delete_account`, whose description gains 429.

## 2026-12-24: The contract says what was decided after it was frozen

Descriptions in `server/openapi.yaml` change, and one field may now be null. No operation, field, enum value or error code is added or removed.

- **A proposal of any origin becomes `stale` 30 days after it was made** when nobody accepts or rejects it, and accepting it then answers `proposal_stale`.
- **`Workout.started_at` is null until the workout was read from Hevy once.** A delivery only names the workout.
- **A workout that waited for a proposal that was then accepted cannot be counted by hand.** It is `stale`, because accepting a change opens anew every track whose routine the change plans (`docs/RULES-531.md` 8.7). The contract said the opposite. `can_count` is false for it and while it waits. One that waited on a track the change held but did not plan is judged like a new one.
- **A workout whose proposal became `stale` is judged again without being asked for.** One that was being counted by hand is held again with its reason.
- **`hevy_refused` also covers a write that Ninety could not make:** Hevy has no single built-in exercise for a lift, or a routine or folder is in a state Ninety will not touch. The change stands, as after a refusal by Hevy.
- **An update replaces the whole routine in Hevy.** The change record keeps what Ninety can read and write of the routine as it was just before the write: its title, its exercises, their sets and their pinned notes. Undoing the change writes that back. What Ninety cannot read or does not write is neither recorded nor restored: the routine's own notes, which Hevy does not return, rest times and supersets. So what the user changed in the first four comes back only by undoing that change, and the rest may be lost for good.
- **Accepting and undoing end only the pending proposals that touch the same tracks.** Pending proposals for other tracks are recalculated in the same transaction and stay pending, with the same ID and origin and a new effect. The contract said only the first half, and only of undo; it now says both of both. The code follows with the task that accepts and undoes.

Tasks affected: the workout operations (`started_at`, `can_count`), accepting proposals and undo (`RoutineWrite`), and the app screens and MCP tools that show workouts, proposals and failed routines.

## 2026-12-23: The REST contract is frozen

`server/openapi.yaml` is the contract the server, the app and the MCP tools are built against; `docs/API.md` explains its flows. A change to an operation, a field or a code is its own pull request with an entry here and the list of tasks it affects. Implementing an operation removes its ID from `server/not_implemented_yet.txt` and changes nothing else in the contract.

What the contract settles:

- **Only `accept_proposal` and `undo_last_change` write to Hevy.** Every change of the program, including creating it, is first a stored proposal; automatic mode is the server accepting the proposal a workout gives. A user's own action always shows its proposal first.
- **The web app holds a bearer session token**, obtained with a single-use code and a verifier the client keeps; the token never travels in an address. Hevy's OAuth has no PKCE, so the binding is ours. A session lasts 30 days from creation and is not extended; one operation ends every session. Rejected for now: a cookie session, which native builds cannot share; the contract leaves room to add a cookie delivery for the web.
- **A change stands as soon as Hevy has answered for anything**, and records each routine as written, pending or failed. Nothing is in Hevy that no change records. A routine is owed by the newest change that planned it and is retried by repeating the operation that made that change. A routine that is gone from Hevy is created again.
- **The change that first creates the folder and the routines cannot be undone**, because the Hevy API has no delete. It always requires a preview and the user's acceptance. Every later change can be undone.
- **Proposals carry their origin.** A workout's or the user's proposal holds its tracks, one per track; an assistant's holds nothing and goes stale when either of the others proposes for its track. With MCP writes on, an assistant may accept any existing proposal and undo the last change; it may reject only its own. MCP writes and automatic mode are off for a new account.
- **Demo is an account mode**: a program made from sample training maxes that writes real routines and accepts simulated workouts. The preview without login is the path that touches nothing.
- **One removal operation.** Disconnecting Hevy and deleting the account are the same act, because Ninety has nothing to keep without Hevy. When Hevy access is lost the account waits 30 days for a new sign-in and is then deleted.
- **Stored about a workout:** its Hevy ID, when it started, and what Ninety decided. No username and no picture are kept, although Hevy returns both at sign-in.
- **Paused** means no workout is judged.

Still to verify against the live Hevy API: its answers for a routine or a folder that no longer exists and for the routine limit of a free account, which decide when a routine write ends as failed.

## 2026-12-23: The engine types are frozen

The types in `engine/src/ninety_engine/` (`weights`, `program`, `prefs`, `state`, `plans`) and the signatures in `core` are the contract the core, the server and the tests are written against. Changing a field, a member or a signature is its own pull request with an entry here. Not a change of shape, and so allowed in ordinary tasks: function bodies, methods and read-only properties on `Weight` for exact arithmetic and for text (each computed weight made through one private constructor that takes a finite, non-negative `Decimal`), validation, an engine-owned JSON codec, and tests.

A definition carries a `revision` and a state records the revision it was written under. Changing any value of a published definition, or any arithmetic that changes a plan, needs a new revision and a migration of stored states; the core refuses a state written under another revision. A test pins the content of `FIVE_THREE_ONE` at its revision: when it fails after a real change of value, bump the revision; when it fails after a change of spelling only (a renamed or reordered field), re-pin without a bump.

Known limits of the program format, recorded instead of solved: a rule that adds weight when the total reps of a session reach a number (GZCLP T3), and more than one bar or plate set in one program.

## 2026-12-23: Recorded webhook requests live for 14 days

The webhook receiver keeps each raw request (headers without credentials, and the body, which carries a workout ID and a user ID) so that a delivery can be replayed while the loop is being built and debugged. A recording is deleted after 14 days and when its user disconnects. The privacy page discloses it. Rejected: keeping recordings indefinitely, and not recording at all, which would leave a failed delivery impossible to reproduce.

## 2026-12-23: Disconnecting removes everything, not only account deletion

The Hevy developer terms require deletion when a user disconnects, so disconnect and account deletion run the same removal and it covers every row tied to the user. The change log stores the routine as it was before each write; because Hevy copies a finished workout's values into the routine, that snapshot can contain weights and reps from the last workout, and the privacy page says so.

## 2026-12-23: Calculations are written to Hevy as pinned notes

The explanation for each exercise goes into `pinned_notes` on the routine exercise. The `notes` field is deprecated in the Hevy API and sets carry no note field. Rejected: the routine-level note, which `GET` does not return and so cannot be verified by reading back.

## 2026-12-23: Scopes are `read-workout`, `modify-routine`, `read-exercise`

`modify-routine` includes `read-routine`, so the fourth scope was redundant. `read-profile` is not requested: the display unit is a Ninety setting, and the fewer scopes the consent screen lists, the better. Scopes appear to be fixed when the OAuth app is created, so this is settled before the app exists.

## 2026-12-23: One deployed environment, on Railway, one origin

Ninety runs as services named `Ninety-*` in the owner's existing shared Railway project, in its single `production` environment, on the Railway-provided domain. There is no separate staging environment: wherever the documentation says "staging", it means this deployment. The API service also serves the exported web app, so the browser talks to one origin and the server needs no CORS. Rejected: a project of its own (the owner keeps his services in one project), a second environment (nothing to protect yet), and separate UI and API services (two origins, CORS, and a second domain for the OAuth redirect).

Railway settings are made through the Railway API for now and listed in `README.md`. Settings as code, applied on merge, would need a project token in this repository whose reach is the whole shared environment; that is revisited when the service set is stable.

## 2026-12-23: 5/3/1 advances each lift on its own

Every lift keeps its own week counter, so the routine for a lift is recalculated as soon as that lift's session is done, and a skipped day holds back only its own lift. Rejected for now: advancing the whole week together, where three workouts out of four change nothing in Hevy and one missed day blocks the week. It may return as a selectable mode once the first mode is complete.

## 2026-12-23: Server persistence is SQLAlchemy 2 with Alembic

`docs/ARCHITECTURE.md` names FastAPI and Postgres and leaves the data layer open. SQLAlchemy with Alembic is the common pairing and gives a migrations check for the gate. There is no admin screen.

## 2026-12-23: The contract is written first

`server/openapi.yaml` is authored by hand and the FastAPI app is checked against it, instead of generating the schema from code. Three clients (app, MCP tools, tests) are built in parallel against the contract before the server exists.
