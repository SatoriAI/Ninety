# MCP server for Ninety: design, read phase first

Status: proposal, 25 December 2026. Nothing here is built.

## 0. What this was checked against

Read on 2026-12-25 from the GitHub repositories and PyPI. Anything not in this section or marked "verified" is a design choice.

**Specification.** `modelcontextprotocol/modelcontextprotocol`, `docs/specification/`. Dated revisions: 2024-11-05, 2025-03-26, 2025-06-18, 2025-11-25, 2026-07-28, plus `draft`. This design targets **2026-07-28**.

Changes in 2026-07-28 (from its changelog):

| Area | Change |
| --- | --- |
| Transport | Protocol sessions and `Mcp-Session-Id` are removed. |
| Transport | The `initialize` handshake is removed; every request carries its version and client capabilities in `_meta`. |
| Transport | `server/discover` is a MUST for servers. |
| Transport | The GET stream is replaced by `subscriptions/listen`; stream resumption (`Last-Event-ID`) is removed. |
| Transport | `MCP-Protocol-Version`, `Mcp-Method` and `Mcp-Name` headers are required and must equal the body, else 400 with error `-32020`. |
| Transport | Server-to-client requests are replaced by results of type `input_required`; `ping` is removed. |
| Transport | List results carry `ttlMs` and `cacheScope`; `tools/list` must not vary per connection. |
| Authorization | Dynamic Client Registration (RFC 7591) is deprecated in favour of Client ID Metadata Documents. |
| Authorization | Authorization servers SHOULD send `iss` in authorization responses (RFC 9207); clients MUST check it when present. |
| Authorization | Clients MUST key stored client credentials by issuer. |

Changes in 2025-11-25:

| Area | Change |
| --- | --- |
| Authorization | OpenID Connect Discovery is accepted for authorization server metadata. |
| Authorization | Client ID Metadata Documents are added as the recommended registration. |
| Authorization | Incremental scope consent through `WWW-Authenticate`. |
| Authorization | `WWW-Authenticate` becomes optional for protected resource metadata, with a well-known fallback. |
| Transport | 403 for an invalid `Origin` is made explicit. |
| Transport | Servers may close SSE streams for polling (removed again in 2026-07-28). |

**SDK.** `mcp` 2.4.1 on PyPI, uploaded 2026-12-23, Python 3.11 or later. Read at tag `v2.4.1`:

- `MCPServer.streamable_http_app()` returns a Starlette app with the endpoint at `/mcp`. Mounting in FastAPI is documented; the host app must enter `mcp.session_manager.run()` in its lifespan.
- The app rejects every request with 421 until `transport_security=` lists the served host.
- One app serves 2026-07-28 and the handshake revisions at once, routed by the `MCP-Protocol-Version` header. This cannot be switched off. `stateless_http=True` removes sessions from the older leg only; the 2026-07-28 leg has none.
- `json_response=True` answers with one JSON body instead of a stream.
- The resource-server half is built in: a `TokenVerifier` protocol with one async method, `AuthSettings`, the RFC 9728 metadata route at `/.well-known/oauth-protected-resource/mcp`, the 401 challenge with `resource_metadata`, a 403 for a missing required scope, and `validate_token_resource`.
- An embedded authorization server exists (`auth_server_provider=`). The SDK's own documentation says new servers should not use it, and its metadata builder advertises neither Client ID Metadata Documents nor `iss`.
- A plain `def` tool runs through `anyio.to_thread.run_sync`. `ToolError` gives the model a message; `MCPError` fails the request.
- `Client(server_object)` connects in memory and skips HTTP, authorization included. `Client(url, auth=...)` connects over HTTP.

**Not verified.** Which revision and registration method Claude and ChatGPT use. The RFCs and the OAuth 2.1 and metadata-document drafts themselves; only the specification's statements about them were read. Whether the conformance tool can send a bearer token. What `Host` header Railway's proxy passes on.

## 1. Transport and mounting

**Decision.** Streamable HTTP at `/mcp`, in the existing FastAPI process, with no state between requests.

- `streamable_http_app(json_response=True, stateless_http=True, transport_security=...)`, change notifications turned off (the SDK documents the switch; a `subscriptions/listen` request then answers "method not found").
- `allowed_hosts` is the host of `PUBLIC_URL`. `allowed_origins` is empty: no browser client is supported, and a request with any `Origin` gets 403, which meets the specification's Origin rule.
- The server's name is the constant `Ninety`, the same in every process.

**Why not mount it.** The SDK documents `app.mount("/", ...)`. A mount at `/` matches every path and would replace the web app, which is `app.router.default`. A mount at `/mcp` moves the metadata route to the wrong address. Instead two Starlette `Route`s are added to the FastAPI router, each pointing at the SDK's app as an ASGI endpoint: `/mcp` and `/.well-known/oauth-protected-resource/mcp`. The SDK builds its own routes the same way. The path is not rewritten, so the SDK's router matches it again. No redirect is issued, so `--no-proxy-headers` stays.

