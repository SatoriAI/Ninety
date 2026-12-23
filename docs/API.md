# API

What `server/openapi.yaml` cannot say in a schema: how the operations fit together. The contract is the source of truth for every shape; this page explains the flows. Where the two disagree, the contract wins.

## The rules the shape follows

- **A plan reaches Hevy through `accept_proposal` and `undo_last_change`, and through nothing else.** Every other operation that changes the program is a `propose_*`: it calculates, stores a proposal and writes nothing. Accepting names a proposal that already exists, so a write can never carry numbers the user has not been shown. Automatic mode is the server calling the same acceptance for the proposal a workout gives.
- **One shape for what a change does.** A proposal, a change in the log and a dry run each carry an `Effect`: the verdict per track, each track before and after, each routine before and after, every weight with its explanation. A screen that can show one can show all three.
- **A client never computes.** Training maxes are derived by the server from what the user typed. Positions, the "furthest behind" standing, the next session, `can_count`, `can_recalculate` and `can_undo` are all answers, not rules for the client to repeat.
- **Vocabulary is the engine's.** A *track* is one progression (in 5/3/1, one lift); a *session* is one routine. Actions address a track.
- **Preferences travel whole.** `Preferences` is sent and returned complete, starting from the `defaults` of the chosen unit in `list_programs`. There is no partial update and no separate unit field: the unit is the bar's.
- **Every list has one envelope:** `{items, next_cursor}`, read with `cursor` and `limit`.

## Signing in

The web app and, later, the native builds use the same flow and hold the same thing: a session token sent as `Authorization: Bearer`. There is no cookie.

1. The client makes a random verifier, keeps it, and sends its SHA-256 digest to `start_sign_in`. The answer is the address of Hevy's consent page.
2. The browser goes to Hevy. Hevy sends it back to `/api/v1/auth/hevy/callback`, the one redirect URI registered with Hevy. The server exchanges Hevy's code, encrypts and stores the Hevy tokens, and redirects to the app's `/sign-in/return` with `?code=`, or with `?error=` and a `SignInError`.
3. The client sends that code and its verifier to `create_session` and receives the session token.

The code in the address works once, expires within minutes and is useless without the verifier, so nothing of value is ever in a URL, a log or the browser history. The verifier also ties the sign-in to the client that began it: a callback address handed to somebody else signs nobody in. Hevy's OAuth has no PKCE and takes no scope parameter (read on developers.hevy.com on 23 December 2026), which is why the binding is ours.

An account whose `Session.hevy` is `reconnect_required` signs in again the same way; the account and its program are found by the Hevy user ID.

## From nothing to a program

`list_programs` gives the choices. `preview_program` plans a week from them without an account, and is also the preview the onboarding shows. `propose_program` stores the same input as a proposal; accepting it creates the folder and the routines in Hevy. Until then the account has no program and `read_program` answers 404 `no_program`.

Sending no training maxes makes a **demo program** from sample ones. It is a real program in every respect, including its routines in Hevy, and it alone accepts `simulate_workout`.

## After a workout

Hevy announces a workout, or the user asks with `recalculate`, or a demo account calls `simulate_workout`. All three give a workout record and the same handling:

| The workout | Record | What follows |
| --- | --- | --- |
| moves a track | `proposed` | A proposal. The user accepts or rejects it; in automatic mode the server accepts it. |
| moves nothing | `held`, with the reason | Nothing. Where `can_count` is true, `propose_count_anyway` prepares counting it by hand. |
| could not be read | `failed` | `recalculate` tries it again. |

A track with a pending proposal is closed: a new `propose_*` for it answers 409 `proposal_pending`, and a workout for it is held as `awaiting_decision`. A proposal becomes `stale` when the program moves under it anyway, which an undo can do.

`dry_run` judges a workout the same way and stores nothing, not even the record.

## The change log and undo

Accepting a proposal records a change. `can_undo` is true for one change at most: the newest that is not an undo and has not been undone. `undo_last_change` takes that change's ID, so a click cannot land on a change that arrived in the meantime, and records the undo as a change of its own. Undoing again walks one step further back. The change that first created the routines cannot be undone, because Hevy has no way to delete a routine.

A routine is `pending` between the acceptance and the moment Hevy holds it. That happens when Hevy stops answering part-way through a write; the server finishes the write, and `read_program` shows which routines are still owed.

## Assistants

The MCP tools call these same operations with a token of their own kind. What the server refuses by that kind:

- `accept_proposal` and `undo_last_change` when the user has switched `mcp_writes` off: 403 `mcp_writes_off`.
- `update_settings`, `recalculate`, `simulate_workout`, `disconnect_hevy` and `delete_account` always: 403 `assistant_not_allowed`. Each either changes what an assistant may do, removes the account, or can end in a write that no prepared proposal stands behind.

Every `propose_*` is open to an assistant, because none writes to Hevy.

## Leaving

`disconnect_hevy` and `delete_account` run the same removal of everything stored about the user. Both exist because the user can arrive at either wish, and the privacy page promises both. Routines already written stay in Hevy.
