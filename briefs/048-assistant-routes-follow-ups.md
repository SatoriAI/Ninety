# Task 048: follow-ups to the assistant routes, and one check on the privacy page's numbers

**Goal.** Four small items left by the review of PR #55, and one test that nothing holds today. `server/` (and its tests); the contract only where item 2 needs a sentence; no app code.

**Read first:** `CLAUDE.md`, `docs/CONVENTIONS.md`, the review comment on PR #55 (`gh api "repos/SatoriAI/Ninety/issues/55/comments?per_page=100" --jq '.[-1].body'`), `server/api/routes/assistants.py`, `server/api/routes/settings.py` (`forbid_storing`), `server/api/errors.py`, `app/src/features/privacy/retention.ts`.

**Deliver.**
1. **`Cache-Control: no-store` on every answer of the four assistant operations, errors included** (401, 403, 404, 413, 422, 429). Today the header is set through a dependency and an exception replaces that response. Do it where an error answer is made for these routes, without changing any other route's headers; the same for `read_settings` / `update_settings` if they share the gap (say what you found). The test that claims "no answer of the four is kept by a cache" checks each status.
2. **`AssistantDecision.approve` is a JSON boolean only**: `"true"`, `"yes"`, `1` are 422. The contract says so in the field's description if it does not already; `make client`.
3. **Tests for the four surviving mutants**: `client_host` answered with the redirect host (use different hosts for the two in a test); DEL (0x7f) in `state` refused; the list never shows an expired grant through the route; `created_at` is the approval's time and not the expiry.
4. **The privacy page's numbers against the server's constants.** `app/src/features/privacy/retention.ts` holds one table of retention times; nothing compares it with the server. Add a server test that reads that file and compares each entry with the constant it stands for (`RETENTION` of webhooks, the 14 days of `forgetting.py`, `COPY_KEPT_FOR`, `DELETION_DELAY`, `SESSION_LIFETIME`, `SIGN_IN_LIFETIME`), failing with a message that names both sides. If the file's shape makes that fragile, stop and report what a stable shape would be instead of editing the app.

**Tests.** Each item fails without its change (delete it once, `python -B`).

**Constraints.** About 120 lines of source. Full `make check` including `make secrets` before every push, never on a red gate; no force-push. Another pull request is being written in `server/` (the OAuth endpoints, new files under `server/api/`): keep out of it, merge `origin/main` if it lands. Technical content only.

**Done when** `make check` passes and CI is green on the pull request.