**Lifespan.** `create_app` gains a lifespan that enters `mcp.session_manager.run()`. This is the server entry point, a shared file; the brief of that pull request must allow it.

**Admission.** The rule is unchanged: a place before a thread that can wait for a connection. The SDK's token check runs before any tool and needs the database, so admission cannot start inside the tool. A small ASGI wrapper around the `/mcp` route does this, in order:

1. A request with no `Authorization` header goes straight to the SDK, which answers 401 without the database.
2. Read the body, at most 64 KiB, else 413. The admission's disconnect watcher consumes `receive`, so the body has to be read first, as the webhook's dependency does.
3. `Admission.admit` on the `transactions` lane, with a `Request` that carries the app's settings. Waiting ends after 4 seconds with 429 and `Retry-After`, before the SDK sees anything.
4. Call the SDK's app with the body replayed. The token verifier and the tool each run their database work in one thread and one short transaction, one after the other, inside the one place.
5. Give the place back when the response starts, so a slow reader does not keep it.

The verifier leaves the account ID in `request.state.account_id`. So an account counts as one client across the app and its assistants, an unknown token counts by address, and requests without a token never reach the database. Read tools never call Hevy, so only the `transactions` lane is used.

**Rate limits.** `/mcp` has what the REST API has for signed-in requests: the lanes, and five places per account. The per-address `RateLimit` covers the OAuth endpoints, which need no session. Known limit: an assistant in a loop competes with the user's own app for the account's five places.

**What a deployment adds.** No service, no secret, no domain. One setting, `MCP_CLIENT_HOSTS`. One new kind of outbound request: fetching client metadata documents from those hosts. One thing to check on the first deploy: if the proxy rewrites `Host`, every request is 421, and the fix is `validate_host=False`.

**Rejected.**
- A separate process: a second connection pool and a second admission for the same accounts, and a second deployment, for no isolation that matters at this size.
- Sessions on the older leg: they live in one process's memory and need sticky routing; no read tool calls back to the client.
- SSE responses: nothing streams, and one JSON body is simpler behind a proxy.
- Admission inside each tool only: the token check would use the database without a place.

## 2. Authorization

### 2.1 What the specification requires (verified, 2026-07-28)

| Of | Requirement |
| --- | --- |
| MCP server | Is an OAuth 2.1 resource server. MUST serve Protected Resource Metadata (RFC 9728) with at least one `authorization_servers` entry, and point to it from a 401 `WWW-Authenticate` or serve it at the well-known address. |
| MCP server | MUST validate that a token was issued for it (RFC 8707). MUST answer 401 for an invalid or expired token. MUST NOT accept or pass on any other token. SHOULD name required scopes in the challenge; 403 `insufficient_scope` for a token that lacks one. |
| Authorization server | MUST implement OAuth 2.1 for public and confidential clients. MUST publish metadata (RFC 8414, or OpenID Connect Discovery). All endpoints over HTTPS. |
| Authorization server | SHOULD support Client ID Metadata Documents. MAY support Dynamic Client Registration (deprecated). |
| Authorization server | MUST match redirect URIs exactly against registered values; redirect URIs MUST be HTTPS or localhost. |
| Authorization server | SHOULD send `iss` (RFC 9207), and if it does MUST advertise `authorization_response_iss_parameter_supported`. |
| Authorization server | SHOULD issue short-lived access tokens. MUST rotate refresh tokens for public clients, if it issues them. |
| Authorization server | For metadata documents: MUST check the document's `client_id` equals its URL, MUST check the redirect URI against the document, MUST show the redirect URI's hostname, SHOULD warn for localhost-only redirect URIs, SHOULD consider SSRF, MAY apply a domain trust policy. |
| Client | MUST use PKCE with S256 and MUST refuse a server whose metadata lacks `code_challenge_methods_supported`. MUST send `resource` in the authorization and the token request. |
| Proxy servers | The security page's confused-deputy rules apply to a server that sends users to a third-party authorization server with one static client ID. Ninety does exactly that with Hevy. They require consent per client, shown by the server itself, naming the client, the scopes and the redirect URI, protected against CSRF and framing. |

### 2.2 Decision: Ninety is its own authorization server

Ninety issues the token; signing in with Hevy only establishes who the user is.

- **Hevy as the authorization server**: impossible. Its OAuth has no PKCE and one registered redirect URI, and its tokens must not leave the backend.
- **A hosted identity provider**: a new vendor holding user identities, which would still have to delegate to Hevy.
- **The SDK's embedded authorization server**: discouraged by the SDK, lacks metadata documents and `iss`, and its handlers sit outside Ninety's admission, error and contract rules.

