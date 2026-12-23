# Task 003: Expo app skeleton that runs in the browser

**Goal.** Create `app/`: an Expo (SDK 58, Expo Router, TypeScript strict) project that builds for web, shows one screen that reads `GET /health` from the API through the generated client, and is part of the gate. No product screens.

**You may change:** `app/` (new), `Makefile` (targets `install`, `client`, `lint`, `test-app`, `build-web`, `check` only), `.github/workflows/ci.yml`, `.github/dependabot.yml`, `.gitignore`, `.env.example`, `README.md`, the Commands section of `CLAUDE.md`. Shared files are explicitly yours in this task. Do not change `engine/` or `server/` (if the browser needs CORS or anything else from the server, stop and report; do not add it).

**Deliver.**
1. `app/` laid out as in `docs/CONVENTIONS.md` (`src/app`, `src/api`, `src/components`, `src/features`, `src/i18n`, `src/lib`). Verify the SDK 58 project setup, the Router entry point and the web export command against docs.expo.dev (reachable); do not recall them. Confirm Node 22 is supported by SDK 58 and say where you read it.
2. `make client` generates `app/src/api/schema.d.ts` from `server/openapi.yaml` with a pinned generator; the file is committed. `make contract-check` (or a new step of it) fails when the committed client differs from a fresh generation.
3. `src/api/`: typed client with the base URL from one public env variable, `ApiError`, `unwrap`, `ensureOk`, `queryClient` factory (no retry on 4xx), `queries.ts` with a `keys` object and a `healthQuery` factory. `src/lib/gate.ts` with its tests. `src/i18n/en.ts` with a typed `t`. `src/components/tokens.ts` and `ui.tsx` with only what the screen uses.
4. One route: the index screen, gated through `gate()`, printing the API status. Every string comes from `en.ts`.
5. Lint (oxlint, warnings denied) and a formatter check, `tsc --noEmit`, Vitest for logic in node, and one Playwright test in Chromium at 390x844 that opens the exported web build against a stubbed `/health` and sees the status. Chromium and Playwright are preinstalled on the dev machine (`/opt/pw-browsers/chromium`); CI installs its own.
6. CI: an `app` job running the same make targets. While in `ci.yml`, also: give the server-side `setup-uv` jobs their own cache suffix so the engine job's cache does not shadow them, and make `cancel-in-progress` apply to pull requests only, never to `main`.

**Constraints.** About 400 changed lines excluding lock files and the generated client; if it cannot fit, deliver items 1-4 plus lint and unit tests, and say what is left. No weight arithmetic and no training logic in the app. Technical content only: the repository is public.

**Done when** `make check` passes locally including `test-app`, and CI is green on the pull request.
