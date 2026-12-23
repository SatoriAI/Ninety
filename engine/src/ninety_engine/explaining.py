"""The text beside the numbers: the line of a weight and the note of an exercise (section 9)."""

from collections.abc import Iterable

from ninety_engine.plans import SetPlan, SetRole
from ninety_engine.prefs import UserPrefs
from ninety_engine.rounding import round_load
from ninety_engine.state import TrackState
from ninety_engine.weights import Explained, Weight

# Longer lines wrap badly on a phone (section 9.3).
MOST_LINE_LENGTH = 80


def explained_load(tm: Weight, percent: int, prefs: UserPrefs) -> Explained:
    """`TM x percent / 100`, rounded once to a loadable weight, with its line (section 9.1)."""
    exact = tm.percent(percent)
    load = round_load(exact, prefs)
    step = "" if load == exact else f"{exact.digits} -> "
    raised = " (bar)" if exact < prefs.bar else ""
    return Explained(load, f"TM {tm} x {percent}% = {step}{load}{raised}")


def note(track: TrackState, sets: Iterable[SetPlan]) -> tuple[str, ...]:
    """The pinned note of a track's session (section 9.3). A line over the limit is refused:
    dropping or cutting one would hide a calculation."""
    planned = tuple(sets)
    main = [one for one in planned if one.role is SetRole.MAIN]
    supplemental = [one for one in planned if one.role is SetRole.SUPPLEMENTAL]
    lines = [f"Cycle {track.cycle}, week {track.week}"]
    if track.week == 1:
        lines.append(track.training_max.explanation)
    lines += [one.load.explanation for one in main]
    if main[-1].amrap:
        lines.append(f"Last set {main[-1].reps}+ (AMRAP)")
    # Sets of one weight share its line.
    lines += dict.fromkeys(one.load.explanation for one in supplemental)
    for line in lines:
        if len(line) > MOST_LINE_LENGTH:
            raise ValueError(
                f"The note of {track.track} has a line over {MOST_LINE_LENGTH} characters: {line}"
            )
    return tuple(lines)
