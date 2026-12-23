"""Checks a definition and preferences before the core trusts them."""

from collections.abc import Collection, Iterator
from dataclasses import dataclass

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
)
from ninety_engine.weights import Unit, Weight


@dataclass(frozen=True)
class Problem:
    """`where` is the path of the offending field, such as `tracks.squat.stages.1.weeks.2`."""

    where: str
    message: str


def validate_program(program: ProgramDefinition) -> tuple[Problem, ...]:
    """Every problem in a definition; empty when the core can interpret it."""
    return tuple(_program_problems(program))


def validate_prefs(program: ProgramDefinition, prefs: UserPrefs) -> tuple[Problem, ...]:
    """Every problem in preferences meant for `program`; empty when they can be planned with."""
    return tuple(_prefs_problems(program, prefs))


def _program_problems(program: ProgramDefinition) -> Iterator[Problem]:
    rule = program.training_max
    if not rule.ratios or not all(1 <= ratio <= 100 for ratio in rule.ratios):
        yield Problem("training_max.ratios", "needs at least one ratio, each from 1 to 100")
    if not _one_per_unit(rule.grid, required=False):
        yield Problem("training_max.grid", "needs at most one positive weight per unit")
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
    if not _one_per_unit(track.increments, required=True):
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
    whole = all(type(number) is int for number in (sets.percent, sets.reps, sets.times))
    return whole and 1 <= sets.percent <= 100 and sets.reps >= 1 and sets.times >= 1


def _one_per_unit(weights: tuple[Weight, ...], *, required: bool) -> bool:
    units = [weight.unit for weight in weights]
    covered = not required or set(units) == set(Unit)
    return covered and not _repeats(units) and all(weight.amount > 0 for weight in weights)


def _repeats(items: Collection[object]) -> bool:
    return len(set(items)) != len(items)


def _prefs_problems(program: ProgramDefinition, prefs: UserPrefs) -> Iterator[Problem]:
    if prefs.bar.amount <= 0:
        yield Problem("bar", "weighs more than zero")
    if not prefs.plates:
        yield Problem("plates", "needs at least one plate")
    weights = [plate.weight for plate in prefs.plates]
    if any(weight.unit is not prefs.unit or weight.amount <= 0 for weight in weights):
        yield Problem("plates", "each weighs more than zero, in the unit of the bar")
    if len(set(weights)) != len(weights):
        yield Problem("plates", "lists a denomination twice")
    if any(plate.pairs is not None and plate.pairs < 1 for plate in prefs.plates):
        yield Problem("plates", "a counted plate has at least one pair")
    if prefs.tm_ratio not in program.training_max.ratios:
        yield Problem("tm_ratio", "is not a ratio this program offers")
    if program.warmup is WarmupRule.ALWAYS and not prefs.warmup:
        yield Problem("warmup", "cannot be turned off in this program")
    if prefs.supplemental not in program.supplementals:
        yield Problem("supplemental", "is not a variant this program offers")
