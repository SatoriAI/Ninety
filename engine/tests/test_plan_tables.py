"""Every set of `docs/RULES-531.md`, sections 10.2, 10.3, 11.1 and 11.2, with its line."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from ninety_engine.core import direct_training_max, initial_state, plan, to_hevy_kg
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.plans import ExercisePlan, SetRole
from ninety_engine.prefs import default_prefs
from ninety_engine.program import TrackSlug
from ninety_engine.state import Outcome, ProgramState, TrackState, WeekResult
from ninety_engine.weights import Explained, Unit, Weight

OPENED = datetime(2026, 3, 2, 18, 0, tzinfo=UTC)
PRESS, DEADLIFT, BENCH, SQUAT = (track.slug for track in FIVE_THREE_ONE.tracks)
DAYS = (PRESS, DEADLIFT, BENCH, SQUAT)

# Both tables are copied from the rules row by row.
BENCH_95_KG = """
| 1-3 | Warm-up | 5, 5, 3 | 40 / 50 / 60 | 38 / 47.5 / 57 | 37.5 / 47.5 / 57.5 |
| 1 | Main | 5, 5, 5+ | 65 / 75 / 85 | 61.75 / 71.25 / 80.75 | 62.5 / 70 / 80 |
| 2 | Main | 3, 3, 3+ | 70 / 80 / 90 | 66.5 / 76 / 85.5 | 67.5 / 75 / 85 |
| 3 | Main | 5, 3, 1+ | 75 / 85 / 95 | 71.25 / 80.75 / 90.25 | 70 / 80 / 90 |
| 4 | Deload | 5, 5, 5 | 40 / 50 / 60 | 38 / 47.5 / 57 | 37.5 / 47.5 / 57.5 |
| 1-3 | `fsl` | 5 x 5 | 65 / 70 / 75 | 61.75 / 66.5 / 71.25 | 62.5 / 67.5 / 70 |
| 1-3 | `bbb_50` | 5 x 10 | 50 | 47.5 | 47.5 |
| 1-3 | `bbb_60` | 5 x 10 | 60 | 57 | 57.5 |
| 1-3 | `bbb_70` | 5 x 10 | 70 | 66.5 | 67.5 |
"""
SQUAT_285_LB = """
| 1-3 | Warm-up | 5, 5, 3 | 40 / 50 / 60 | 114 / 142.5 / 171 | 115 / 140 / 170 \
| 52.163 / 63.503 / 77.111 |
| 1 | Main | 5, 5, 5+ | 65 / 75 / 85 | 185.25 / 213.75 / 242.25 | 185 / 215 / 240 \
| 83.915 / 97.522 / 108.862 |
| 2 | Main | 3, 3, 3+ | 70 / 80 / 90 | 199.5 / 228 / 256.5 | 200 / 230 / 255 \
| 90.718 / 104.326 / 115.666 |
| 3 | Main | 5, 3, 1+ | 75 / 85 / 95 | 213.75 / 242.25 / 270.75 | 215 / 240 / 270 \
| 97.522 / 108.862 / 122.470 |
| 4 | Deload | 5, 5, 5 | 40 / 50 / 60 | 114 / 142.5 / 171 | 115 / 140 / 170 \
| 52.163 / 63.503 / 77.111 |
| 1-3 | `fsl` | 5 x 5 | 65 / 70 / 75 | 185.25 / 199.5 / 213.75 | 185 / 200 / 215 \
| 83.915 / 90.718 / 97.522 |
| 1-3 | `bbb_50` | 5 x 10 | 50 | 142.5 | 140 | 63.503 |
| 1-3 | `bbb_60` | 5 x 10 | 60 | 171 | 170 | 77.111 |
| 1-3 | `bbb_70` | 5 x 10 | 70 | 199.5 | 200 | 90.718 |
"""
TABLES = {
    BENCH: (Weight(95, Unit.KG), BENCH_95_KG),
    SQUAT: (Weight(285, Unit.LB), SQUAT_285_LB),
}

# Role, percent, reps, AMRAP, line, kilograms sent to Hevy.
type Set = tuple[SetRole, int, int, bool, str, Weight]


def expected_sets(track: TrackSlug, week: int, variant: str, warmup: bool) -> list[Set]:
    tm, table = TABLES[track]
    rows = [
        [cell.strip(" `") for cell in row.strip("| ").split("|")]
        for row in table.strip().splitlines()
    ]
    sets: dict[SetRole, list[Set]] = {role: [] for role in SetRole}
    for weeks, block, reps, *numbers in rows:
        if weeks not in (str(week), "1-3" if week < 4 else ""):
            continue
        percents, exacts, loads, *sent = [cell.split(" / ") for cell in numbers]
        if block == "Warm-up" and warmup:
            role, picks, all_reps = SetRole.WARMUP, [0, 1, 2], reps.split(", ")
        elif block in ("Main", "Deload"):
            role, picks, all_reps = SetRole.MAIN, [0, 1, 2], reps.split(", ")
        elif block == variant or (block, variant) == ("fsl", "fsl_amrap"):
            # One column per week for FSL, one for all weeks for BBB. FSL AMRAP is 1 x 5+.
            role, picks = SetRole.SUPPLEMENTAL, [min(week, len(percents)) - 1]
            count, _, each = reps.partition(" x ")
            all_reps = ["5+"] if variant == "fsl_amrap" else [each] * int(count)
            picks *= len(all_reps)
        else:
            continue
        for pick, one in zip(picks, all_reps, strict=True):
            exact, load = exacts[pick], loads[pick]
            step = "" if exact == load else f"{exact} -> "
            line = f"TM {tm} x {percents[pick]}% = {step}{load} {tm.unit.value}"
            kilograms = Weight(sent[0][pick] if sent else load, Unit.KG)
            percent = int(percents[pick])
            sets[role].append(
                (role, percent, int(one.rstrip("+")), one.endswith("+"), line, kilograms)
            )
    return [*sets[SetRole.WARMUP], *sets[SetRole.MAIN], *sets[SetRole.SUPPLEMENTAL]]


def at(state: ProgramState, slug: TrackSlug, cycle: int, week: int) -> ProgramState:
    """The state with one track moved; the weeks behind it are counted by hand."""
    left = tuple(WeekResult(number, Outcome.COMPLETE) for number in range(1, min(week, 4)))
    moved = replace(state.track(slug), cycle=cycle, week=week, results=left)
    return with_track(state, moved)


def with_track(state: ProgramState, moved: TrackState) -> ProgramState:
    tracks = (moved if track.track == moved.track else track for track in state.tracks)
    return replace(state, tracks=tuple(tracks))


def exercises(
    state: ProgramState, variant: str = "none", warmup: bool = True
) -> list[ExercisePlan]:
    unit = state.tracks[0].training_max.weight.unit
    prefs = replace(default_prefs(FIVE_THREE_ONE, unit), supplemental=variant, warmup=warmup)
    return [exercise for day in plan(FIVE_THREE_ONE, state, prefs) for exercise in day.exercises]


@pytest.mark.parametrize("warmup", [True, False], ids=["warm-up", "no warm-up"])
@pytest.mark.parametrize("variant", FIVE_THREE_ONE.supplementals)
@pytest.mark.parametrize("week", [1, 2, 3, 4])
@pytest.mark.parametrize("track", TABLES)
def test_every_set_of_the_weight_tables_is_planned_with_its_line(
    track: TrackSlug, week: int, variant: str, warmup: bool
) -> None:
    tm = direct_training_max(TABLES[track][0])
    state = at(initial_state(FIVE_THREE_ONE, dict.fromkeys(DAYS, tm), OPENED), track, 1, week)

    planned = exercises(state, variant, warmup)[DAYS.index(track)]

    sets = [
        (s.role, s.percent, s.reps, s.amrap, s.load.explanation, to_hevy_kg(s.load.weight))
        for s in planned.sets
    ]
    assert sets == expected_sets(track, week, variant, warmup)
    supplemental = 0 if variant == "none" or week == 4 else 1 if variant == "fsl_amrap" else 5
    assert len(sets) == (3 if warmup and week < 4 else 0) + 3 + supplemental


@pytest.mark.parametrize(
    ("track", "tm", "line"),
    [
        (BENCH, Weight("97.5", Unit.KG), "TM 97.5 kg x 65% = 63.375 -> 62.5 kg"),
        (SQUAT, Weight(295, Unit.LB), "TM 295 lb x 65% = 191.75 -> 190 lb"),
        (BENCH, Weight("85.5", Unit.KG), "TM 85.5 kg x 65% = 55.575 -> 55 kg"),
        (SQUAT, Weight(256, Unit.LB), "TM 256 lb x 65% = 166.4 -> 165 lb"),
        (BENCH, Weight(95, Unit.KG), "TM 95 kg x 65% = 61.75 -> 62.5 kg"),
    ],
)
def test_the_next_cycle_starts_on_the_new_training_max(
    track: TrackSlug, tm: Weight, line: str
) -> None:
    maxes = dict.fromkeys(DAYS, direct_training_max(tm))
    planned = exercises(initial_state(FIVE_THREE_ONE, maxes, OPENED), warmup=False)

    assert planned[DAYS.index(track)].sets[0].load.explanation == line


# Section 11.2, the rows that rewrite a routine: lift, its new cycle and week, main sets.
FOUR_LIFTS = [
    (PRESS, 1, 2, "42.5 / 47.5 / 55"),
    (DEADLIFT, 1, 2, "112.5 / 127.5 / 145"),
    (SQUAT, 1, 2, "87.5 / 100 / 112.5"),
    (PRESS, 1, 3, "45 / 50 / 57.5"),
    (BENCH, 1, 2, "67.5 / 75 / 85"),
    (PRESS, 1, 4, "25 / 30 / 35"),
    (SQUAT, 1, 3, "92.5 / 105 / 117.5"),
    (PRESS, 2, 1, "40 / 47.5 / 52.5"),
]


def test_four_lifts_moving_separately_each_rewrite_only_their_own_routine() -> None:
    maxes = {PRESS: 60, DEADLIFT: 160, BENCH: 95, SQUAT: 125}
    state = initial_state(
        FIVE_THREE_ONE,
        {slug: direct_training_max(Weight(tm, Unit.KG)) for slug, tm in maxes.items()},
        OPENED,
    )
    before = exercises(state)
    for slug, cycle, week, loads in FOUR_LIFTS:
        state = at(state, slug, cycle, week)
        if cycle == 2:
            tm = Explained(Weight("62.5", Unit.KG), "Cycle complete: TM 60 -> 62.5 kg")
            press = replace(state.track(slug), training_max=tm, first_stage_tm=tm.weight)
            state = with_track(state, press)
        after = exercises(state)

        changed = [new for old, new in zip(before, after, strict=True) if new != old]
        assert [(one.track, one.cycle, one.week) for one in changed] == [(slug, cycle, week)]
        main = [one.load.weight.digits for one in changed[0].sets if one.role is SetRole.MAIN]
        assert " / ".join(main) == loads
        before = after
