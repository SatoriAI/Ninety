# API

What `server/openapi.yaml` cannot say in a schema: how the operations fit together. The contract is the source of truth for every shape; this page explains the flows. Where the two disagree, the contract wins.

## The rules the shape follows

- **A plan reaches Hevy through `accept_proposal` and `undo_last_change`, and through nothing else.** Every other operation that changes the program is a `propose_*`: it calculates, stores a proposal and writes nothing. Accepting names a proposal that already exists, so a write can never carry numbers the user has not been shown. Automatic mode is the server calling the same acceptance for the proposal a workout gives.
- **One shape for what a change does.** A proposal, a change in the log and a dry run each carry an `Effect`: the verdict per track, each track before and after, each routine before and after, every weight with its explanation. A screen that can show one can show all three.
- **A client never computes.** Training maxes are derived by the server from what the user typed. Positions, the "furthest behind" standing, the next session, `can_count`, `can_recalculate` and `can_undo` are all answers, not rules for the client to repeat. So are the warnings before an acceptance: `Proposal.first_change` (it cannot be undone), `Proposal.demo` and `RoutineChange.replaces` (a routine in Hevy is written over).
- **Vocabulary is the engine's.** A *track* is one progression (in 5/3/1, one lift); a *session* is one routine. Actions address a track.
- **Preferences travel whole.** `Preferences` is sent and returned complete. A new user starts from the `defaults` of the chosen unit in `list_programs`. A user who changes unit keeps the current preferences and takes only `bar` and `plates` from the defaults of the new unit. There is no partial update and no separate unit field: the unit is the bar's.
- **Every list has one envelope:** `{items, next_cursor}`, read with `cursor` and `limit`. The change log, the proposals and the workouts are sorted by Ninety's own ID, newest first.
- **What any operation can answer** is listed once, at `ErrorCode`: 413 `content_too_large`, 429 `rate_limited` with `Retry-After`, and 503 `hevy_unavailable` where Hevy is read, which is also the answer when Hevy refuses or sends something Ninety cannot read.

## Signing in

The web app and, later, the native builds use the same flow and hold the same thing: a session token sent as `Authorization: Bearer`. There is no cookie today.

1. The client makes a random verifier, keeps it, and sends its SHA-256 digest to `start_sign_in`. The answer is the address of Hevy's consent page, carrying a random, single-use `state`.
2. The browser goes to Hevy. Hevy sends it back to `/api/v1/auth/hevy/callback`, the one redirect URI registered with Hevy. The server exchanges Hevy's code, stores the Hevy tokens, encrypted, with the unfinished sign-in, and redirects to the app's `/sign-in/return` with `#code=`, or with `#error=` and a `SignInError`.
3. The client sends that code and its verifier to `create_session`. Only now is the account created or found, are the Hevy tokens attached to it, and is the session token returned.

Hevy tokens are encrypted from the moment they are stored, which is in the callback, inside the unfinished sign-in. An unfinished sign-in and its tokens are deleted when it expires or when its code is spent on a failed attempt, so a sign-in that is never finished leaves nothing behind.

What the verifier defends against is login CSRF: an attacker finishes Hevy's consent for the attacker's own account and hands the victim the callback address, hoping the victim's browser ends up signed in to the attacker's account. The victim's client holds no verifier for that sign-in, so its `create_session` fails. The verifier does not defend the opposite case: an attacker who starts a sign-in and sends the victim its `authorize_url` holds the verifier, and the code in the victim's address is then the only secret left. That code is why the rest is pinned:

- The code is in the fragment, so it reaches no server and no access log. It works for one attempt, right or wrong, is bound to its sign-in and expires within minutes.
- The return page sends `Referrer-Policy: no-referrer` and replaces its history entry before it does anything else.
- Access logs carry no query for the callback, where Hevy's own code and `state` arrive.
- Because tokens reach an account only at `create_session`, a victim's approval alone gives nobody an account or a session, and what it stored is deleted with the sign-in.

