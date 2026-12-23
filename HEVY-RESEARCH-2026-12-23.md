# Hevy API / Hevy Labs research

All sources read 2026-12-23.

## How this was read

- **[O]** official, read directly. developers.hevy.com is a single-page app: the page copy and forms were read from its public script (https://developers.hevy.com/assets/index-j_zYdVAw.js), the schema from https://developers.hevy.com/openapi.json. The URL given is the page that shows the text. Pages behind login were read as source, not seen rendered.
- **[S]** official page seen only through WebSearch extracts, not read in full.
- **[T]** third party (other entrants' repos). Second hand; not authoritative.

www.hevyapp.com and dev.to could not be opened, so **the Labs rules page and promotion guide were not read in full**.

## 1. OAuth app review

Where: developers.hevy.com/apps, open the app, "Apply for review". [O] https://developers.hevy.com/apps

Form fields [O]:

| Field | Required | Notes |
|---|---|---|
| Your name | yes | max 200 |
| Your email | yes | max 200 |
| Your Hevy username | prefilled | read-only |
| Describe your application in two short sentences | yes | max 500; shown to users on the integrations screen; placeholder "When connected, my app will..." |
| Link to something that demonstrates your project | yes | hint "Repository, website or prototype" |
| Terms of Service URL | optional | |
| Privacy Policy URL | optional | |
| "I am not building a clone of Hevy or a competing product" | yes | checkbox |

The form has no field for screenshots, video, test account or scope justification. An "Include my app in Hevy Labs" checkbox exists in the code but is hidden since 15 Dec 2026; Labs entry now uses the Typeform.

Set earlier, at app creation [O]: name (max 50), redirect URIs (up to 5, exact match, https, or http on localhost/127.0.0.1), scopes, optional https logo URL, optional webhook URL, terms acceptance. The app page offers editing of redirect URIs and webhook only; **no scope editing was found**, so choose scopes carefully. Up to 10 apps per account.

After applying [O]:
- "We test every app ourselves, so allow 5–7 days". Not stated whether working or calendar days.
- Reply from developers@hevyapp.com: approval, questions, or feedback. Check spam.
- The 10-account test limit continues during review.
- Statuses: Development, In review, Live, Rejected. **Rejected means nobody can connect**, including testers, and a rejected app cannot be deleted.
- No holiday notice found on the portal.

Terms that bear on review [O] https://developers.hevy.com/terms
- s.4: Hevy may request more information, impose conditions, approve or decline on intended use, permissions, security, data practices. Material changes to features, permissions, data, recipients or purposes must be submitted before activation.
- s.7: only permissions essential to the submitted features.
- s.8: an accessible privacy notice is mandatory, so supply the URL though the form marks it optional.
- s.5: continuous sync mirroring workouts or routines is "generally less likely" to be approved.

## 2. Hevy Labs

- Open 16 Dec 2026 to 16 Jan 2027; winners 20 Jan 2027; EUR 11,000 across categories. [O] https://developers.hevy.com/labs
- Closing time 23:59 PST (UTC-8), i.e. 17 Jan 2027 08:59 in Poland (computed). [T] https://dev.to/danellis_hevy/hevy-labs-eu11000-in-prizes-for-projects-built-with-the-hevy-api-25f (search extract), repeated by several entrants.
- Entry form: https://form.typeform.com/to/CEbSAyiA . Needs a live link or install judges can use, a repo and three screenshots. [O] https://developers.hevy.com/labs . The page does not say the repo must be public.
- Form reportedly also asks: description, integration details, category, testing instructions, materials [T] https://github.com/Tarasusrus/ai-workout-app ; and whether it stores/processes user data, with policy URL [T] https://github.com/evertoncerqueira/coachlink-for-hevy/pull/12
- Unreviewed apps: "works for 10 Hevy accounts straight away, no review needed. The judges will use it with their own accounts". [O] https://developers.hevy.com/labs . The rules page also says to apply for "any required integration review" through the portal. [S] https://www.hevyapp.com/labs/rules/ . Whether judges consume the 10 slots is unanswered; keep slots free.
- Judged as submitted; later improvements do not count for judged awards. One award goes by connected accounts, verified by Hevy. [S] https://www.hevyapp.com/labs/rules/
- Categories [T]: Best AI & Agents (EUR 1,000), auto-considered for Staff Favorite (2,500) and Community Choice (1,500): https://github.com/17291856/deload-signal . Insight: https://github.com/Sungkono12/hevy-plateau-detective . Utility: https://github.com/robertmardanov/clip-to-hevy . Data Visualization: https://github.com/lt520210/plateau-breaker
- AI & Agents criteria [T]: more than a chat with Hevy connected, useful, shows its reasoning, user controls account changes. https://github.com/17291856/deload-signal . Others not found.
- Max 3 awards / EUR 5,000; Community Choice count closes 19 Jan 2027 23:59 PST; no inflated connections; no secrets in materials. [T] https://github.com/Tarasusrus/ai-workout-app
- Eligibility: 18+, valid Hevy account, solo or team. [T] DEV post above.
- Name: "You can use 'Hevy' in the name. Present your app as a companion or add-on"; claiming sponsorship, endorsement or partnership gets access revoked. [O] https://developers.hevy.com/apps . No Hevy logo inside the app logo. [O] terms s.11. A "Works with Hevy" badge is offered once an app is Live. [O] https://developers.hevy.com/apps

## 3. Claims check

| Claim | Result | Source |
|---|---|---|
| Access 1 h; refresh single-use, rotating | CONFIRMED [O]. Save the new refresh token first; never refresh the same one concurrently. Auth code: once, 10 min | https://developers.hevy.com/authentication |
| Four scope names | CONFIRMED [O]. modify-X includes read-X, so read-routine is redundant beside modify-routine. Set at app creation | https://developers.hevy.com/authentication |
| Webhook workout.created, workoutId, userId | CONFIRMED [O]. Needs read-workout or modify-workout | https://developers.hevy.com/authentication |
| Hevy-Signature | CONFIRMED [O], with format `sha256=` + hex HMAC-SHA256 of the raw body, key = client secret | https://developers.hevy.com/authentication |
| 200 in 5 s, retries 1/5/15 min | CONFIRMED [O]. Other 2xx fail too; no redirects; public URL only. After the last retry fails Hevy REMOVES the webhook URL and emails you | https://developers.hevy.com/authentication |
| 1000/5 min IP; POST routines 40, PUT 20 per 5 min per account | CONFIRMED [O]. Account limits shared with the user's other apps and key; 429 has empty body, no Retry-After. Also POST folders 20, POST pinned_notes 100 per 5 min | https://developers.hevy.com/rate-limits |
| Routines GET/POST/PUT, no DELETE | CONFIRMED [O] | https://developers.hevy.com/openapi.json |
| Creating needs Pro, users do not | CONFIRMED in terms s.4 [O]. Entrants say Pro is waived during Labs [T] https://github.com/agent66-builder/plateaubreaker | https://developers.hevy.com/terms |
| Free accounts: 4 routines | CONFIRMED [O]. POST beyond returns 403; routines inside programs do not count | https://developers.hevy.com/openapi.json |
| Weights always kg | CONFIRMED [O] for API data. The user's display unit needs GET /v1/user/info, which needs the `read-profile` scope, missing from our four | https://developers.hevy.com/openapi.json , https://developers.hevy.com/authentication , terms s.7 |

## 4. API shape

All [O] https://developers.hevy.com/openapi.json

- Workout has `routine_id` (string, nullable).
- Exercise `notes` is DEPRECATED on routines and workouts. Use `pinned_notes`: array of `{content}`, 1 to 10,000 characters. On PUT it replaces all of the exercise's notes; an empty array removes them; ids change on every update. `notes` is ignored when `pinned_notes` is sent.
- Sets have no notes field.
- Routine-level `notes` is accepted on POST/PUT but absent from the Routine response. We cannot read it back, so a PUT may overwrite a user's note unseen (effect of omitting it not documented).
- Set type: warmup, normal, failure, dropset. No AMRAP type; `failure`, `rep_range` or a pinned note would be our convention. `rpe` exists on workout sets, not routine sets.
- GET /v1/workouts/events (page, pageSize max 10, since) returns `updated` (full workout) and `deleted` (id, deleted_at). Needs read-workout.
- Webhooks: only `workout.created` is documented; no update or delete webhook. https://developers.hevy.com/authentication

## 5. Developer terms

All [O] https://developers.hevy.com/terms

- 6(d): must not "combine data across users for its own statistics, benchmarking or analytics, even if it later aggregates or anonymises the data".
- 6(c): must not "sell or broker Hevy Data", use it for advertising, or for employment, insurance or credit decisions.
- 6(e): must not use the data "to train, fine-tune or improve AI models, or allow a third party to do so".
- s.5 AI: use data "only to generate the response or recommendation the user requests"; tell users which AI providers receive it and how long each provider and we retain it; prevent provider reuse.
- 6(b): no general-purpose proxy giving third parties API or data access through our credentials. Relevant to an MCP server: worth asking Hevy.
- s.8: privacy notice, lawful basis per purpose, Article 9 GDPR condition where data reveals health information, written terms with providers.
- s.9: delete from active systems without undue delay on disconnect, end of approval or erasure request; providers too.
- s.3: tokens and secrets out of client code, public repositories and logs.
- s.7: users 16 or over.
- s.15: contact pavel@hevyapp.com on terms and approvals.

## Not verified

1. Labs rules in full: category list, all criteria, prize split, closing time, Pro waiver, whether the repo must be public, whether a pending review affects any award. https://www.hevyapp.com/labs/rules/
2. Promotion guide. https://www.hevyapp.com/labs/promotion-guide/
3. The Typeform's fields (form not opened).
4. Whether 5–7 days means working days; any holiday delay (none stated on the portal).
5. Whether judges count toward the 10 accounts.
6. PKCE, refresh token lifetime, revocation endpoint: not in the documentation read.
7. Whether scopes can be changed after creation: no control found, no statement either way.