**Where the user is known.** Ninety has no cookie. The user's session is a bearer token held by the web app's scripts, so the authorization endpoint cannot know the user. It validates the request, stores it, and sends the browser to the web app's `/connect` page. The app requires a signed-in user (signing in with Hevy first if needed), shows the consent screen, and approves through the REST API with the user's token. The server then answers with the address to send the browser to.

**Registration.** Client ID Metadata Documents only, and only from hosts listed in `MCP_CLIENT_HOSTS`. No client table: a document is fetched when needed and cached in memory for a few minutes. No registration endpoint. Rejected for now: Dynamic Client Registration, which is deprecated, needs a table of clients anybody can fill, and widens the consent-phishing surface. If a required assistant cannot use metadata documents, see open question 3.

**Token.** The access token is a Ninety session of kind `assistant`: 256 random bits, only its digest stored, valid 30 days from approval and never extended. There is no refresh token in the read phase. After 30 days the client gets 401 and runs the flow again. Rejected for now: a one-hour token with a rotating refresh token. It is what "short-lived" suggests, but it adds a grant type, rotation and reuse detection, and the token is revocable at any moment. The grant table below takes a refresh digest later without reshaping.

**Audience.** One resource: `{PUBLIC_URL}/mcp`. Every token this server issues is bound to it. `sessions.grant_id` marks the binding:

- `/mcp` accepts only a session with `kind = 'assistant'` and a grant whose resource is `/mcp`. A user's session or a Hevy token gets 401.
- The REST API's `find_session` accepts only sessions without a grant. An `/mcp` token gets 401 at `/api/v1`.

**Scopes.** A broader scope includes the narrower ones.

| Scope | Opens | Phase |
| --- | --- | --- |
| `ninety:read` | the read tools | read |
| `ninety:propose` | preparing proposals; rejecting the assistant's own | write |
| `ninety:write` | accepting and undoing, and only while `mcp_writes` is on | write |

In the read phase only `ninety:read` is advertised and granted. A request with no `scope` gets `ninety:read`. A request whose scopes include none that exist is `invalid_scope`. The scope says what the user allowed this assistant; `mcp_writes` stays the account's switch, asked by the domain as today. Both must allow a write.

**Consent.** Shown on every authorization, never skipped for a client approved before, because a public client can be imitated. The screen shows:

- the client's name from its document, as plain text, at most 60 characters;
- the host of the `client_id` and the host of the redirect URI, always;
- a warning when the redirect URI is a loopback address;
- what the scope allows, in a sentence;
- that the data goes to that assistant's provider.

The record of consent is the grant row. Settings list the grants ("Connected assistants") with a way to end each.

**Revocation.**

| Act | Effect |
| --- | --- |
| End one assistant (`delete_assistant`, user only) | Deletes the grant; its session goes by cascade. |
| Sign out everywhere (`delete_all_sessions`) | `end_all_sessions` also deletes the account's grants and its approved, unredeemed authorizations. |
| Delete the account | Every new table references `accounts` with `ON DELETE CASCADE`. |
| Expiry | The daily clean-up deletes expired grants and requests. |

No RFC 7009 revocation endpoint in the read phase: a client that wants to disconnect drops its token, and the user has the list.

### 2.3 Endpoints

OAuth endpoints answer in the shapes of their RFCs, not in Ninety's error body, and are served with `include_in_schema=False`. The consent operations are ordinary REST operations and go into `server/openapi.yaml` first.

| Endpoint | Input | Output |
| --- | --- | --- |
| `GET /.well-known/oauth-protected-resource/mcp` (SDK) | none | `resource` = `{PUBLIC_URL}/mcp`, `authorization_servers` = [`{PUBLIC_URL}`], `scopes_supported`, `bearer_methods_supported` = [`header`] |
| `GET /.well-known/oauth-authorization-server` | none | `issuer` = `{PUBLIC_URL}`, the two endpoints below, `response_types_supported` = [`code`], `grant_types_supported` = [`authorization_code`], `code_challenge_methods_supported` = [`S256`], `token_endpoint_auth_methods_supported` = [`none`], `scopes_supported`, `client_id_metadata_document_supported` = true, `authorization_response_iss_parameter_supported` = true |
| `GET /oauth/authorize` | `response_type`, `client_id`, `redirect_uri`, `code_challenge`, `code_challenge_method`, `state`, `scope`, `resource` | 303 to `{PUBLIC_URL}/connect#request=<handle>`, or an error as below |
| `POST /api/v1/assistant-requests/lookup` (user) | `{request}` | client name, client host, redirect host, loopback flag, scopes, expiry; 404 when unknown or expired |
| `POST /api/v1/assistant-requests/decision` (user) | `{request, approve}` | `{redirect_to}`: the redirect URI with `code`, `state`, `iss`, or with `error=access_denied`, `state`, `iss` |
| `POST /oauth/token` | form: `grant_type=authorization_code`, `code`, `code_verifier`, `client_id`, `redirect_uri`, `resource` | `access_token`, `token_type` = `Bearer`, `expires_in`, `scope`; `Cache-Control: no-store`. Errors: `invalid_grant`, `invalid_request`, `invalid_target`, `unsupported_grant_type` |
| `GET /api/v1/assistants`, `DELETE /api/v1/assistants/{id}` (user) | none | the grants: ID, client name, client host, scopes, since, until |
| `POST /mcp` | bearer token, JSON-RPC | 401 with `resource_metadata` and `scope`; 403 `insufficient_scope`; else the answer |

