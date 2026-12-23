# Task 011: check migrations without touching a shared database

**Goal.** `make migrations-check` (and so `make check`) must not migrate the development database. Today it does, and checkouts of different branches that share one Postgres break each other: a branch with a new migration leaves the database at a revision another branch cannot locate.

**You may change:** `Makefile` (the `migrations-check` target and what it needs), `server/` (a small script or test that performs the check; `server/tests/`), `.github/workflows/ci.yml` (only if the CI step must change to match), `README.md` and the Commands section of `CLAUDE.md`. No migration, no model, nothing in `engine/` or `app/`.

**Deliver.**
1. The check runs against a database of its own that is unique to the checkout (reuse the naming idea of `database_name` in `server/tests/conftest.py`: one helper, not a second copy of the rule), created empty, migrated to head, compared with the models, and dropped afterwards, also when the check fails. The development database is neither read nor written.
2. The check still fails when a model and the migrations disagree: show it by adding a column to a model temporarily and watching the target fail, and by adding a migration without a model change.
3. Two checkouts on different branches (one with an extra migration) run `make check` at the same time and both pass. Demonstrate it with two git worktrees and say how you did it.
4. `make migrate` keeps its meaning (it migrates the development database for `make dev`), and the README says that a developer who switches to a branch with fewer migrations must downgrade first or recreate the development database, with the command.

**Constraints.** About 150 changed lines. Another pull request (#10) adds migration `0002` and is not merged yet; your branch has only `0001`, which is exactly the situation this task fixes. The shared development database on this machine may currently be stamped at `0002` or hold a `webhook_recordings` table from that branch: do not repair it by hand as part of your change, make your check independent of it. Technical content only: the repository is public.

**Done when** `make check` passes with the development database in any state (including absent), and CI is green on the pull request.