On the web a flow cookie (`HttpOnly`, set by `start_sign_in`, checked in the callback) would close that last case and can be added without a contract change. Hevy's OAuth has no PKCE and takes no scope parameter (read on developers.hevy.com on 23 December 2026), which is why the binding is ours.

A session lasts 30 days from its creation and is never extended. `delete_session` ends one; `delete_all_sessions` ends every one, assistants' tokens included, and is what a user does about a token that may have leaked. A page's scripts can read a bearer token, so `create_session` takes a `delivery` slug: `token` is the only value today, and a value that sets a cookie scripts cannot read can be added for the web later, with a second security scheme beside `SessionToken`, without changing an operation that exists.

An account whose `Session.hevy` is `reconnect_required` signs in again the same way; the account and its program are found by the Hevy user ID. If nobody does, everything is deleted at `Session.deletion_at`, 30 days after access was lost.

## From nothing to a program

`list_programs` gives the choices, and the `weeks` a preview can plan. `preview_program` plans a week from them without an account, and is also the preview the onboarding shows. `propose_program` stores the same input as a proposal; accepting it creates the folder and the routines in Hevy. Until then the account has no program and `read_program` answers 404 `no_program`.

Sending no training maxes makes a **demo program** from sample ones. It is a real program in every respect, including its routines in Hevy, and it alone accepts `simulate_workout`.

## After a workout

Hevy announces a workout, or the user asks with `recalculate`, or a demo account calls `simulate_workout`. All three give a workout record and the same handling:

| The workout | Record | What follows |
| --- | --- | --- |
| moves a track | `proposed` | A proposal. The user accepts or rejects it; in automatic mode the server accepts it, unless a proposal for this workout was rejected before, whoever made it, or its change was undone. |
| moves nothing | `held`, with the reason | Nothing. Where `can_count` is true, `propose_count_anyway` prepares counting it by hand. |
| could not be read | `failed` | `recalculate` tries it again. |

Who a proposal came from is its `origin`, and it decides what the proposal holds:

- A proposal of origin `workout` or `user` **holds its tracks**. There is at most one per track. While it waits, a `propose_*` for the track answers 409 `proposal_pending`, with its ID in `proposal_id`, and a workout for it is held as `awaiting_decision`.
- A proposal of origin `assistant` **holds nothing**. It never stops a workout's proposal from being made or the user from proposing; when either happens for one of its tracks, it becomes `stale`. A new proposal by the assistant for the same track replaces its earlier one the same way. On a track that is held, an assistant's `propose_*` answers 409 `proposal_pending` like anybody's.

A proposal that becomes `stale` decided nothing, so its workout is not left behind: one that was being counted by hand is `held` again with its reason, or `undone` again, and one that had moved a track is judged again. An assistant's proposal to count a workout leaves the workout `held` or `undone`, and countable by the user until it is accepted.

A workout held as `awaiting_decision` waits for the proposal that holds its track. When that proposal is rejected or becomes `stale`, the workout is judged again like a new one. When it is accepted, the workout is judged again too, and what comes of it follows from one rule: accepting a change opens anew every track whose routine the change plans (`docs/RULES-531.md` 8.7), at the time of acceptance and again when the routine is written. A workout that waited on such a track started before that, so it is `stale`: it moves nothing and cannot be counted by hand, and `can_count` is false for it. A workout that waited on a track the change held but did not plan anew is judged like a new one.

Accepting or undoing a change makes `stale` the pending proposals that touch the same tracks. Pending proposals for other tracks are recalculated in the same transaction and stay pending: the same ID, the same origin, a new effect. A proposal calculated from a workout that started between the acceptance of a change and the write of its routine becomes `stale` too, because the write opens the track once more.

`recalculate` without a workout asks Hevy only for workouts started after the program was created, the 10 newest at most, so it never records older history. `dry_run` judges a workout the same way and stores nothing, not even the record. Without a workout it takes the newest in Hevy that Ninety can read. It can also say `paused` or `awaiting_decision`, and for a workout whose change was undone it says what `recalculate` would do.

