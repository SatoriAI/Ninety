# Task 006: draft privacy page in the app

**Goal.** A public `/privacy` screen in the web app, reachable without signing in, stating what Ninety stores and why. It is a draft: accurate about the design, marked as a draft on the page.

**You may change:** `app/src/` only (a route file, a `features/privacy/` screen, `i18n/en.ts`, `components/ui.tsx` and `tokens.ts` if a primitive is missing), plus a link to it from the existing index and not-found screens if natural. No other directory, no dependency changes.

**Content, all of it from `CLAUDE.md` (non-negotiable rules 6-8), `docs/ARCHITECTURE.md` (Privacy, Backend, MCP sections) and `docs/HEVY-API-NOTES.md` (scopes, developer terms):** who runs the service (placeholder contact line, to be filled by the owner; do not invent a name, address or e-mail); what is requested from Hevy and why (the three scopes, in plain words); what is stored (program state, encrypted Hevy tokens, the change log; push tokens once native builds exist) and what is never stored or requested (a copy of workout history, body measurements); where it is stored (placeholder for hosting region); how long, and that disconnecting or deleting the account removes tokens, program state and the change log; no combining of data across users, no selling, no model training; that Ninety runs no AI model of its own, and that data returned by the optional MCP tools goes to the assistant the user connected, under that provider's terms; that Ninety is independent of and not endorsed by Hevy. Plain sentences, second person, no legal boilerplate you cannot stand behind. Mark every placeholder visibly so it cannot ship unnoticed, and list the placeholders in the PR.

**Rules.** Every string is a key in `i18n/en.ts`; long prose is still keys, one per paragraph. The screen works at 390px width and with a screen reader (real headings, a list where the content is a list). One browser test: the page opens at `/privacy` by direct link and shows its heading and the draft marker.

**Constraints.** About 300 changed lines. Technical content only in commits and PR text: the repository is public.

**Done when** `make check` passes (`PLAYWRIGHT_CHROMIUM_PATH=/opt/pw-browsers/chromium` on the dev machine) and CI is green on the pull request.
