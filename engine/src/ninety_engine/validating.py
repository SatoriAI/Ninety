"""Checks a definition, preferences and a state before the core trusts them.

Each check looks at the types first, because a value read from outside is not held to the
annotations. The rules are applied only once every type is right."""

from collections.abc import Collection, Iterator
from dataclasses import dataclass, fields, is_dataclass
from types import UnionType
from typing import Literal, NewType, TypeAliasType, Union, get_args, get_origin, get_type_hints

from ninety_engine.prefs import UserPrefs
from ninety_engine.program import (
    AddIncrements,
    FromFirstStage,
    Prescription,
    ProgramDefinition,
    Reestimate,
    ScaleTo,
    StageMove,
    Step,
    Track,
    WarmupRule,
    Week,
)
from ninety_engine.state import Outcome, ProgramState, QuotedSet, TrackState, WeekResult
from ninety_engine.weights import Unit, Weight

# The limits of a bar and its plates (section 7.1). Together they bound the loads that
# `round_load` goes through: at most `MOST_PLATE_WEIGHT / 0.01`, for each plate size.
MOST_PLATE_SIZES = 12
MOST_PLATE_WEIGHT = 100
MOST_DECIMAL_PLACES = 2


@dataclass(frozen=True)
class Problem:
    """`where` is the path of the offending field, such as `tracks.squat.stages.1.weeks.2`."""

    where: str
    message: str


def validate_program(program: ProgramDefinition) -> tuple[Problem, ...]:
    """Every problem in a definition; empty when the core can interpret it."""
    return tuple(_type_problems(program, ProgramDefinition)) or tuple(_program_problems(program))


def validate_prefs(program: ProgramDefinition, prefs: UserPrefs) -> tuple[Problem, ...]:
    """Every problem in preferences meant for `program`, itself valid; empty when they can be
    planned with."""
    return tuple(_type_problems(prefs, UserPrefs)) or tuple(_prefs_problems(program, prefs))


def validate_state(program: ProgramDefinition, state: ProgramState) -> tuple[Problem, ...]:
    """Every problem in a state meant for `program`, itself valid; empty when the core can go
    on from it. A state of another program or revision has only that problem."""
    return tuple(_type_problems(state, ProgramState)) or tuple(_state_problems(program, state))


def _type_problems(value: object, hint: object, where: str = "") -> Iterator[Problem]:
    """Compares a value with its annotation, down to the last field."""
    if isinstance(hint, TypeAliasType):
        hint = hint.__value__
    if isinstance(hint, NewType):
        hint = hint.__supertype__
    # `X | None` is a `Union`, not a `UnionType`, when X is a `NewType`.
    if get_origin(hint) in (Union, UnionType):
        options = [tuple(_type_problems(value, option, where)) for option in get_args(hint)]
        if all(options):
            # The option that got furthest is the one that was meant.
            yield from max(options, key=lambda problems: len(problems[0].where))
    elif get_origin(hint) is Literal:
        if value not in get_args(hint):
            yield Problem(where, f"is {get_args(hint)[0]!r}")
    elif get_origin(hint) is tuple:
        if not isinstance(value, tuple):
            yield Problem(where, f"is a tuple, not {type(value).__name__}")
            return
        for number, item in enumerate(value, start=1):
            slug = getattr(item, "slug", getattr(item, "track", None))
            step = slug if isinstance(slug, str) else number
            yield from _type_problems(item, get_args(hint)[0], f"{where}.{step}")
    else:
        assert isinstance(hint, type), f"No check for a field annotated {hint!r}"
        if not isinstance(value, hint) or (hint is int and isinstance(value, bool)):
            yield Problem(where, f"is {hint.__name__}, not {type(value).__name__}")
        elif is_dataclass(value):
            hints = get_type_hints(hint)
            for field in fields(value):
                here = f"{where}.{field.name}".lstrip(".")
                yield from _type_problems(getattr(value, field.name), hints[field.name], here)


