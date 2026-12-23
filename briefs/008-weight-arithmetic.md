# Task 008: exact weight arithmetic, rounding and training max helpers

**Goal.** Implement the arithmetic the rest of the core stands on: operations on `Weight`, rounding to loadable weights, unit conversion, and the training max helpers. Sections 3 and 7 of `docs/RULES-531.md`, number for number.

**You may change:** `engine/src/ninety_engine/weights.py`, a new `engine/src/ninety_engine/rounding.py` (or the name you find obvious), and in `engine/src/ninety_engine/core.py` only the bodies of `training_max_from_1rm`, `direct_training_max` and `to_hevy_kg`, plus the constants beside them. Tests under `engine/tests/`. No other file: `validating.py`, `state.py`, `prefs.py` and `engine/README.md` belong to a parallel task, and the frozen types (fields, members, signatures) do not change - if a rule cannot be implemented without changing one, stop and report.

**Read first:** `docs/RULES-531.md` sections 1, 3, 7, 9.2, 10 and 11.1 in full; `docs/DECISIONS.md` (the freeze entry says how `Weight` may grow); `docs/CONVENTIONS.md` (Engine).

**Deliver.**
1. Methods on `Weight` for what the rules need: add and subtract within one unit, scale by an integer percentage, compare, floor to a grid, and convert between units by section 7. Every result is a `Weight` made through one private function that requires a finite, non-negative `Decimal`; no public path accepts a `Decimal` or a float. Mixing units raises. `dataclasses.replace` on a `Weight` must either work or fail clearly.
2. Rounding to the loadable set (section 7.1-7.3): bar plus pairs of plates, both rounding modes of D13, kg and lb, the case where plates are not multiples of the smallest plate, a weight below the bar.
3. `to_hevy_kg` (section 7.4, D14), `training_max_from_1rm` with tested and estimated 1RM and its limits (section 3, D2-D4) and `direct_training_max`, each returning its explanation line exactly as section 9.2 words it; the unit-change conversion of section 3.2.
4. Tests: every row of the weight tables in sections 10.1-10.3 and the training max examples of sections 3 and 11.1 as fixtures (percent of TM, raw product, rounded weight, kilograms sent); Hypothesis properties (a rounded weight minus the bar is loadable; a higher training max never gives a lower rounded weight; conversion to kilograms and back quotes the original pound value for every multiple of 0.5 lb up to 1000 lb; no operation returns a different unit than documented). Each guard deleted once to watch a named test fail, listed in the PR.

**Constraints.** `Decimal` only; a `float` anywhere fails review. About 400 changed lines excluding lock files; if the tables make the tests longer, say so rather than trimming rows. This pull request is reviewed by the critical reviewer: any number that differs from the rules document is blocking, so where the document and your arithmetic disagree, report the disagreement instead of choosing. Technical content only: the repository is public.

**Done when** `make check` passes and CI is green on the pull request.
