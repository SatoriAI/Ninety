"""The programs Ninety offers, and the training maxes that show one to somebody without any."""

from collections.abc import Mapping

from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.program import ProgramDefinition, TrackSlug, Week
from ninety_engine.weights import Unit, Weight

# By slug, in the order they are listed.
PROGRAMS: dict[str, ProgramDefinition] = {FIVE_THREE_ONE.slug: FIVE_THREE_ONE}

# By slug. A verdict is stored with the slug alone, and a slug means one lift in every program.
TRACK_NAMES: dict[str, str] = {
    track.slug: track.name for program in PROGRAMS.values() for track in program.tracks
}

# A round number in each unit, not one converted from the other.
SAMPLE_TRAINING_MAXES: dict[str, dict[Unit, dict[str, str]]] = {
    FIVE_THREE_ONE.slug: {
        Unit.KG: {
            "overhead_press": "45",
            "deadlift": "130",
            "bench_press": "75",
            "squat": "110",
        },
        Unit.LB: {
            "overhead_press": "100",
            "deadlift": "285",
            "bench_press": "165",
            "squat": "240",
        },
    }
}


def sample_training_maxes(program: ProgramDefinition, unit: Unit) -> Mapping[TrackSlug, Weight]:
    amounts = SAMPLE_TRAINING_MAXES[program.slug][unit]
    return {track.slug: Weight(amounts[track.slug], unit) for track in program.tracks}


def first_weeks(program: ProgramDefinition) -> tuple[Week, ...]:
    """The weeks of the first cycle: every track starts in its first stage."""
    return program.tracks[0].stages[0].weeks