**The authorization request, in order.**

1. `client_id` is an `https` URL with a path, at most 512 characters, on a listed host. The document is fetched and checked (below). Failure: a 400 page, no redirect.
2. `redirect_uri` is present and equals one of the document's `redirect_uris` as a string. It is `https`, or `http` on a loopback address. For a loopback address the port is ignored. Failure: a 400 page, no redirect.
3. From here an error goes to the redirect URI with `error`, `state` and `iss`: `response_type` is not `code`; no challenge or a method other than `S256`; `invalid_scope`; a `resource` other than `/mcp` (`invalid_target`). An absent `resource` means `/mcp`, since no other exists.
4. The request is stored with a random handle, valid 10 minutes, and the browser is sent to `/connect` with the handle in the fragment, `Cache-Control: no-store`, `Referrer-Policy: no-referrer`.

The loopback port rule exists because the SDK's own client publishes `http://127.0.0.1/cimd/callback` with no port and listens on one chosen at run time. That OAuth 2.1 permits this exception was not read at the source; the implementer confirms it.

**Fetching a client document.** `https` only, listed hosts only, no redirects followed, 3-second timeout, at most 16 KiB, at most one fetch per `client_id` per cache period. The answer must be a JSON object whose `client_id` equals the URL exactly, with `client_name` and `redirect_uris`. `logo_uri` and `client_uri` are never fetched or shown. The fetch is `async` and holds no thread and no connection; the request takes its place only afterwards, to store the row.

**The decision.** Open to a user's session only. It works once: the handle is erased. Approval stores the account and a code valid 60 seconds. Denial deletes the row.

**The token request.** The code is found by its digest and deleted in the same statement, whether the rest is right or wrong. Then: not expired; `S256(code_verifier)` equals the challenge; `client_id` and `redirect_uri` equal the stored ones; `resource` is absent or `/mcp`. On success the grant and its session are created in the same transaction. Revoking a grant when its code is presented a second time is an OAuth recommendation that is left out: the code is gone after one attempt and useless without the verifier.

### 2.4 Threats and the check that answers each

| Threat | Check |
| --- | --- |
| Token passthrough | Tools receive an account ID, never a token. Hevy is reached only through the domain's `HevyDoor`. `/mcp` accepts only grant-bound assistant sessions. |
| A token used at the wrong place | `grant_id` separates `/mcp` tokens from REST sessions in both directions; `invalid_target` for any other `resource`. |
| Confused deputy through Hevy's remembered consent | Ninety's own consent screen is always shown, per client and per request. A sign-in with Hevy returns to the web app, never to a client's redirect URI. No code exists before the approving POST. |
| CSRF on consent | Approval is a POST carrying the user's bearer token from script. There is no cookie for a foreign page to ride on. |
| Clickjacking on consent | The web app is served with `Content-Security-Policy: frame-ancestors 'none'` and `X-Frame-Options: DENY`. |
| Open redirect | Exact match of `redirect_uri` against the fetched document. Until client and redirect URI are both valid, errors are shown and not redirected. `redirect_to` is built by the server only. |
| Mix-up | One issuer. `iss` in every authorization response, success or error, and advertised. The issuer string is identical in the resource metadata, the server metadata and `iss`. |
| Code interception or injection | PKCE with S256 is required. The code is single-use, lives 60 seconds, and is bound to client, redirect URI and resource. |
| An attacker's code put into a victim's client | The victim's client holds no matching verifier. |
| A link that makes a signed-in user approve an attacker's client | Not preventable by protocol. The allowlist of client hosts, the hosts shown on the screen, the loopback warning and consent on every request are the defence. |
| Somebody else's handle | A handle alone does nothing: lookup and decision need a user's session. It is random, single-use, expires, and travels in a fragment and in request bodies, not in a path. |
| A malicious client document | Listed hosts only; size, time and redirect limits; `client_id` must equal the URL; the name is bounded plain text shown beside the host. |
| SSRF through the fetch | The allowlist. If it is ever opened, private, loopback and link-local addresses are refused after resolution. |
| An assistant widening its own access | Lookup, decision, list and delete refuse a session of kind `assistant`. Scopes come only from a decision by the user. |
| A leaked token | Revocable per assistant and all at once; 30 days at most; read-only until the write phase. |
| Secrets in logs | Never logged: tokens, codes, handles, verifiers, `state`, redirect URIs with their query. Logged: account ID, grant ID, client host, outcome. |

