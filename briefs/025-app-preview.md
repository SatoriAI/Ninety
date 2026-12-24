# Task 025: the preview without signing in, in the app

**Goal.** Somebody with no account opens Ninety, enters four training maxes (or takes the samples), picks a unit and a week, and sees the routines the program would write into Hevy: every set with its weight and the line that explains it, and the pinned note of each lift. `app/` only; every number and line comes from the API.

**You may change:** `app/` except `app/package.json`, its lock file and `app/src/api/schema.d.ts` (generated; `make client` must leave it unchanged). No new dependency: if one is truly needed, stop and report which and why.

**Read first:** `CLAUDE.md` (rule 5: no training logic in a client), `docs/CONVENTIONS.md` (App), `docs/API.md` ("From nothing to a program"), `list_programs` and `preview_program` with their schemas in `server/openapi.yaml`, the existing screens, the typed client, the session module and the browser-test harness under `app/` (the tests run against the real API in local mode). Verify Expo Router behaviour against docs.expo.dev, not memory.

**Deliver.**
1. A public route (no session needed), linked from the sign-in screen and reachable by address: the program's name and what it offers from `list_programs`; a form for the unit (kg or lb), one training max per lift (as a training max, a tested 1RM, or a set of weight and reps to estimate from - exactly the three methods the contract has), and the week; "Use sample numbers" fills what the API's samples give by sending no training maxes.
2. The result of `preview_program`: one card per routine in the program's order, each exercise with its sets (role, reps, AMRAP marker, weight), the explanation line of each weight shown on demand, and the pinned note exactly as returned, in a monospace block. The training max of each lift with its line. Nothing is computed, rounded, converted or reworded in the app: a test fails if the app does arithmetic on a weight (assert the rendered strings equal the API's).
3. Errors: a 422 puts each sentence beside the field it names (the contract's `fields` map; paths like `training_maxes.squat` and `preferences.plates`), a 413 and a 429 and a lost connection get one calm sentence, and typed input is never discarded. Loading, error, empty and content are distinct states.
4. Input rules that are not training logic stay in the app: digits and one decimal separator, a length bound that matches the API's, comma accepted as the decimal separator and sent as a point. Everything else is the API's to refuse.
5. A signed-in person can open the preview too; it changes nothing in their account. A clear "Sign in with Hevy to use it" action beside the result.
6. Works at phone width and at desktop width; keyboard and screen-reader labels on every control; English strings through the i18n module.
7. Tests: logic tests for the input parsing and the mapping of `fields` to form fields; browser tests on the exported build against the real API: the samples in kg and lb show the same numbers and notes the API returns (compare with a direct call in the test), each of the three entry methods, a refusal shown beside its field, the rate limit, phone width.

**Constraints.** About 500 changed lines of source. Technical content only in commits and PR text. Never push when a gate step failed locally.

**Done when** `make check` passes and CI is green on the pull request.
