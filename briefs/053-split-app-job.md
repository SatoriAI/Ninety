# Task 053: split the `app` job of CI

**Goal.** The `app` job takes 14 to 16 of its 20 minutes and grows with every screen. After this task no job of CI takes more than about 10 minutes, and every test still runs on every pull request.

**Read first:** `CLAUDE.md`, `docs/CONVENTIONS.md`, `.github/workflows/`, the `Makefile` targets `test-app`, `build-web` and `check`, the Playwright configuration in `app/`, and the last ten runs of the job (`gh api "repos/SatoriAI/Ninety/actions/runs?per_page=30"` and their jobs) for where its time goes: install, build, logic tests, browser tests.

**Deliver.**
1. The browser tests run in shards as a matrix (Playwright's own `--shard`), on one exported build made once and passed on as an artifact, or built per shard if that is faster: measure and say. Logic tests and the build's own checks run once, not per shard. As many shards as the goal needs and no more.
2. A last job named `app` that needs all of them and fails when any of them failed, was cancelled or was skipped, so that anyone waiting for the name `app` sees the truth.
3. A check that no test is lost: the numbers of tests in the shards add up to the number the unsharded suite lists; the last job compares them.
4. `make check` and `make test-app` run locally as before, all of it, with the same command.
5. Time limits per job that catch a hang and leave room (about twice the usual time). No retries, no new third-party action beyond those of GitHub already used or `actions/upload-artifact` and `actions/download-artifact`, pinned the way the others are. No secret, no wider permissions.
6. `docs/CONVENTIONS.md`: one or two sentences on the shards, if it speaks of the job.

**Tests.** Prove on the pull request itself, in commits you afterwards undo with a further commit: a failing browser test in the last shard makes `app` red; a test that is left out of the shards makes the comparison red. Link both runs.

**Constraints.** `.github/`, the `Makefile` and the Playwright configuration only, plus the one document. No product code and no test changed. Full `make check` before the first push; no force-push. Two app pull requests (#58, #61) are open: merge `origin/main` when they land.

**Done when** CI is green on the pull request with the times before and after in its description.
