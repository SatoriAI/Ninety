# Task 009: state validation, defaults, a JSON codec and the engine README

**Goal.** Finish what the type design deferred, without touching arithmetic: validation with tests, default preferences, a lossless JSON codec owned by the engine, and the README.

**You may change:** in `engine/src/ninety_engine/`: `validating.py`, `state.py` (bodies only), `prefs.py` (a defaults helper; no field changes), a new `codec.py`; `engine/tests/`; `engine/README.md`. Not `weights.py`, not `core.py`, not a new rounding module (a parallel task owns them), and no change to any frozen field, member or signature - if something needs one, stop and report.

**Read first:** `docs/RULES-531.md` (sections 7.1, 8.1, 8.4 and 13), `docs/DECISIONS.md` (the freeze entry), `docs/CONVENTIONS.md` (Engine), and the review comments on pull request #9 (`gh api repos/SatoriAI/Ninety/issues/9/comments`), whose deferred suggestions are this task.

**Deliver.**
1. `ProgramState.track` raises `ValueError` naming the slug when it is absent, and a state with one track slug twice is invalid.
2. `validate_state(program, state)` returning problems: the state is this program's and revision, one entry per track, positions in range for the definition, weights in one unit, a timezone-aware `opened_at`, results consistent with the outcome (a skipped week quotes no sets) and with the cycle position.
3. Failing-case tests for every check in `validate_program` and `validate_prefs` (each check deleted once to watch its test fail); `validate_program` reports a problem instead of raising for a wrong type in a field; `revision` must be a positive `int` and not a `bool`.
4. Default preferences per unit with the bar and plate sets of rules section 7.1, tested against that section.
5. `codec.py`: `to_json` / `from_json` for `ProgramState`, `UserPrefs`, `RoutinePlan`, `Advance`, `Replan` and `WorkoutResult`, standard library only. Weights are strings with their unit, never JSON numbers; enums are their values; `TmChange` and other unions carry their `kind`; datetimes are ISO 8601 with offset. Decoding builds every object through its constructor, so nothing invalid can be decoded, and an unknown field or a JSON number where a weight is expected is refused. Property test: decode(encode(x)) == x for generated values of each type. State the format in the README; the server will store it.
6. `engine/README.md`: the types on one page, the 5/3/1 definition excerpt as the example of a program written as data, how a second program is added, what a revision is.

**Constraints.** About 400 changed lines excluding lock files; if the codec makes it larger, deliver items 1-4 and 6 in this pull request and propose the codec as the next. mypy strict, no `Any` (a JSON value type is fine). Technical content only: the repository is public.

**Done when** `make check` passes and CI is green on the pull request.
