# Task 007: engine types and the 5/3/1 program definition

**Goal.** Design the engine's public types and function signatures, and write the 5/3/1 program (base, BBB, FSL) as a declarative definition in those types. No arithmetic yet: this task fixes the shape that the core, the server and the tests will be written against. After merge the types are frozen; a later change is its own pull request with an entry in `docs/DECISIONS.md`.

**You may change:** `engine/` only (`src/ninety_engine/`, `tests/`, `README.md`, and `pyproject.toml` with its lock file only if a dependency is truly needed - prefer the standard library: frozen dataclasses, enums, `Decimal`). Remove the placeholder `weights.py` if your design replaces it.

**Read first:** `docs/RULES-531.md` in full (it is the specification; items still marked DECISION NEEDED must be representable as data or preferences, written with the recommended value, so that the owner's final choice changes a value and not a type), `docs/ARCHITECTURE.md` (Engine), `docs/CONVENTIONS.md` (Engine), `CLAUDE.md` rules 1 and 5.

**Deliver.**
1. Types, immutable and fully annotated: `ProgramDefinition` (data only: lifts, the sessions of a cycle, set prescriptions as percentages of the training max with reps and an AMRAP flag, warm-up and supplemental variants, progression and failure rules, completion rule), `ProgramState` (per lift: cycle, week, training max, and what idempotency needs), `UserPrefs` (unit, bar, plates, rounding, TM ratio, warm-ups, supplemental variant, and the other preferences the rules name), `RoutinePlan` / exercise / set plans in which **every number carries its explanation, constructed together with it**, `WorkoutResult` (what the server will map a Hevy workout into; no Hevy types), `Advance` (new state, plans, explanations, `advanced`, and the reason when it did not advance). Weights are a dedicated type that cannot be built from a float and always knows its unit.
2. Signatures with docstrings stating the contract, bodies raising `NotImplementedError`: `plan(program, state, prefs)`, `advance(program, state, result)` and whatever initial-state and training-max helpers the rules require (for example from a tested or estimated 1RM). Pure: no clock, no I/O, no randomness; anything time-like arrives as an argument.
3. `FIVE_THREE_ONE`: the program written as data in these types, matching `docs/RULES-531.md` number for number. Tests compare it with the tables in the rules document (percentages, reps, AMRAP sets, deload, warm-ups, BBB, FSL, increments).
4. The proof that the format is declarative: a second, deliberately different toy program defined only in tests (for example three days, linear progression per session, a failure rule that repeats instead of dropping) that validates without touching any core type. If something in GZCLP's well-known structure (tiers T1/T2/T3, stage changes 5x3 -> 6x2 -> 10x1 on failure) clearly cannot be expressed, say exactly what and extend the types now rather than later.
5. Validation of a definition and of preferences (for example percentages in range, at least one plate, a known unit), with tests, including Hypothesis where it earns its place.
6. `engine/README.md`: the types on one page, with the 5/3/1 definition excerpt as the example.

**Constraints.** About 400 changed lines excluding lock files; if the honest design is bigger, say so and propose the split before writing the second half. mypy strict, ruff, no `float` anywhere near a weight, no `Any`. Technical content only: the repository is public.

**Done when** `make check` passes, CI is green on the pull request, and the PR lists every place where the rules document was ambiguous or silent and what you chose.