A workout whose change was undone is judged again only when the user asks. One that was counted by hand can be counted by hand again. For both, its lift counts as opened when it was before that change, as long as the lift stands where it stood then (`docs/RULES-531.md` 8.7).

A proposal that nobody accepts or rejects becomes `stale` 30 days after it was made, whatever its origin, and lets go of its tracks. A workout whose proposal expired this way is queued and judged again, like any workout whose proposal became `stale`.

## Writing to Hevy

`accept_proposal` and `undo_last_change` follow one rule, written in the contract at `RoutineWrite`. Nothing else adds a condition to it.

- **When a change stands.** As soon as Hevy has answered for anything: written the first routine, refused it, or created the folder. A refusal of the first or only routine gives a change with a `failed` routine. A routine that Ninety itself declines to write ends the same way: when Hevy has no single built-in exercise for one of its lifts, or a routine or folder is in a state Ninety will not touch, the change stands with that routine `failed` and `not_written_by_ninety`. Only when, before anything was attempted, Hevy could not be reached or a workout that waits could not be judged is the answer 503 `hevy_unavailable`. The program and the routines are unchanged then, although workouts that waited can have been judged.
- **How a routine ends.** `written`; `pending` when Hevy did not answer, which the server keeps trying for 24 hours at most; or `failed`, with the reason in `failure`.
- **Whose routine it is.** Each routine is owed by the newest change that planned it, named in `ProgramRoutine.change_id`. A newer change for the same routine takes it over, and the older change is no longer retried for it: where it still said `pending`, it ends as `failed` with `taken_over`. A change to another track takes nothing over.
- **How to finish a change.** Send the operation that made it again: `accept_proposal` with the change's `proposal_id`, or `undo_last_change` with the ID in its `undoes`. It answers with the change already made, writes no routine Hevy already holds, and tries every routine that is `failed` or `pending` and still owed by that change. This works whatever has been accepted or undone since for other routines: an undo that failed for bench is still completable after a squat change was accepted.
- **What is gone.** A routine Ninety owns that is gone from Hevy is created again in Ninety's folder; the change says `created`.

So nothing is ever in Hevy that no change records, and no routine is `pending` for ever. A free account at its limit of four routines gets a program whose change shows the routines that fit as `written` and the rest `failed` with `hevy_routine_limit`, also when none fits; after removing a routine in Hevy, accepting the same proposal again creates only the missing ones.

## The change log and undo

Accepting a proposal records a change. `can_undo` is true for one change at most: the newest that is not an undo and has not been undone. `undo_last_change` takes that change's ID, so a click cannot land on a change that arrived in the meantime, and records the undo as a change of its own, of kind `undo`, whose `undoes` names what it reverted. Undoing again walks one step further back. The change that first created the routines cannot be undone, because Hevy has no way to delete a routine.

## Assistants

The MCP tools call these same operations inside the server, with the session of the assistant whose token the MCP endpoint accepted. That session is of kind `assistant`. What the server refuses by that kind:

- `accept_proposal` and `undo_last_change` unless the user has switched `mcp_writes` on: 403 `mcp_writes_off`. It is off for a new account. With it on, an assistant may accept any proposal that exists, whatever its origin, except the first change of the account, and undo the last change, both once a change the user accepted has written to Hevy.
- `accept_proposal` and `undo_last_change` before the user's own first write to Hevy, that is, until a change the user accepted has taken the copy of the routines the user had: 403 `assistant_not_allowed`, also with `mcp_writes` on. The first change can end without having reached Hevy, and then the next one would create the folder and the routines, which nothing takes back.
- `accept_proposal` for the first change of the account (`Proposal.first_change`), always, with the same code: only the user accepts it, in the app, and only the user sends it again to finish it.
- `reject_proposal` for a proposal whose origin is not `assistant`: 403 `assistant_not_allowed`, whether `mcp_writes` is on or off. A workout's proposal and the user's are rejected by the user.
- `update_settings`, `delete_all_sessions`, `recalculate`, `simulate_workout` and `delete_account` always: 403 `assistant_not_allowed`. Each either changes what an assistant may do, removes the account, or can end in a write that no prepared proposal stands behind.

