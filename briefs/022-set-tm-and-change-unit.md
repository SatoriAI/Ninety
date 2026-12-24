# Task 022: `set_training_max` and `change_unit`

**Goal.** Implement the last two engine functions: a training max changed by hand (section 6.4 of `docs/RULES-531.md`) and a change of the user's unit (section 7, with whatever section 8 says about a state in flight). After this task nothing in `core.py` raises `NotImplementedError`.

**You may change:** in `engine/src/ninety_engine/`: the two bodies in `core.py`, new modules beside it, `explaining.py` for their lines; `engine/tests/`; `engine/README.md`. No change to a frozen field, member or signature; if a rule cannot be implemented without one, stop and report with the exact rule. In files outside this list, only a defect you can demonstrate with a failing test.

**Read first:** `docs/RULES-531.md` in full (sections 3, 6.4, 7, 8.1, 8.6, 8.7, 9.2 and 13 are the specification), `docs/DECISIONS.md` (freeze and revision), `docs/CONVENTIONS.md` (Engine), `engine/README.md`, and the engine sources: `advancing.py`, `progressing.py` and `planning.py` show the patterns (refusals, lines made together with their numbers, `Replan` / `Advance` as results).

**Deliver.**
1. `set_training_max`: the new value with its line as section 9.2 words it, validated like an initial training max (unit, grid or rounding by section 3.2, the limits of section 3.1 for a value estimated from a set), the track's position unchanged, its first-stage training max following section 8.1, the routines that change replanned and no others. What it does to the results already stored for the cycle and to `opened_at` is whatever the rules say; where they are silent, report it and choose the reading under which no workout can be counted twice and no stored result contradicts the new plan.
2. `change_unit`: every training max, first-stage training max and increment moves to the other unit by the rule of section 7 (conversion, then the grid), each with its line; stored logged sets stay in kilograms; equipment and rounding preferences are the caller's (the function refuses preferences in the old unit); the whole program is replanned. Changing to the unit already in use is refused or is a no-op, as the rules say. Changing there and back need not be the identity, and a test says by how much it can differ.
3. Refusals as `ValueError` naming the problem; no float; every returned state validates and plans.
4. Tests: every example the rules give for these two functions, number for number and line for line; Hypothesis properties (the position never changes; no result in pounds; lines within 80 characters or refused; a change of unit twice differs from the start by at most the bound you state; only the routines of changed tracks are replanned by `set_training_max`); each guard deleted once with `python -B` to watch a named test fail, listed in the PR.

**Constraints.** `Decimal` through `Weight` only. Any number or line that differs from the rules document is blocking in review; where the document is silent or disagrees with your result, list it in the PR with the section instead of choosing quietly. About 400 changed lines of source. Technical content only.

**Done when** `make check` passes and CI is green on the pull request.