### 2.5 What is stored (migration 0012)

| Table | One row per | Columns |
| --- | --- | --- |
| `assistant_requests` | authorization that is not finished | `id`, `handle_digest` (unique; null once decided), `client_id`, `client_name`, `redirect_uri`, `state`, `code_challenge`, `scopes`, `resource`, `expires_at`, `account_id` (null until approved; cascade), `code_digest` (unique; null until approved). A check keeps handle and code from coexisting, as in `sign_ins`. |
| `assistant_grants` | assistant a user connected | `id`, `account_id` (cascade, indexed), `client_id`, `client_name`, `scopes`, `resource`, `created_at`, `expires_at` |
| `sessions` | (existing) | new `grant_id`, null or a grant, `ON DELETE CASCADE`; a check allows it only for `kind = 'assistant'` |

Nothing about the client beyond its ID and the name that was shown. No client secret exists. A request that is never finished is deleted on expiry. The test that lists every table from the database fails until the test account has a row in each new table and that row goes with the account.

## 3. Tools of the read phase

**Decision: tools only, no resources.** One surface to secure and test. The data is per account and changes with every workout. Assistants call tools on their own, while resources are attached by the host application. Rejected: resources such as `ninety://program`, a second surface with its own listing and reading rules for the same data.

Every tool is the REST operation of the same name. It calls that operation's route function, which is a plain function, with the caller's session row and a database session. Input types and output types are the contract's schema classes, so the output schema is the contract's shape.

| Tool | Input | Calls (in `server/api/routes/`) | Output |
| --- | --- | --- | --- |
| `read_program` | none | `program.read_program(current, session)` | `Program` |
| `read_settings` | none | `settings.read_settings(current, session)` | `Settings` |
| `read_session` | none | `session.read_session(current, rows, session)` | `Session` |
| `list_proposals` | `status?`, `cursor?`, `limit` | `proposals.list_proposals(...)` | `ProposalPage` |
| `read_proposal` | `proposal_id` | `proposals.current_proposal(...)`, then `proposals.read_proposal(...)` | `Proposal` |
| `list_workouts` | `status?`, `cursor?`, `limit` | `workouts.list_workouts(...)` | `WorkoutPage` |
| `read_workout` | `workout_id` | `workouts.read_workout(...)` | `Workout` |
| `list_changes` | `cursor?`, `limit` | `changes.list_changes(...)` | `ChangePage` |
| `read_change` | `change_id` | `changes.read_change(...)` | `Change` |

- **No tool computes.** `preview_next_session` and `explain_weight` from `docs/ARCHITECTURE.md` are dropped: `read_program` already names `next_session` and returns every weight with its explanation. A tool that picked one out would be the first logic in this layer.
- **One helper** runs every tool: in a thread, open one transaction, load the session row by the ID the verifier put in the access token, call the route function, return the model. There is no other code path to the database.
- **Row scoping** is the route functions' own: the account comes from the token, never from an argument. Somebody else's ID is "not found".
- **Pagination** is the REST envelope unchanged: `{items, next_cursor}`, read with `cursor` and `limit`. The bound of 1 to 100 becomes one shared annotated type used by the routes' `Query` and the tools, so the guard exists once. The tools' default `limit` is 5 for proposals and changes, whose items are large, and 20 for workouts.
- **The tool list is the same for every token**, in a fixed order, as 2026-07-28 requires. A scope is enforced when a tool is called, never by hiding it.
- **Annotations:** read-only, not destructive, idempotent, closed world. The reads call `mark_stale`, as the REST reads do, which can end a proposal inside Ninety. Nothing reaches Hevy.
- **Rejected:** copying the route bodies into `server/mcp/` (two serializations to keep equal), and calling the REST API over HTTP in-process (the `/mcp` token is refused there by design).

**Errors.**

| From the route function | Becomes |
| --- | --- |
| 404 (`not_found`, `no_program`), 409 with a code, 422 `invalid_request` | `ToolError` with the code and the contract's sentence: the model can correct itself |
| The session or the account ended during the request | `MCPError`; the next request gets HTTP 401 from the verifier |
| 429 from admission | HTTP 429 with `Retry-After`, from the wrapper, before the SDK |
| 503 `hevy_unavailable` (write phase) | `ToolError`: try later |
| Anything unexpected | The SDK's neutral "error executing tool"; the traceback is logged without row values, as today |

