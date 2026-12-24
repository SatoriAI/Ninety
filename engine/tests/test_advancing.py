"""Section 11.2 as one trace, and the properties of `advance`."""

from dataclasses import dataclass, replace
from random import Random

from hypothesis import given, settings
from hypothesis import strategies as st
from test_plan_tables import BENCH, DAYS, DEADLIFT, PRESS, SQUAT, at
from test_program_format import GZCLP
from workouts import KG_PREFS, complete, day, new_state, quote, workout

from ninety_engine.codec import from_json, to_json
from ninety_engine.core import advance, plan, skip
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.plans import Advance, Held, SetRole
from ninety_engine.prefs import default_prefs
from ninety_engine.program import ProgramDefinition, TrackSlug
from ninety_engine.state import (
    LoggedExercise,
    LoggedSet,
    Outcome,
    ProgramState,
    SetKind,
    TrackState,
    WeekResult,
    WorkoutResult,
)
from ninety_engine.validating import validate_state
from ninety_engine.weights import Explained, Unit, Weight

# Section 11.2 row by row: day, lift, the sets behind the event, outcome, the four positions,
# the next lift and the main sets of the routine that is rewritten.
EVENTS = [
    (1, PRESS, "40x5, 45x5, 50x7", "complete", "1.2 1.1 1.1 1.1", DEADLIFT, "42.5 / 47.5 / 55"),
    (
        2,
        DEADLIFT,
        "105x5, 120x5, 135x6",
        "complete",
        "1.2 1.2 1.1 1.1",
        BENCH,
        "112.5 / 127.5 / 145",
    ),
    (4, SQUAT, "80x5, 92.5x5, 105x5", "complete", "1.2 1.2 1.1 1.2", BENCH, "87.5 / 100 / 112.5"),
    (8, PRESS, "42.5x3, 47.5x3, 55x5", "complete", "1.3 1.2 1.1 1.2", BENCH, "45 / 50 / 57.5"),
    (9, BENCH, "62.5x5, 70x5", "partial", "1.3 1.2 1.1 1.2", BENCH, None),
    (
        11,
        BENCH,
        "62.5x5, 70x5, 80x3",
        "complete_missed",
        "1.3 1.2 1.2 1.2",
        DEADLIFT,
        "67.5 / 75 / 85",
    ),
    (11, BENCH, "62.5x5, 70x5, 80x3", "stale", "1.3 1.2 1.2 1.2", DEADLIFT, None),
    (15, PRESS, "45x5, 50x3, 57.5x4", "complete", "1.4 1.2 1.2 1.2", DEADLIFT, "25 / 30 / 35"),
    (16, SQUAT, None, "skipped", "1.4 1.2 1.2 1.3", DEADLIFT, "92.5 / 105 / 117.5"),
    (22, PRESS, "25x5, 30x5, 35x5", "complete", "2.1 1.2 1.2 1.3", DEADLIFT, "40 / 47.5 / 52.5"),
]


def direct(tm: int) -> Explained:
    return Explained(Weight(tm, Unit.KG), f"TM {tm} kg, entered directly")


def entry(
    slug: TrackSlug, tm: Explained, cycle: int, week: int, on: int, *results: WeekResult
) -> TrackState:
    return TrackState(slug, tm, cycle, 1, week, results, day(on), tm.weight)


MISSED = quote(3, "80", 3, 5)
PRESS_1, PRESS_2 = complete(1, "50", 7, 5), complete(2, "55", 5, 3)
SQUAT_1 = complete(1, "105", 5, 5)
# What each event leaves of the track it is about.
AFTER = [
    entry(PRESS, direct(60), 1, 2, 1, PRESS_1),
    entry(DEADLIFT, direct(160), 1, 2, 2, complete(1, "135", 6, 5)),
    entry(SQUAT, direct(125), 1, 2, 4, SQUAT_1),
    entry(PRESS, direct(60), 1, 3, 8, PRESS_1, PRESS_2),
    None,
    entry(BENCH, direct(95), 1, 2, 11, WeekResult(1, Outcome.COMPLETE_MISSED, MISSED, MISSED)),
    None,
    entry(PRESS, direct(60), 1, 4, 15, PRESS_1, PRESS_2, complete(3, "57.5", 4, 1)),
    entry(SQUAT, direct(125), 1, 3, 16, SQUAT_1, WeekResult(2, Outcome.SKIPPED)),
    entry(
        PRESS,
        Explained(
            Weight("62.5", Unit.KG), "AMRAP 4 reps at 57.5 kg; cycle complete: TM 60 -> 62.5 kg"
        ),
        2,
        1,
        22,
    ),
]


