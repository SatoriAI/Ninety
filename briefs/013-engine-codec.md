# Task 013: a lossless JSON codec owned by the engine

**Goal.** `to_json` / `from_json` for the engine's values, so the server can store a state and send a plan without inventing its own encoding.

**You may change:** a new `engine/src/ninety_engine/codec.py`, `engine/tests/`, `engine/README.md` (a "JSON format" section). Nothing else. No frozen field, member or signature changes; if something needs one, stop and report.

**Read first:** `docs/DECISIONS.md` (the freeze entry), `docs/CONVENTIONS.md` (Engine; "Weights are decimal strings on the wire, always with their unit beside them"), `engine/README.md`, `engine/src/ninety_engine/validating.py` (`_type_problems` walks a value against its annotations; reuse it rather than writing a second walk), and the review comments on pull requests #9 and #11 about decoding.

**Deliver.**
1. `to_json(value) -> JsonValue` and `from_json(kind, data) -> T` for `ProgramState`, `UserPrefs`, `RoutinePlan`, `Advance`, `Replan` and `WorkoutResult`, standard library only. The result of `to_json` is plain data that `json.dumps` accepts without a custom encoder.
2. Format: a weight is `{"amount": "<plain digits>", "unit": "kg"|"lb"}` with the amount exactly as `Weight.digits` gives it; enums are their values; every member of a union carries its `kind`; a datetime is ISO 8601 with its offset; tuples are arrays; `None` is `null`. Field names are the dataclass field names. Derived properties (`Advance.advanced`, `Advance.reason`) are not stored.
3. Decoding builds every object through its constructor and then checks types with the annotation walk, so that nothing invalid can be decoded: a JSON number where a weight amount is expected, an unknown or missing field, an unknown enum value or `kind`, a naive datetime, a wrong container are each refused with a `ValueError` that names the path. Rule-level validity (is this state valid for this program) stays with `validate_state` and is not the codec's job; say so in the docstring.
4. Tests: a hand-written fixture of the encoded form of one small state and one plan (so a change of format fails a test and is seen in review); Hypothesis round trip `from_json(to_json(x)) == x` for generated values of each type, including weights with trailing zeros and very small or large amounts; each refusal in point 3; each guard deleted once to watch its test fail (run Python with `-B`).
5. README: the format on half a page with one example, and the sentence that a stored state carries its program slug and revision.

**Constraints.** About 400 changed lines excluding lock files. mypy strict, no `Any` (define a `JsonValue` type). Technical content only: the repository is public.

**Done when** `make check` passes and CI is green on the pull request.