**What an assistant never sees.** Other accounts. Any token, code or digest. Hevy's user ID, routine, folder, exercise and workout IDs: the contract exposes Ninety's own IDs only. Client addresses. Other assistants' grants. No tool returns `NewSession`, and no tool starts a sign-in.

## 4. Prompt injection and data

**What is true today.** The read operations return no text typed in Hevy. Names of tracks, sessions and routines come from Ninety's catalogue. The `note` of an exercise is the calculation the engine wrote. Workouts carry IDs, times, statuses and verdicts. Titles and notes that a user edited in Hevy are kept in change records for undo and are not in any response schema. So every string in a tool result is a slug, a number, a time, an ID or text Ninety generated.

**What the server does.**

- Keeps it so, with a test: an account whose Hevy stand-in holds a routine title and a pinned note containing a marker sentence; the marker must appear in no tool result.
- If the contract ever returns Hevy text, it goes in a field whose name says so (`hevy_...`), with a length bound and control characters removed, and is never joined into a sentence. The tool description then says such fields are the user's text and are data.
- Tool descriptions, error sentences and field names are fixed strings. No tool result contains an instruction to the model.
- No tool of either phase stores free text from an assistant, so nothing an assistant writes is later shown in the app as if Ninety said it.
- The client name on the consent screen is the one outside text shown to a person: bounded, plain, beside the host.

**What it cannot do.**

- Make a model treat data as data. Marking is a convention.
- Control what the host does with a result, or what another server's tool in the same conversation does with it.
- See the conversation. An assistant can be talked into proposing something by text from elsewhere.

That is why the limit is on the server: a write needs a prepared proposal, the scope, and either `mcp_writes` or the user's own acceptance in the app, where the numbers shown are the engine's and not the assistant's words.

## 5. The write phase, in outline

- **`ninety:propose`:** `propose_training_max`, `propose_preferences`, `propose_skip`, `propose_count_anyway`, `propose_program`, `reject_proposal`, and the reads they need: `list_programs`, `preview_program`, `dry_run`. Each calls the route function of the same operation with a session of kind `assistant`. The domain then gives the proposal origin `assistant`: it holds no track, a newer one replaces it, and a workout or the user displaces it. Without `mcp_writes` the proposal waits in the app for the user.
- **`ninety:write`:** `accept_proposal` and `undo_last_change`, calling `accept` and `undo` as the REST routes do. The domain refuses with `mcp_writes_off` unless the switch is on, asked when the request begins and again when the program moves. These two carry the destructive hint.
- **Lane.** Both wait for Hevy, so they take the `hevy_calls` lane. The wrapper chooses the lane from the tool's name before admission: from `Mcp-Name`, which the SDK holds equal to the body, or from the body for an older client.
- **Step-up.** A token without the scope gets HTTP 403 `insufficient_scope` naming the scopes, from the wrapper, and the client asks the user again.
- **Never the first change.** The first change creates the folder and the routines, cannot be undone because Hevy has no delete, and is the one that takes the copy of what the user had in Hevy. It always needs the user's own acceptance in the app. The domain does not enforce this today: `look_up` in `accepting.py` lets an assistant accept a proposal whose `state_before` is null when the switch is on. The write phase adds the guard to the domain (refused as `assistant_not_allowed`, with a test that fails when the guard is deleted) and changes the contract's sentence "any proposal that exists". That is a contract pull request of its own.
- **Nothing in the read phase blocks this.** Scopes are a column, the tool helper already passes the session's kind, and no migration is expected unless refresh tokens are added.

## 6. Testing

**Without an assistant, in `make test-server`.**

| What | How |
| --- | --- |
| Grants, codes, audience | Domain tests on Postgres: a code works once; a wrong verifier spends it; expiry; another redirect URI or resource is refused; a grant's session is not found by the REST `find_session`; a user's session is refused at `/mcp`; sign out everywhere ends grants and unredeemed approvals; the account deletion test covers the new tables. Each guard is deleted once to watch its test fail. |
| OAuth endpoints | `TestClient`: every metadata field; the issuer string equal in three places; no redirect for a bad client or redirect URI; `iss` on success and on error; the order of checks. |
| Document fetch | A local stand-in server: mismatched `client_id`, too large, slow, a redirect answer, a host that is not listed is never contacted. |
| Tools | The SDK's `Client(mcp)` in memory for the tool list, pinned as a snapshot (names, annotations, schemas, order). Since that path skips authorization, calls with a caller go over HTTP against the test server with `Client(url, auth=...)`. |
| No leak | Two accounts: each tool with one account's token returns nothing of the other. Marker values for Hevy IDs and tokens appear in no result. The marker test of section 4. |
| Admission | Filled lanes give HTTP 429 at `/mcp`; a request without a token takes no place; an account's assistant and app share its five places; the pool never exceeds its size, in the style of `test_requests_at_once`. |
| The whole flow | The SDK's OAuth client against the test server: 401, resource metadata, server metadata, a client document from the stand-in, authorization, approval through the REST operation with a user's token in place of a browser, token, a tool call. One independent client implementation walks every step. |
| Both protocol eras | The same tool call with the SDK client in its default mode and in `mode="legacy"`. |