# The last row, by section 9.3: the progression line is the second one.
CYCLE_2_NOTE = """
Cycle 2, week 1
AMRAP 4 reps at 57.5 kg; cycle complete: TM 60 -> 62.5 kg
TM 62.5 kg x 65% = 40.625 -> 40 kg
TM 62.5 kg x 75% = 46.875 -> 47.5 kg
TM 62.5 kg x 85% = 53.125 -> 52.5 kg
Last main set 5+ (AMRAP)
"""


def test_the_ten_events_of_section_11_2_move_only_their_own_lift() -> None:
    state = new_state({PRESS: 60, DEADLIFT: 160, BENCH: 95, SQUAT: 125})
    for event, after in zip(EVENTS, AFTER, strict=True):
        on, lift, sets, outcome, positions, following, main = event
        if sets is None:
            advanced = skip(FIVE_THREE_ONE, state, KG_PREFS, lift, day(on))
        else:
            advanced = advance(FIVE_THREE_ONE, state, KG_PREFS, workout(sets, lift, on))

        (verdict,) = advanced.verdicts
        assert verdict.track == lift
        line = "2 of 3 main sets logged: bench press stays in week 1"
        assert verdict.explanation == (line if outcome == "partial" else None)
        if after is None:
            assert (advanced.reason, verdict.held) == (Held(outcome), Held(outcome))
            assert advanced.state is state
            assert advanced.plans == ()
        else:
            assert (advanced.advanced, advanced.reason) == (True, None)
            assert verdict.outcome is Outcome(outcome)
            assert advanced.state.tracks == tuple(
                after if track.track == lift else track for track in state.tracks
            )
            assert validate_state(FIVE_THREE_ONE, advanced.state) == ()
            (routine,) = advanced.plans
            assert routine in plan(FIVE_THREE_ONE, advanced.state, KG_PREFS)
            assert str(routine.session) == lift
            loads = [s.load.weight.digits for s in routine.exercises[0].sets if s.role is MAIN]
            assert " / ".join(loads) == main
            if positions.startswith("2.1"):
                assert "\n".join(routine.exercises[0].note) == CYCLE_2_NOTE.strip()
        state = advanced.state
        now = {track.track: (track.cycle, track.week) for track in state.tracks}
        assert " ".join(f"{cycle}.{week}" for cycle, week in now.values()) == positions
        assert min(DAYS, key=lambda slug: now[slug]) == following


MAIN = SetRole.MAIN


def test_a_miss_of_the_trace_drops_the_bench_when_it_leaves_week_4() -> None:
    state = new_state(dict.fromkeys(DAYS, 95))
    for on, sets in enumerate(
        ("62.5x5, 70x5, 80x3", "67.5x3, 75x3, 85x5", "70x5, 80x3, 90x2", "37.5x5, 47.5x5, 57.5x5"),
        start=1,
    ):
        assert state.track(BENCH).training_max == direct(95)
        state = advance(FIVE_THREE_ONE, state, KG_PREFS, workout(sets, on=on)).state

    assert state.track(BENCH).training_max == Explained(
        Weight("85.5", Unit.KG), "Missed: 3 of 5 reps at 80 kg; TM 95 x 90% = 85.5 kg"
    )


# Properties, on both programs.


@dataclass(frozen=True)
class Case:
    program: ProgramDefinition
    state: ProgramState
    done: WorkoutResult

    def advanced(self, state: ProgramState | None = None) -> Advance:
        prefs = default_prefs(self.program, self.unit)
        return advance(self.program, state or self.state, prefs, self.done)

    @property
    def unit(self) -> Unit:
        return self.state.tracks[0].training_max.weight.unit


@st.composite
def cases(draw: st.DrawFn) -> Case:
    """A program at any position, some workouts and skips on, and one more workout: near its
    plan, with sets left out, repeated, lighter, heavier, of any kind and any reps."""
    program = draw(st.sampled_from([FIVE_THREE_ONE, GZCLP]))
    unit = draw(st.sampled_from(Unit))
    prefs = default_prefs(program, unit)
    slugs = [track.slug for track in program.tracks]
    maxes = {slug: draw(st.integers(1, 300)) for slug in slugs}
    state = new_state(maxes, unit, program)
    if program is FIVE_THREE_ONE:
        for slug in slugs:
            state = at(state, slug, draw(st.integers(1, 3)), draw(st.integers(1, 4)))
    for on in range(1, draw(st.integers(0, 2)) + 1):
        if draw(st.booleans()):
            state = skip(program, state, prefs, draw(st.sampled_from(slugs)), day(on)).state
        else:
            state = advance(program, state, prefs, draw(near_plan(program, state, on))).state
    return Case(program, state, draw(near_plan(program, state, draw(st.integers(0, 4)))))