Every `propose_*` is open to an assistant, because none writes to Hevy and an assistant's proposal holds no track.

## Connecting an assistant

The authorization endpoints and the MCP endpoint are served. An assistant gets a token of its own through an OAuth authorization that Ninety itself answers. Signing in with Hevy only says who the user is; a Hevy token is never what an assistant holds. The OAuth endpoints answer in the shapes of their RFCs and are not part of this contract. The consent is in this contract: four operations, all open to a user's session only, so that an assistant can never widen its own access or see another assistant.

1. The assistant sends the browser to Ninety's authorization endpoint. The server checks the request, stores it for 10 minutes and sends the browser to the app's `/connect` with a random handle in the fragment. There is no cookie, so only the app knows who the user is; it signs the user in first when it has to.
2. `look_up_assistant_request` gives the consent screen what it shows: the name the assistant gives itself, the host it identifies itself from, the host the answer goes to and the whole address with its port, whether that is a program on the user's own device, and the scopes. The name is the one text on that screen Ninety did not write, which is why the hosts are always beside it.
3. `decide_assistant_request` approves or refuses and answers with `redirect_to`, the address to send the browser to. The server builds it; the client adds nothing. A handle is decided once, and until then it has no owner: it is the secret, and any signed-in user who holds it can read and decide the request. Consent is asked on every authorization, also for an assistant approved before, because an assistant that holds no secret can be imitated.
4. The assistant exchanges the code in that address for its token, with the verifier only it holds. The code works for one attempt, right or wrong, within 60 seconds. Only then is the assistant connected.

The OAuth endpoints, as served. All addresses are under `PUBLIC_URL`, which is also the issuer.

| Endpoint | Sent | Answer |
| --- | --- | --- |
| `GET /.well-known/oauth-authorization-server` | nothing | The metadata: `issuer`, `authorization_endpoint`, `token_endpoint`, `response_types_supported` (`code`), `grant_types_supported` (`authorization_code`), `code_challenge_methods_supported` (`S256`), `token_endpoint_auth_methods_supported` (`none`), `scopes_supported` (`ninety:read`, `ninety:propose`), `client_id_metadata_document_supported` and `authorization_response_iss_parameter_supported`, both true. |
| `GET /oauth/authorize` | `response_type=code`, `client_id`, `redirect_uri`, `code_challenge`, `code_challenge_method=S256`; optional `state`, `scope`, `resource` | 303 to `/connect#request=<handle>`, or a refusal as below. |
| `POST /oauth/token` | a form: `grant_type=authorization_code`, `code`, `code_verifier`, `client_id`, `redirect_uri`; optional `resource` | `access_token`, `token_type` (`Bearer`), `expires_in` in seconds, `scope`, with `Cache-Control: no-store` and `Pragma: no-cache`, as every answer of this endpoint has. Refusals are JSON with `error` and `error_description`: 400 `invalid_grant`, `invalid_request`, `invalid_target`, `unsupported_grant_type`. |

- **The client** is identified by a Client ID Metadata Document: `client_id` is the `https` address, on the default port, with a path that is not `/` and has no dot segment, of a JSON document with that same `client_id`, a `client_name` of at most 60 characters on one line, and `redirect_uris`. Only documents on the hosts the deployment lists are read. There is no registration and no client secret.
- **The redirect address** must equal one of the document's `redirect_uris` character for character. For a loopback address (`127.0.0.1`, `[::1]`, `localhost`) any port is accepted, and the answer goes to the port the request named.
- **Scopes and resource.** Without `scope` the request is for `ninety:read`. A scope that does not exist, or `ninety:write`, is dropped beside one that can be granted; with none left the request is `invalid_scope`. The one resource is `PUBLIC_URL/mcp`; without `resource` it is that, and any other is `invalid_target`.
- **A refusal of the authorization request** is a 400 page in plain text while the client or its redirect address is not known to be valid. After that it is a 303 to the redirect address with `error` (`unsupported_response_type`, `invalid_request`, `invalid_scope`, `invalid_target`), `error_description`, the `state` that was sent and `iss`. Every answer sent to a redirect address carries `iss`, the user's refusal (`access_denied`) included. A `state` is at most 512 visible ASCII characters; one that is not is refused with `invalid_request`, and no answer sends it back, whatever else the request has wrong.
- **A parameter is sent once.** One without a value counts as not sent, and one OAuth does not define is ignored.
- **The code** is spent by the first exchange that presents it with all its parameters, right or wrong.
- **Limits.** Each endpoint has the rate limit of the sign-in operations and answers 429 with `Retry-After`; the token endpoint says it as `temporarily_unavailable`. A body over 8 KiB is 413.
- **From a browser.** The metadata and the token endpoint can be read by a script of any origin (`Access-Control-Allow-Origin: *`); the authorization endpoint cannot.