**Tools that exist.** The conformance suite (`npx @modelcontextprotocol/conformance server --url ...`, with `--spec-version`) and the Inspector's command-line client (`npx @modelcontextprotocol/inspector --cli`). Both need Node and one download, then run against localhost. Neither joins `make check`. Whether the conformance suite can send a bearer token was not verified; the pull request that adds `/mcp` runs it once and records the result.

**By hand, with real clients, on the deployment.**

- Connecting from each day-one assistant: which registration it uses, its `client_id` and redirect URIs, which revision it speaks, whether it sends `resource` and checks `iss`.
- The consent screen on a phone, signed in and signed out, including the round trip through Hevy.
- What the client does after the user ends the assistant, and after the token expires (expire the row by hand).
- How tool results read in a real conversation, and whether page sizes fit.
- `Host` and `Origin` behind the proxy: no 421, and 403 for a browser origin.

## 7. Pull requests

The server work is three pull requests. A contract change and the app screen are separate by the repository's rules, so there are five in all. With tests, the second is the one most likely to pass 400 lines; if it does, its two list operations move to the third.

| # | Delivers | Review | Migration |
| --- | --- | --- | --- |
| 1 | Contract only: `lookup`, `decision`, `list_assistants`, `delete_assistant` in `server/openapi.yaml`; `docs/API.md`; an entry in `docs/DECISIONS.md` with this design's decisions | Owner reads the shapes | none |
| 2 | An assistant can be given a session: the tables, the domain functions (store a request, decide, redeem a code, verify an `/mcp` token, end grants), the REST audience rule in `find_session`, `end_all_sessions`, the clean-up, the four REST operations | **Critical**: tokens, audience, deletion | **0012** |
| 3 | The OAuth endpoints: server metadata, `/oauth/authorize` with the document fetch and the host list, `/oauth/token`; `MCP_CLIENT_HOSTS`; `.well-known` and `oauth` in the web app's machine roots; the anti-framing headers | **Critical**: redirects, SSRF, PKCE, `iss` | none |
| 4 | `/mcp`: the `mcp` dependency, `server/mcp/`, the routes and lifespan in `create_app`, the admission wrapper, the verifier adapter, the nine tools, the conformance run; `docs/ARCHITECTURE.md` and `docs/CONVENTIONS.md` updated | **Critical** for admission and the no-leak tests; ordinary for the tools | none |
| 5 | App: the `/connect` screen and "Connected assistants" in settings | Ordinary; the copy of the consent screen needs the owner | none |

After 4 and before 5 the flow can be exercised on the deployment by approving through the API with a user's token. Shared files touched, to be allowed in the briefs: `server/pyproject.toml` and `uv.lock` (4), `server/api/app.py` (3, 4), migrations (2), `.env.example` (3). The write phase is expected to add no migration; refresh tokens would add 0013.

## 8. Open questions for the owner

1. **Which assistants must work on day one?** Recommendation: Claude first, ChatGPT second, and before pull request 3 is written, record for each what it uses to register, its redirect URIs and its revision. This could not be checked from the design machine and decides question 3.
2. **Is a consent screen in the web app acceptable?** Recommendation: yes. The user's identity exists only there, since there is no cookie. A server-rendered page would need a cookie session built first.
3. **What if a required assistant cannot use metadata documents?** Recommendation: add Dynamic Client Registration only then, as its own pull request with a client table (migration 0013), limited to redirect hosts on the list.
4. **A list of allowed client hosts, or any client?** Recommendation: a list at launch. It removes the SSRF surface and most consent phishing; opening it later is one setting plus the address checks already described.
5. **Loopback clients (command-line and desktop assistants)?** Recommendation: allow them for listed hosts, with the warning on the consent screen. The specification says the document cannot prove which local program receives the code.
6. **30 days without a refresh token?** Recommendation: yes for the read phase; decide again before `ninety:write` exists.
7. **Should an assistant share the account's five places with the app?** Recommendation: share now, and add a smaller share for `/mcp` only if a looping assistant is seen to hold the app up.
8. **Tool names: the contract's operation IDs, or the names in `docs/ARCHITECTURE.md`?** Recommendation: the operation IDs, one vocabulary for the API, the app and the tools.
9. **The stdio fallback with a key from the app?** Recommendation: do not build it. If it is ever built, its key is an assistant session without a grant, which works at the REST API and not at `/mcp`.
10. **`dry_run` for assistants?** It reads Hevy on demand. Recommendation: with the write phase, on the `hevy_calls` lane.