def _program_problems(program: ProgramDefinition) -> Iterator[Problem]:
    rule = program.training_max
    if not rule.ratios or not all(1 <= ratio <= 100 for ratio in rule.ratios):
        yield Problem("training_max.ratios", "needs at least one ratio, each from 1 to 100")
    if rule.grid and not _one_per_unit(rule.grid):
        yield Problem("training_max.grid", "is empty or has one positive weight per unit")
    if rule.estimate_max_reps is not None and rule.estimate_max_reps < 2:
        yield Problem("training_max.estimate_max_reps", "is 2 or more, or None")
    if program.completion.tolerance.unit is not Unit.KG:
        yield Problem("completion.tolerance", "is in kilograms, like a logged weight")
    if program.revision < 1:
        yield Problem("revision", "counts from 1")
    if not program.supplementals or _repeats(program.supplementals):
        yield Problem("supplementals", "needs at least one variant, each named once")
    slugs = [track.slug for track in program.tracks]
    if not slugs or _repeats(slugs):
        yield Problem("tracks", "needs at least one track, each slug once")
    for track in program.tracks:
        yield from _track_problems(program, track)
    if not program.sessions or _repeats([session.slug for session in program.sessions]):
        yield Problem("sessions", "needs at least one session, each slug once")
    scheduled = [slug for session in program.sessions for slug in session.tracks]
    if sorted(scheduled) != sorted(slugs):
        yield Problem("sessions", "every track belongs to exactly one session")
    lifts = {track.slug: track.lift for track in program.tracks}
    for session in program.sessions:
        if _repeats([lifts.get(slug, slug) for slug in session.tracks]):
            yield Problem(f"sessions.{session.slug}", "trains one lift in two tracks")


def _track_problems(program: ProgramDefinition, track: Track) -> Iterator[Problem]:
    where = f"tracks.{track.slug}"
    if not _one_per_unit(track.increments):
        yield Problem(f"{where}.increments", "needs one positive weight per unit")
    if not track.stages:
        yield Problem(f"{where}.stages", "needs at least one stage")
    for number, stage in enumerate(track.stages, start=1):
        here = f"{where}.stages.{number}"
        if not any(week.judged for week in stage.weeks):
            yield Problem(f"{here}.weeks", "needs at least one judged week")
        for week_number, week in enumerate(stage.weeks, start=1):
            week_where = f"{here}.weeks.{week_number}"
            variants = [supplemental.variant for supplemental in week.supplemental]
            if _repeats(variants) or not set(variants) <= set(program.supplementals):
                yield Problem(week_where, "names an unknown supplemental variant, or one twice")
            extra = [sets for supplemental in week.supplemental for sets in supplemental.sets]
            if not week.main or not all(map(_is_valid, (*week.main, *week.warmup, *extra))):
                yield Problem(week_where, "needs main sets, each 1-100 percent, reps and times 1+")
        rule = stage.progression
        for name, step in (
            ("complete", rule.complete),
            ("missed", rule.missed),
            ("skipped", rule.skipped),
        ):
            if not _step_is_valid(step, is_last=number == len(track.stages)):
                yield Problem(f"{here}.progression.{name}", "has a change the core cannot apply")


def _step_is_valid(step: Step, *, is_last: bool) -> bool:
    match step.tm:
        case ScaleTo(percent) | Reestimate(percent):
            amount_fits = 1 <= percent <= 100
        case AddIncrements(count) | FromFirstStage(count):
            amount_fits = count != 0
        case _:
            amount_fits = True
    return amount_fits and not (is_last and step.stage is StageMove.NEXT)


def _is_valid(sets: Prescription) -> bool:
    return 1 <= sets.percent <= 100 and sets.reps >= 1 and sets.times >= 1


def _one_per_unit(weights: tuple[Weight, ...]) -> bool:
    units = [weight.unit for weight in weights]
    covered = set(units) == set(Unit)
    return covered and not _repeats(units) and all(weight.amount > 0 for weight in weights)


def _repeats(items: Collection[object]) -> bool:
    return len(set(items)) != len(items)


def equipment_problems(prefs: UserPrefs) -> Iterator[Problem]:
    """What makes a bar and its plates impossible to round to, or too long to search."""
    if prefs.bar.amount <= 0:
        yield Problem("bar", "weighs more than zero")
    if prefs.bar.decimal_places > MOST_DECIMAL_PLACES:
        yield Problem("bar", f"has at most {MOST_DECIMAL_PLACES} decimal places")
    if not prefs.plates:
        yield Problem("plates", "needs at least one plate")
    weights = [plate.weight for plate in prefs.plates]
    if any(weight.unit is not prefs.unit or weight.amount <= 0 for weight in weights):
        yield Problem("plates", "each weighs more than zero, in the unit of the bar")
    if any(weight.amount > MOST_PLATE_WEIGHT for weight in weights):
        yield Problem("plates", f"each weighs at most {MOST_PLATE_WEIGHT}")
    if any(weight.decimal_places > MOST_DECIMAL_PLACES for weight in weights):
        yield Problem("plates", f"each has at most {MOST_DECIMAL_PLACES} decimal places")
    if len(weights) > MOST_PLATE_SIZES:
        yield Problem("plates", f"has at most {MOST_PLATE_SIZES} sizes")


