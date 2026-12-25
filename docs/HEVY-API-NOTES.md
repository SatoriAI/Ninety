# Hevy API notes

Working notes on the Hevy public API as used by Ninety. The facts below were read from developers.hevy.com on 20 December 2026. Re-check them against the documentation before relying on them, and record every correction here with the date.

## Facts

- **Base URL:** `api.hevyapp.com`.
- **Resources:** workouts (read, write, count, events), routines (`GET`, `POST`, `PUT`; no `DELETE`), routine folders, exercise templates, exercise history, user info.
- **Set fields:** `weight_kg`, `reps`, `distance_meters`, `duration_seconds`, `custom_metric`, `rep_range`. Workout sets also carry `rpe`. Weights are always in kilograms.
- **OAuth:** access tokens live for 1 hour. Refresh tokens rotate and are single-use.
- **Scopes Ninety requests:** `read-workout`, `modify-routine` (which includes `read-routine`), `read-exercise`. Nothing else.
- **Webhook:** `POST` on `workout.created` with `workoutId` and `userId`. Signed in the `Hevy-Signature` header: HMAC SHA-256 of the raw body, keyed with the client secret. The endpoint must answer 200 within 5 seconds. Retries after 1, 5 and 15 minutes.
- **Rate limits:** 1000 requests per 5 minutes per IP; `POST` routines 40 per 5 minutes; `PUT` routine 20 per 5 minutes per account.
- **Review:** an OAuth app works for 10 accounts immediately. Opening it to everyone requires a review by Hevy.
- **Plans:** creating an integration requires Hevy Pro. Users of the integration do not need Pro. A free Hevy account is limited to 4 routines, so Ninety never needs more than 4.
- **Routine write-back:** after a workout Hevy updates the routine values by default. The user can switch this off on the save screen.
- **Developer terms:** no combining data across users, no selling data, no training models on user data. AI features may only answer what the user asked for, with providers and retention disclosed.

## Verified on 23 December 2026

Read from developers.hevy.com (authentication, rate limits, `openapi.json`, the app forms). Every fact in the list above was confirmed. Additions and corrections:

- **Scopes:** `modify-X` includes `read-X`, so `read-routine` is redundant beside `modify-routine`. Scopes are chosen when the app is created and no control for editing them later was found. Reading the user's display unit (`GET /v1/user/info`) needs `read-profile`; Ninety keeps the unit as its own setting and does not request it.
- **Redirect URIs:** up to 5, exact match, `https` only (`http` allowed for localhost). Editable after creation, as is the webhook URL.
- **Webhook signature:** the header value is `sha256=` followed by the hex digest. Only status 200 counts as delivered; any other 2xx is a failure and redirects are not followed. After the last failed retry Hevy removes the webhook URL from the app and e-mails the developer, so a staging outage longer than the retry window needs the URL set again.
- **Rate limits:** per-account limits are shared with the user's other apps and API key. A 429 has an empty body and no `Retry-After`; the adapter backs off on its own schedule. Also: `POST` routine folders 20 and `POST` pinned notes 100 per 5 minutes.
- **Free accounts:** creating a fifth routine returns 403.
- **Workout to routine (question 3):** a workout carries a nullable `routine_id`. Still to test on staging: whether it is set for a workout started from a routine and later edited.
- **Where the calculation goes (question 4):** exercise `notes` is deprecated. Use `pinned_notes`, an array of `{content}` of 1 to 10,000 characters each. A `PUT` that sends it replaces all pinned notes on that exercise and their IDs change. Sets have no note field. Set types are `warmup`, `normal`, `failure`, `dropset`; there is no AMRAP type, so the AMRAP marker is our convention (pinned note, possibly with `rep_range`). To test: how each renders in the app.
- **Routine-level notes** can be written but are not returned by `GET`, so a `PUT` cannot preserve them. Ninety only writes routines it created, which keeps this harmless.
- **Edited and deleted workouts (question 6):** `workout.created` is the only webhook. Updates and deletions are read by polling `GET /v1/workouts/events` (`since`, page size at most 10), which returns `updated` with the full workout and `deleted` with the ID.
- **Review (question 1):** requested from the app page in the developer portal. Required: name, contact e-mail, a description of at most 500 characters that is shown to users, a link to a demo (repository, website or prototype), and a confirmation that the app is not a clone of or competitor to Hevy. Optional: terms URL and privacy policy URL; the developer terms require a published privacy notice regardless. The portal says to allow 5 to 7 days. The 10-account limit stays in force during review.
- **Developer terms:** data must be deleted when the user disconnects. AI features must name each provider and its retention. The terms forbid a general-purpose proxy that gives third parties access to the API or to data through our credentials; the MCP tools therefore return only Ninety's own program data, never raw Hevy responses.
- **Not documented:** PKCE, refresh token lifetime, a revocation endpoint. To be established on staging.