## Addendum, 25 December 2026: decisions by the orchestrator and what was checked since

**Day-one assistants: Claude and ChatGPT** (the project brief names both). Checked by web search on 2026-12-25, from the vendors' documentation pages as the search summarised them; the pages themselves were not opened from this machine, so the implementer of the OAuth endpoints confirms each fact from the first real authorization request before the host list is fixed:

- Claude's connectors can identify themselves by a Client ID Metadata Document, by dynamic client registration, or by a client the user enters. Hosted surfaces use the redirect URI `https://claude.ai/api/mcp/auth_callback`; Claude Code uses a loopback redirect.
- ChatGPT supports Client ID Metadata Documents, dynamic client registration and predefined clients, with PKCE, and sends `resource`. With an authorization server that identifies its issuer (RFC 9207, `iss` in the response and advertised in the metadata) it uses a stable redirect URI, `https://chatgpt.com/connector_platform_oauth_redirect`; without it, a redirect URI per callback ID. If the metadata advertises `iss` and the response lacks it or it differs, ChatGPT rejects the response.

So the design's choice stands: Client ID Metadata Documents only, a list of allowed client hosts (the hosts of those two clients' `client_id` URLs, taken from the first real requests), `iss` always sent and advertised, no dynamic registration, no client table.

**Tools.** The project's committed scope names five: `get_program`, `preview_next_session`, `explain_weight`, `list_changes`, `propose_training_max`. They are built under those names:

| Tool | What it is |
| --- | --- |
| `get_program` | `read_program` |
| `preview_next_session` | The part of `read_program`'s answer that is the next session: a selection of fields the API already returns, no arithmetic |
| `explain_weight` | For a lift and a set of the next session (or a named session), the explanation the API already returns with that weight: a selection, no arithmetic |
| `list_changes` | `list_changes` |
| `propose_training_max` | `propose_training_max` with an assistant's session: prepares a proposal and writes nothing |

The other reads of section 3 (`read_proposal`, `list_proposals`, `list_workouts`, `read_workout`, `read_change`, `read_settings`) are added under the contract's operation names. `propose_training_max` is in the first phase because the scope commits to it; it needs the scope `ninety:propose`, which is therefore granted from the start, and it never writes to Hevy: accepting stays with the user in the app unless `mcp_writes` is on, and an assistant accepts nothing until the user's own first write to Hevy (task 042).

**Other answers taken as recommended:** the consent screen is in the web app; a list of allowed client hosts at launch; loopback clients allowed for listed hosts with the warning; a 30-day token without refresh in the first phase; an assistant shares the account's five places with the app; no stdio fallback.

## Addendum, 25 December 2026 (after the review of the contract, PR #51)

Binding for the tasks that follow.

**Storage and domain (part B):** the decision is atomic (two decisions racing on one handle: one wins, the other gets 404); a stored request is immutable, so what the lookup showed is exactly what an approval grants; unknown, expired and decided handles are indistinguishable (one 404); `Cache-Control: no-store` on all four operations (`redirect_to` holds the code); handles, codes, `state` and `redirect_to` are never logged; `delete_all_sessions` also ends approvals whose code was not exchanged; another account's assistant is 404 on `delete_assistant`; the 403 for a session of kind `assistant` is reached in a test.

**OAuth endpoints:** refuse, never truncate, a client name over 60 characters or a redirect address over 512, and control or direction characters in the name; hosts in one form (lower case, ASCII); `redirect_uri` stored and shown is the address the browser will be sent to, port included (for a loopback client the port the request named); `iss` on every authorization response, errors included, and advertised; before client and redirect address are both valid, an error page and no redirect; the handle travels to `/connect` in the fragment only.

**The consent screen in the app:** the name beside both hosts, never alone; the redirect address as text, never a link; it says that approving connects the assistant that asked, whoever began it there; the handle is dropped from the address bar and history once read; `redirect_to` is followed unchanged, after checking that it begins with the `redirect_uri` the lookup showed.

**The link attack, accepted as in plain OAuth:** a signed-in victim sent a `/connect` link with an attacker's handle sees a real assistant and its real redirect address; approving sends the victim's browser there with the attacker's `state`. Whether the attacker's assistant then reads the victim's data depends on that client binding `state` to the browser that began. What stands against it: the list of client hosts, consent every time, the ten minutes, and the words on the screen.
