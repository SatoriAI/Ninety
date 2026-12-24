# Ninety engine

Percentage programs as data and the functions that interpret them. Pure Python with no dependencies: no network, no database, no clock, no randomness. The behaviour is specified in [`docs/RULES-531.md`](../docs/RULES-531.md); section numbers in the code refer to it.

## The types

| Module | Types | What they hold |
| --- | --- | --- |
| `weights` | `Unit`, `Weight`, `Explained` | An exact decimal with its unit; a weight with the line that derives it |
| `program` | `ProgramDefinition`, `Track`, `Stage`, `Week`, `Prescription`, `Progression`, `Session` | A program: what is trained, at which percentages, and what each result does to the training max |
| `prefs` | `UserPrefs`, `Plate`, `Rounding` | What the user chooses. `default_prefs(program, unit)` is the starting point |
| `state` | `ProgramState`, `TrackState`, `WeekResult` | Where each track stands, and what its last weeks gave |
| `state` | `WorkoutResult`, `LoggedExercise`, `LoggedSet` | A finished workout |
| `plans` | `RoutinePlan`, `ExercisePlan`, `SetPlan` | What to train next, every weight with its explanation |
| `plans` | `Advance`, `Verdict`, `Held`, `Replan` | What a workout or a user's change did |
| `core` | functions | `plan`, `advance`, `skip`, `set_training_max`, `change_unit` and the rest of the contract |
| `codec` | `JsonValue` | `to_json` and `from_json`, described [below](#json-format) |
| `validating` | `Problem` | `validate_program`, `validate_prefs` and `validate_state` return the problems found, and nothing when there is none: types first, then the rules once every type is right |

- A weight is built from a string or an integer: `Weight("82.5", Unit.KG)`. A float is refused.
- A **track** is one progression: a lift with its own training max and position. A **session** is the routine that trains one or more tracks.
- A **stage** is a cycle of weeks and the progression that follows it. 5/3/1 has one; a program that changes its set scheme after a failure has several.
- Everything is frozen. A function returns a new state.

## A program is data

The main work and the progression of 5/3/1, from [`five_three_one.py`](src/ninety_engine/five_three_one.py):

```python
CYCLE = Stage(
    weeks=(
        _loading(Prescription(65, 5), Prescription(75, 5), Prescription(85, 5, amrap=True)),
        _loading(Prescription(70, 3), Prescription(80, 3), Prescription(90, 3, amrap=True)),
        _loading(Prescription(75, 5), Prescription(85, 3), Prescription(95, 1, amrap=True)),
        Week((Prescription(40, 5), Prescription(50, 5), Prescription(60, 5)), judged=False),
    ),
    progression=Progression(
        complete=Step(AddIncrements(1)),
        missed=Step(ScaleTo(90)),
        skipped=Step(Keep()),
    ),
)
```

`_loading` adds the warm-up and the supplemental variants to a week. `judged=False` is the deload: it has no say in the progression.

## Planning

`initial_state(program, training_maxes, opened_at)` puts every track in cycle 1, week 1. `plan(program, state, prefs)` then gives one `RoutinePlan` per session, in program order, with each track at its own position:

- **Sets** in the order they are trained: warm-up if the preference is on, main, then the chosen supplemental variant. A week that does not list the variant, such as the deload, has none.
- **Weights** rounded once, each with its line: `TM 95 kg x 85% = 80.75 -> 80 kg`.
- **Note**, one line per entry: the position, the training max's own line in week 1, one line per main set, `Last main set 5+ (AMRAP)`, then one line per supplemental prescription: `Then 5 x 10: TM 95 kg x 50% = 47.5 kg`. Warm-up lines are on the sets only.

`plan` raises `ValueError` for anything a validator reports, for a state in another unit than the preferences, for a plate with a counted number of pairs, for a training max line that is not plain ASCII on one line, and for a note line over 80 characters, which takes weights no person lifts. It never cuts a line. `initial_state` already refuses such a training max line.

`planning.py` builds the sets and `explaining.py` writes the text.

## Advancing

Three functions move a track. Each returns an `Advance`: the state after it, one `Verdict` per judged track, and the routines to write again, which are only those that hold a track that moved.

- `advance(program, state, prefs, result)` judges a finished workout. It finds the session the workout was started from and compares each of its tracks with `plan(program, state, prefs)`, set by set in kilograms. A track that is held says why in `Verdict.held`, and where no track moved the state is the one that was passed in.
- `skip(program, state, prefs, track, at)` leaves a week without a workout.
- `count_anyway(program, state, prefs, track, outcome, at)` leaves a week with the outcome the user chose. No logged set is stored. `at` is the start of the workout.

A track counts only workouts that started after its `opened_at`, and a workout that moves it becomes its `opened_at`, so the same workout again changes nothing: `advance` holds it as `stale` and `count_anyway` refuses it. A skip is the user's own act and always moves the track; it keeps the later of `at` and `opened_at`.

A track that leaves the last week of its stage gets the training max its `Progression` gives, with a line such as `AMRAP 3 reps at 95 kg; cycle complete: TM 100 -> 102.5 kg`. What counts as complete is data as well, in `CompletionRule`.

All three raise `ValueError` for whatever `plan` refuses and for a time without a zone; `advance` also for a logged weight in pounds.

`judging.py` compares sets with the plan, `progressing.py` leaves a week and changes the training max, and `advancing.py` puts them together.

## Changing a training max or the unit

Two functions change weights and move nothing. Each returns a `Replan`: the state after it and the routines to write again. Every track keeps its cycle, stage, week and `opened_at`; the server moves `opened_at` forward when it has written the routines.

- `set_training_max(program, state, prefs, track, tm)` changes one track and plans only its routine. A `Weight` is taken as entered and gets the line `Manual change: TM 95 -> 90 kg`; an `Explained` from `training_max_from_1rm` keeps its own line. Earlier misses of that track in this cycle become `complete` without sets, so that one miss is not corrected twice.
- `change_unit(program, state, prefs)` converts every training max to the unit of `prefs`, floors it to the grid of that unit, and plans every routine: `Unit change: TM 95 kg = 209.43 -> 209 lb`. The bar and the plates in `prefs` are chosen again, not converted, the increments are the ones the program has for that unit, and logged sets stay in kilograms.

Flooring only goes down, so a change of unit and back gives the same training max or one that is lighter by less than 0.5 kg and 1 lb together, and never a heavier one: 95 kg becomes 209 lb and then 94.5 kg.

Both raise `ValueError` for a program, preferences or a state with a problem and for a line the note cannot hold; `set_training_max` also for a training max in another unit, of zero, or with more decimal places than an initial one; `change_unit` also for preferences in the unit already in use and for a training max too light to convert.

`replanning.py` holds both.

## Adding a program

1. Write its rules in `docs/RULES-<program>.md`.
2. Write the definition in a module of its own, from the types in `program`. The core gets no branch for it; a rule the types cannot express is a change of the types, decided on its own.
3. Test that `validate_program` returns nothing, and test the definition against the tables of its rules.
4. Pin its digest at revision 1, as `test_five_three_one.py` does.

`tests/test_program_format.py` holds a second program written this way.

## Revisions

A definition carries a `revision` and a state records the one it was written under. A workout is judged against the plan the definition gave, so a state is valid only for its own revision.

- **A plan changes** (a percentage, an increment, a rule, or the arithmetic of the core): raise the revision, pin the new digest beside the old one, and migrate the stored states.
- **Only the spelling changes** (a renamed or reordered field): pin the new digest under the same revision.

## JSON format

`to_json(value)` gives plain data for `json.dumps`, and `from_json(kind, data)` gives the value back from what `json.loads` returned. They take a `ProgramState`, `UserPrefs`, `RoutinePlan`, `Advance`, `Replan` or `WorkoutResult`. This is the only encoding of these types; nobody writes a second one.

```json
{
  "program": "531",
  "revision": 1,
  "tracks": [
    {
      "track": "squat",
      "training_max": {
        "weight": {"amount": "142.5", "unit": "kg"},
        "explanation": "TM 142.5 kg, entered directly"
      },
      "cycle": 1,
      "stage": 1,
      "week": 1,
      "results": [],
      "opened_at": "2026-03-02T18:00:00+01:00",
      "first_stage_tm": {"amount": "142.5", "unit": "kg"}
    }
  ]
}
```

- An object has exactly the fields of its dataclass, under the same names. A field that is `None` is written as `null`, never left out. Properties, such as `Advance.advanced`, are derived and not written.
- A weight is its amount as a string of plain digits, without an exponent or trailing zeros, and its unit. A JSON number is refused as an amount.
- An enum is its value, a tuple is an array.
- A time is ISO 8601 with its offset, which is a whole number of seconds. The name of a time zone is not kept, only the moment and its offset.
- No field of these types holds one of several dataclasses. A type that gains such a field names the member in a `kind` field, as `TmChange` does, and the decoder learns to choose by it.

A stored state carries its program slug and revision, so the reader knows which definition it belongs to.

`from_json` raises `ValueError` with the path of the first wrong field: an unknown or missing field, another type, an unknown enum value, a time without an offset. It does not know the program. Call `validate_state` or `validate_prefs` on what it returns.

Any change of a field breaks the format, and so does adding one, even with a default: `from_json` refuses a stored state without the new field, and older code refuses a state that has it. The stored form has no version of its own beyond the program slug and revision, and `revision` does not signal this, because it versions the definition. A migration of what is stored therefore ships with the change. `tests/test_codec.py` holds the encoded form of a state and a plan, written by hand.