The MCP endpoint, as served. `POST /mcp` speaks Streamable HTTP with one JSON answer per request and no session. `GET /.well-known/oauth-protected-resource/mcp` says where its authorization server is. Without a valid token of Ninety for this resource the answer is 401 with `WWW-Authenticate: Bearer`, which names that metadata and the scope to ask for; a tool whose scope the token lacks answers 403 `insufficient_scope` with every scope it needs.

A tool is an operation of this contract, takes its parameters and answers its schema:

| Tool | Operation | Scope |
| --- | --- | --- |
| `get_program` | `read_program` | `ninety:read` |
| `preview_next_session` | `read_program`: the one of its `routines` that `next_session` names | `ninety:read` |
| `explain_weight` | `read_program`: one of the `sets` of that routine, by `track` and place | `ninety:read` |
| `propose_training_max` | the same name | `ninety:read ninety:propose` |
| `list_changes`, `read_change`, `list_proposals`, `read_proposal`, `list_workouts`, `read_workout`, `read_settings` | the same name | `ninety:read` |

`limit` is 5 for changes and proposals when it is absent, since each holds whole routines, and 20 for workouts. What the operation refuses is a tool error whose text is `Error executing tool <name>: `, then the operation's code, then the sentence, such as `Error executing tool get_program: no_program: There is no program yet.` After `invalid_request` come the fields that are refused, and after `proposal_pending` the ID of the proposal that waits. A tool that does not exist is a protocol error.

Sending `propose_training_max` twice makes two proposals: the second makes the first `stale`, as an assistant's next proposal for a track always does. No tool accepts, rejects or undoes anything.

Of the stale proposals of an account's assistants the 20 newest are kept: storing the next proposal of an assistant deletes the older ones, whose IDs are then `not_found`. Nothing else is deleted this way: no proposal of the user's or of a workout, and none that is pending, applied or rejected.

`list_assistants` is the record of what the user approved and `delete_assistant` ends one. `delete_all_sessions` ends them all, with every approval whose code was not exchanged yet, and `delete_account` removes them with everything else. Access lasts 30 days from the approval and is never extended; after it the assistant asks again.

An assistant's token is bound to the MCP endpoint: sent to an operation of this contract it is not accepted and answers 401, as a user's session token does at the MCP endpoint. The operations are reached for an assistant only by the MCP tools, inside the server, with the assistant's session; the 403 answers in "Assistants" above, and the 403 `assistant_not_allowed` of the four operations here, are what that session gets.

What an approval allows is its `AssistantScope`. `ninety:read` and `ninety:propose` are granted from the start, since preparing a proposal writes nothing to Hevy. `ninety:write` is named and granted to nobody yet. `scopes` names every scope that is asked for or was allowed; a broader one does not stand for the narrower in the list. A scope is the user's answer for one assistant and `mcp_writes` the account's switch. A write needs both, and they do not promise it: an assistant also accepts and undoes nothing before the user's own first write to Hevy.

## Leaving

`delete_account` disconnects Hevy and deletes everything stored about the user; the two are one operation because Ninety has nothing to keep without Hevy. Routines already written stay in Hevy. Sending it again answers 401, which a client treats as done.