## OAuth, read on 23 December 2026

From the authentication page of developers.hevy.com. Not yet exercised against the live service.

- **Consent:** `https://hevy.com/oauth/authorize` with `client_id`, `redirect_uri` and `state`. No `response_type`, scope or PKCE parameter is documented; scopes belong to the app.
- **Return:** `code` and `state`, or `error=access_denied`. A code works once and lives 10 minutes. Whether `state` comes back with an error is not documented.
- **Exchange:** `POST https://hevy.com/api/token`, form-encoded, with `grant_type=authorization_code`, `code`, `client_id` and `client_secret`. The documented example sends no `redirect_uri`.
- **Answer:** `access_token`, `token_type`, `expires_in` (3600), `refresh_token`, `user_id` (the same value as the webhook's `userId`), `username` and `profile_pic`. Ninety keeps the tokens and the user ID and drops the last two.
- **Refresh:** the same address with `grant_type=refresh_token`. Each refresh token works once, and a refresh does not return the user fields.
- **Not documented:** the status and body of a refused exchange, the lifetime of a refresh token, and a revocation endpoint. Deleting a Ninety account therefore does not end the grant at Hevy, and webhook deliveries for that user may continue.

## Refreshing tokens, read on 24 December 2026

From the authentication and rate limit pages of developers.hevy.com. Not yet exercised against the live service.

- **Request:** `POST https://hevy.com/api/token` with `grant_type=refresh_token`, `refresh_token`, `client_id` and `client_secret`, form-encoded like the exchange. No scope and no `redirect_uri`.
- **Rotation:** "Each refresh token works once: the response has a new one and the old one stops working, so save it before you use the new access token. Don't refresh the same token from two places at once."
- **Answer:** the same as for the exchange without `user_id`, `username` and `profile_pic`. The documentation prints no example of it, so that `expires_in` is there is an assumption. Because the old token is spent by then, an answer with both tokens is always stored: when `expires_in` is missing, not a whole number of seconds, below 1 or above 3600, the documented hour counts. A longer lifetime is never counted on, because the age of a token is told from the time it has left. The exchange follows the same rule.
- **A refused refresh token:** the status and the body are not documented. Only a 400 or a 401 whose JSON body has `error` equal to `invalid_grant`, the answer RFC 6749 gives, marks the connection lost and clears its tokens. The list is deliberately this narrow until a real refusal has been observed: clearing tokens cannot be undone, and a wrong client secret must not disconnect every user. Until then, if Hevy refuses in other words, an operator sees an account that keeps failing with `Refreshing a Hevy token: The token endpoint answered <status>` in the log, and nothing is lost. To check on staging: what Hevy answers, status and body, to a spent refresh token and to a wrong client secret, and whether the answer to a refresh has `expires_in`.
- **Not documented:** whether a refresh ends the previous access token before its hour is over, and whether a second use of a spent refresh token also ends the tokens that came after it.
- **Rate limits:** each limit is a fixed window that starts with the first request. The page names only API endpoints, so whether the token endpoint counts is not documented.

## Reading, read on 24 December 2026

From `openapi.json`, the authentication page and the rate limit page of developers.hevy.com. Not yet exercised against the live service.

- **Requests:** `GET https://api.hevyapp.com/v1/...` with `Authorization: Bearer <access token>`.
- **Lists:** `exercise_templates` (at most 100 a page), `routine_folders` and `routines` (at most 10). They take `page`, from 1, and `pageSize`, and answer `{page, page_count, <name of the list>}`. Nothing is said about the order, or about a list that changes between two pages.
- **One workout:** `GET /v1/workouts/{workoutId}` answers the workout itself, and 404 for one that does not exist. `GET /v1/routines/{routineId}` wraps the routine in `{routine}` and documents 400 but no 404.
- **No field is marked as required** in the schemas of these answers. Ninety requires the ones that are not documented as nullable and that it uses.
- **Routine:** `folder_id` is a nullable number. Each exercise has `index`, `title`, `rest_seconds`, `pinned_notes`, `exercise_template_id`, `superset_id` and `sets`; each set has `index`, `type`, `weight_kg`, `reps`, `rep_range` (`start`, `end`), `distance_meters`, `duration_seconds` and `custom_metric`.
- **Workout sets** have the same fields with `rpe` and without `rep_range`.
- **Exercise templates** carry `equipment`, for example `barbell`, and `type`, for example `weight_reps`.
- **User identity:** `GET /v1/user/info` returns the ID, names and units, and needs `read-profile`, which Ninety does not request. The user ID from the exchange is enough.
- **No number has a documented minimum or maximum,** so none is refused for its size.
  - A routine is kept as Hevy sent it, a negative weight and fractional reps included. A number is refused only when it is not a finite decimal of at most 50 digits on either side of the point; that is a `HevyError` that names the field.
  - In a workout, a weight that is not between 0 and 10,000 kg and reps that are not whole or not between 0 and 10,000 become `NotUsable.NOT_USABLE`, and the rest of the workout is read. It is not `None`, which says that the set has no such value. A set whose `type` is missing or not text gets the same mark there, and is not counted.
  - The exercises and sets of a workout are put in the order of their `index`, which is what the documentation calls their order. When an `index` is missing, not a whole number or there twice, the list stays as it arrived.
  - **For the task that maps a workout to the engine:** a weight or reps that are `NOT_USABLE` become "no value" (`None`) in the engine's logged set, and never 0. A set without a value is left out when a session is judged, but a recorded 0 reps stays in and counts as a failed attempt (RULES-531, section 8.3), and a weight of 0 is a weight lighter than prescribed. In JSON the mark is the text `not_usable`.
  - Numbers are read without a float on the way.
- **Workout IDs** are sent only when they are letters, digits, `-` and `_`, at most 64. The documentation shows UUIDs.
- **Many workouts:** `GET /v1/workouts` takes `page`, from 1, and `pageSize`, at most 10, and answers `{page, page_count, workouts}` with whole workouts. 400 is an invalid page size. The order is not documented (that of `/v1/workouts/events` is, from newest to oldest). Ninety reads the first page only and takes it for the 10 newest. One workout in it that has another shape is left out, and the others are read.
- **To check on the first real read:**
  - whether the first page of `/v1/workouts` holds the newest workouts, by start or by when they were saved; otherwise `recalculate` without a workout finds nothing, and `dry_run` judges another one than the newest;
  - what Hevy answers to an expired, a revoked and an under-scoped access token;
  - whether an empty list has `page_count` 0 or 1, whether its `page` is still 1, and what a page past the last one answers;
  - whether numbers such as `reps`, `index` and the `id` of a folder arrive as whole numbers, since the documentation calls them `number`;
  - whether any number is negative, not whole or very large, for example the weight of an assisted exercise or a custom metric;
  - whether every exercise and set of a workout has an `index` that is there once, since otherwise they are judged in the order they arrive;
  - whether an answer to an exchange or a refresh states another `expires_in` than 3600;
  - the order of a list, and whether it is stable between pages;
  - the real size of a page of ten routines against the limit of 8 MB.
- **429:** "Wait for the window to pass before retrying." When the window began is not said, so Ninety waits a whole one, 5 minutes.
- **Not documented:** the answers to an expired, revoked or under-scoped access token. Ninety takes a 401 as a reason to refresh and ask once more; a 401 on the new token, or on one given less than 5 minutes ago, is an error and disconnects nobody, because only a refused refresh token does. Also not documented: what a list answers when it is empty, and the answer to a page past the last one. To check on staging.

## Writing, read on 24 December 2026

From `openapi.json` and the rate limit page of developers.hevy.com. The live API was not called.

- **Create a folder:** `POST /v1/routine_folders` with `{routine_folder: {title}}`. 201 answers the folder itself, 400 a refused body. It is put at index 0 and the others move down.
- **Create a routine:** `POST /v1/routines` with `{routine: {title, folder_id, notes, exercises}}`. 201 answers `{routine}`, 400 a refused body, 403 `routine-limit-exceeded` when a free account already holds 4. Routines inside programs do not count.
- **Update a routine:** `PUT /v1/routines/{routineId}` with the same body. 200 answers `{routine}`, 400 a refused body, 404 when it "doesn't exist or doesn't belong to the user". It takes `folder_id` too, and Ninety always sends it.
- **An exercise** takes `exercise_template_id`, `superset_id`, `rest_seconds`, `pinned_notes` and `sets`; a set takes `type` (`warmup`, `normal`, `failure`, `dropset`), `weight_kg` (a number), `reps` (a whole number), `rep_range` and the fields for distance, duration and a custom metric.
- **What a set and a note take** (read again on 24 December 2026): `reps`, `distance_meters` and `duration_seconds` are integers in a request and any number in an answer; `weight_kg`, `custom_metric` and both ends of `rep_range` are numbers. Everything in a set but its type is nullable; for a creation the two ends of `rep_range` are not documented as nullable, so a range with one end is left out when a routine is created and is in the update that follows. If that update is never taken, the range is missing. An empty `pinned_notes` removes all notes of the exercise. They are written in order and read oldest first. What Ninety writes back of a routine leaves out what a set does not say, and rounds a fraction of a rep, a meter or a second to the nearest whole one, because a refused body would keep the whole routine from coming back.
- **A folder that is gone:** `GET /v1/routine_folders/{folderId}` answers 404. Ninety asks before each write.
- **Deleting:** there is no operation that deletes a routine or a folder.
- **Limits per 5 minutes and account:** 40 routines created, 20 updated, 20 folders created. A new routine takes one of each of the first two.
- **Nothing identifies a creation whose answer was lost:** no idempotency key, no ID of the caller's, and the routine's own `notes` are not in what `GET` documents. Ninety therefore creates a routine with a one-time code in its title and takes it out afterwards (`docs/ARCHITECTURE.md`, "Writing to Hevy").
- **Exercises:** the documentation has no list of titles or IDs. It shows `Bench Press (Barbell)`, with three different example IDs. The titles Ninety looks for are in `server/hevy/lifts.py`; the other three are the names on hevyapp.com.
- **IDs:** a folder's `id` and a routine's `folder_id` are documented as `number`, a routine's `id` as text. Ninety keeps a folder ID as its plain digits however the number is written (`7`, `7.0`, `7e0`), and refuses an answer in which it is not a whole number from 0 up.
- **To confirm on staging before the first real write,** each with what Ninety does until then:
  - that the IDs of folders are whole numbers (anything else refuses the whole list, and nothing is written);
  - whether a new routine and a new folder are listed at once (after a lost answer Ninety waits 10 minutes before it creates another);
  - whether a title keeps the code as it was sent, and whether two routines or folders may share a title (a title that is not exactly the one sent counts as ambiguous, and nothing is written);
  - how far Hevy's clock is from ours (a lost folder whose `created_at` is before our attempt is not taken over, and the write is `failed` until the user removes the folder);
  - what a creation answers when its folder is gone, or its body is refused in another way (any 4xx other than 401, 403, 408 and 429 ends the write as `hevy_refused`);
  - whether 403 has another meaning when a routine is created (Ninety takes it as the limit, as the contract says);
  - whether the answers have the documented shape (a creation without a usable ID counts as not answered, and the routine is found by its code);
  - whether an answer fills in a field of a set that the request left out (Ninety compares every field, and would take the routine for one the user changed);
  - whether a rep range can have one end at all, and whether an update takes it as documented;
  - whether Hevy answers with fractions of reps, meters or seconds at all, and whether it would take them;
  - what an update without `notes`, `rest_seconds` or `superset_id` does to them (Ninety sends none of them, and knows of no rule for the rest);
  - whether the four titles of `server/hevy/lifts.py` exist, once each, and whether the API ever gives a title in the user's language (otherwise the lift is not found, and nothing is written);
  - whether 3 decimals of `weight_kg` are kept, and what the app shows for 135, 185 and 270 lb;
  - whether a free account has a limit on folders.

## Open questions

Answer each one with a test before writing code that depends on it. Record the answer, the date and how it was tested.

1. **Review requirements.** What exactly does Hevy ask for in the review request (privacy page URL, description, screenshots)? Answer first; the request is on the critical path.
2. **Webhook ordering.** In what order do the webhook and Hevy's own routine write-back happen, and can our `PUT` be overwritten? If yes: write with a delay and verify by reading back.
3. **Workout to routine.** How is a workout linked to the routine it came from: a field in the workout, or matching by exercises?
4. **Where the calculation goes.** Where do the calculation and the AMRAP marker fit: the exercise note in the routine, or something at set level? What is the length limit?
5. **Open routine.** What does the user see in the Hevy app after a `PUT` to a routine they have open?
6. **Edited workouts.** What should happen when the user edits or deletes a workout after it was recalculated? Which events does the API send?
7. **Webhook payload.** Record one real payload and its headers from staging (with identifiers scrubbed) and document the shape here.

## Constraints we impose on ourselves

- Workout history is read-only. Ninety never creates, edits or deletes workouts.
- Writes go only to the Ninety folder and to routines Ninety created.
- Real API access happens only from staging.