@st.composite
def near_plan(
    draw: st.DrawFn, program: ProgramDefinition, state: ProgramState, on: int
) -> WorkoutResult:
    unit = state.tracks[0].training_max.weight.unit
    routine = draw(st.sampled_from(plan(program, state, default_prefs(program, unit))))
    careful = draw(st.booleans())
    exercises = []
    for planned in routine.exercises:
        sets = []
        for one in planned.sets:
            weight = one.load.weight.in_kg()
            if careful:
                reps = one.reps + draw(st.integers(-1, 2))
                sets.append(LoggedSet(weight, reps))
                continue
            shifted = draw(st.sampled_from([weight, weight.percent(97), weight.percent(105), None]))
            reps_or_none = draw(st.none() | st.integers(0, 12))
            logged = LoggedSet(shifted, reps_or_none, draw(st.sampled_from(SetKind)))
            sets += [logged] * draw(st.integers(0, 2))
        exercises.append(LoggedExercise(planned.lift, tuple(sets)))
    session = draw(st.sampled_from([routine.session] * 9 + [None]))
    return WorkoutResult(session, day(on), tuple(exercises))


@settings(max_examples=40, deadline=None)
@given(cases())
def test_advancing_twice_with_one_workout_is_advancing_once(case: Case) -> None:
    once = case.advanced()
    twice = case.advanced(once.state)

    moved = {verdict.track for verdict in once.verdicts if verdict.outcome}
    assert twice.state is once.state
    assert twice.plans == ()
    assert {v.track for v in twice.verdicts if v.held is Held.STALE} >= moved


@settings(max_examples=60, deadline=None)
@given(cases())
def test_a_track_moves_at_most_one_week_and_a_held_one_stays_identical(case: Case) -> None:
    advanced = case.advanced()

    assert validate_state(case.program, advanced.state) == ()
    outcomes = {verdict.track: verdict.outcome for verdict in advanced.verdicts}
    for before, after in zip(case.state.tracks, advanced.state.tracks, strict=True):
        if outcomes.get(before.track) is None:
            assert after is before
            continue
        definition = next(one for one in case.program.tracks if one.slug == before.track)
        last = before.week == len(definition.stages[before.stage - 1].weeks)
        following = (before.cycle + 1, 1) if last else (before.cycle, before.week + 1)
        assert (after.cycle, after.week) == following
        assert after.opened_at == case.done.started_at
    if not advanced.advanced:
        assert advanced.state is case.state
    changed = {r.session for r in advanced.plans}
    prefs = default_prefs(case.program, case.unit)
    before_all = plan(case.program, case.state, prefs)
    after_all = plan(case.program, advanced.state, prefs)
    differing = [new for old, new in zip(before_all, after_all, strict=True) if new != old]
    assert changed == {routine.session for routine in differing}
    assert list(advanced.plans) == differing


@settings(max_examples=40, deadline=None)
@given(cases(), st.randoms(use_true_random=False))
def test_the_order_of_exercises_and_of_tracks_does_not_matter(case: Case, random: Random) -> None:
    exercises = random.sample(case.done.exercises, len(case.done.exercises))
    tracks = random.sample(case.state.tracks, len(case.state.tracks))
    shuffled = Case(
        case.program,
        replace(case.state, tracks=tuple(tracks)),
        replace(case.done, exercises=tuple(exercises)),
    )

    one, other = case.advanced(), shuffled.advanced()

    assert (one.plans, one.verdicts) == (other.plans, other.verdicts)
    for track in one.state.tracks:
        assert other.state.track(track.track) == track


@settings(max_examples=40, deadline=None)
@given(cases())
def test_logged_sets_stay_in_kilograms_and_the_rest_in_the_users_unit(case: Case) -> None:
    advanced = case.advanced()

    for track in advanced.state.tracks:
        assert track.training_max.weight.unit is track.first_stage_tm.unit is case.unit
        for result in track.results:
            for one in (result.amrap, result.missed):
                assert one is None or one.weight.unit is Unit.KG
    for routine in advanced.plans:
        for exercise in routine.exercises:
            assert all(one.load.weight.unit is case.unit for one in exercise.sets)
    if case.unit is Unit.KG:
        assert "lb" not in repr(advanced)
    assert from_json(Advance, to_json(advanced)) == advanced
