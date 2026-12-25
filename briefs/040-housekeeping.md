# Task 040: CI time limits, the services in the README, `make worker`

**Goal.** Three small repairs to shared files, assigned here explicitly: `.github/`, `README.md`, `Makefile`, and the one note in `CLAUDE.md`'s command table that they make false. No product code.

**Deliver.**
1. **CI time limits** (`.github/workflows/`): the `server` job takes about 8 minutes and the `app` job 8 min 35 s of a 10-minute limit. Raise both limits to 20 minutes. Do not split, skip, reorder or parallelise tests in this task, and change nothing else in the workflow. Say in the PR what each job took before.
2. **`README.md`**: the services a deployment runs, each with its command, what it does and what it needs: the API (with the pre-deploy migration: migrations are applied before new code runs - one sentence on why, migration 0011 being the example: older constraints refuse values newer code writes); `python -m server.worker.judge_workouts` (judges announced workouts; in automatic mode accepts what a workout moves); `python -m server.worker.finish_changes` (finishes routines Hevy did not take, for 24 hours; at most 8 Postgres connections); the daily `python -m server.worker.clean_up` (deletes what is past its time, and an account 30 days after Hevy access was lost). Take every fact from the code and `docs/ARCHITECTURE.md`; where they disagree, say so in the PR and follow the code.
3. **`Makefile`**: `make worker` is a placeholder. Replace it with targets that run each worker locally against the development database (`make worker-judge`, `make worker-finish`, `make clean-up` or the names that fit the file), keep `make worker` printing what the three are, and update the command table in `CLAUDE.md` and any mention in `docs/`.
4. Nothing else. If you find something else false in these files, list it in the PR and leave it.

**Constraints.** Full `make check` before the push, never on a red gate; no force-push. Technical content only: nothing about schedules, hosting providers by name beyond what the files already say, or other projects.

**Done when** `make check` passes and CI is green on the pull request.