def _prefs_problems(program: ProgramDefinition, prefs: UserPrefs) -> Iterator[Problem]:
    yield from equipment_problems(prefs)
    if _repeats([plate.weight for plate in prefs.plates]):
        yield Problem("plates", "lists a denomination twice")
    if any(plate.pairs is not None and plate.pairs < 1 for plate in prefs.plates):
        yield Problem("plates", "a counted plate has at least one pair")
    if prefs.tm_ratio not in program.training_max.ratios:
        yield Problem("tm_ratio", "is not a ratio this program offers")
    if program.warmup is WarmupRule.ALWAYS and not prefs.warmup:
        yield Problem("warmup", "cannot be turned off in this program")
    if prefs.supplemental not in program.supplementals:
        yield Problem("supplemental", "is not a variant this program offers")


def _state_problems(program: ProgramDefinition, state: ProgramState) -> Iterator[Problem]:
    if state.program != program.slug:
        yield Problem("program", f"is not {program.slug}")
        return
    if state.revision != program.revision:
        yield Problem("revision", f"is not {program.revision}, the revision of this definition")
        return
    definitions = {track.slug: track for track in program.tracks}
    if sorted(track.track for track in state.tracks) != sorted(definitions):
        yield Problem("tracks", "needs exactly one entry for every track of the program")
    weights = [w for t in state.tracks for w in (t.training_max.weight, t.first_stage_tm)]
    if len({weight.unit for weight in weights}) > 1:
        yield Problem("tracks", "has training maxes in two units")
    for track in state.tracks:
        if track.track in definitions:
            yield from _track_state_problems(definitions[track.track], track)


def _track_state_problems(definition: Track, track: TrackState) -> Iterator[Problem]:
    where = f"tracks.{track.track}"
    if track.training_max.weight.amount <= 0:
        yield Problem(f"{where}.training_max", "is above zero")
    if track.first_stage_tm.amount <= 0:
        yield Problem(f"{where}.first_stage_tm", "is above zero")
    if track.opened_at.utcoffset() is None:
        yield Problem(f"{where}.opened_at", "needs a timezone")
    if track.cycle < 1:
        yield Problem(f"{where}.cycle", "counts from 1")
    if not 1 <= track.stage <= len(definition.stages):
        yield Problem(f"{where}.stage", "is not a stage of this track")
        return
    weeks = definition.stages[track.stage - 1].weeks
    if not 1 <= track.week <= len(weeks):
        yield Problem(f"{where}.week", "is not a week of this stage")
        return
    left = [number for number, week in enumerate(weeks[: track.week - 1], start=1) if week.judged]
    if [result.week for result in track.results] != left:
        yield Problem(f"{where}.results", "needs one per judged week already left, in order")
        return
    for number, result in enumerate(track.results, start=1):
        for message in _result_problems(weeks[result.week - 1], result):
            yield Problem(f"{where}.results.{number}", message)


def _result_problems(week: Week, result: WeekResult) -> Iterator[str]:
    """A week counted by hand quotes nothing; one judged on its sets quotes what it must."""
    sets = [prescribed for prescribed in week.main for _ in range(prescribed.times)]
    amrap, missed = result.amrap, result.missed
    quotes = [quote for quote in (amrap, missed) if quote is not None]
    if not all(_quotes_a_set(quote, sets) for quote in quotes):
        yield "quotes a set that does not match a main set of its week, in kilograms"
    if quotes and result.outcome is Outcome.SKIPPED:
        yield "is skipped, so it quotes no sets"
    elif quotes and (missed is not None) != (result.outcome is Outcome.COMPLETE_MISSED):
        yield "quotes a missed set exactly when reps were missed"
    if missed is not None and missed.reps >= missed.prescribed_reps:
        yield "quotes a missed set that has its reps"
    if quotes and (amrap is not None) != sets[-1].amrap:
        yield "quotes the AMRAP set exactly when the week ends with one"
    if amrap is not None and amrap.position != len(sets):
        yield "quotes an AMRAP set that is not the last main set"
    if amrap is not None and missed is None and amrap.reps < amrap.prescribed_reps:
        yield "quotes an AMRAP set short of its reps and no missed set"
    if amrap and missed and amrap.position == missed.position and amrap != missed:
        yield "quotes one set twice with different values"


def _quotes_a_set(quote: QuotedSet, sets: list[Prescription]) -> bool:
    return (
        quote.weight.unit is Unit.KG
        and quote.reps >= 0
        and 1 <= quote.position <= len(sets)
        and quote.prescribed_reps == sets[quote.position - 1].reps
    )
