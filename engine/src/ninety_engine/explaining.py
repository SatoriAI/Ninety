"""The text beside the numbers: the line of a weight and the note of an exercise (section 9)."""

from collections.abc import Sequence

from ninety_engine.prefs import UserPrefs
from ninety_engine.program import Lighter, Prescription, TrackSlug
from ninety_engine.rounding import quoted, round_load
from ninety_engine.state import TrackState, WeekResult
from ninety_engine.weights import Explained, Unit, Weight

# Longer lines wrap badly on a phone (section 9.3).
MOST_LINE_LENGTH = 80

# Prescribed sets and the weight they share.
type Loaded = tuple[Prescription, Explained]


def explained_load(tm: Weight, percent: int, prefs: UserPrefs) -> Explained:
    """`TM x percent / 100`, rounded once to a loadable weight, with its line (section 9.1)."""
    exact = tm.percent(percent)
    load = round_load(exact, prefs)
    step = "" if load == exact else f"{exact.digits} -> "
    raised = " (bar)" if exact < prefs.bar else ""
    return Explained(load, f"TM {tm} x {percent}% = {step}{load}{raised}")


def refuse_unprintable(track: TrackSlug, line: str) -> None:
    """Every text of section 9 is ASCII on one line."""
    if not (line.isascii() and line.isprintable()):
        raise ValueError(f"A line of {track} is not plain ASCII on one line: {line!a}")


def refuse_unfit(track: TrackSlug, line: str) -> None:
    """A line the note cannot hold is refused: cutting it would hide a calculation."""
    refuse_unprintable(track, line)
    if len(line) > MOST_LINE_LENGTH:
        raise ValueError(
            f"The note of {track} has a line over {MOST_LINE_LENGTH} characters: {line}"
        )


def note(track: TrackState, main: Sequence[Loaded], supplemental: Sequence[Loaded]) -> list[str]:
    """The pinned note of a track's session (section 9.3)."""
    lines = [f"Cycle {track.cycle}, week {track.week}"]
    if track.week == 1:
        lines.append(track.training_max.explanation)
    lines += [load.explanation for sets, load in main for _ in range(sets.times)]
    last, _ = main[-1]
    if last.amrap:
        lines.append(f"Last main set {last.reps}+ (AMRAP)")
    for sets, load in supplemental:
        reps = f"{sets.reps}+ (AMRAP)" if sets.amrap else str(sets.reps)
        lines.append(f"Then {sets.times} x {reps}: {load.explanation}")
    for line in lines:
        refuse_unfit(track.track, line)
    return lines


def not_advanced(track: TrackState, name: str, logged: int, prescribed: int) -> str:
    """Why a workout with too few sets moved nothing (section 9.1)."""
    line = f"{logged} of {prescribed} main sets logged: {name.lower()} stays in week {track.week}"
    refuse_unprintable(track.track, line)
    return line


def manual_change(before: Weight, after: Weight) -> Explained:
    """A training max as the user entered it in place of another (section 9.2)."""
    return Explained(after, f"Manual change: TM {before.digits} -> {after}")


# The beginnings of a training max line (section 9.2); the change of the number follows.


def complete_cause(last: WeekResult, unit: Unit) -> str:
    if last.amrap is None:
        return "Cycle complete: "
    return f"AMRAP {last.amrap.reps} reps at {quoted(last.amrap.weight, unit)}; cycle complete: "


def missed_cause(first: WeekResult, unit: Unit, lighter: Lighter) -> str:
    if (missed := first.missed) is None:
        # The state does not tell these two apart (D18 option b).
        how = "too light or by hand" if lighter is Lighter.MISSED else "counted by hand"
        return f"Missed in week {first.week} ({how}); "
    weight = quoted(missed.weight, unit)
    return f"Missed: {missed.reps} of {missed.prescribed_reps} reps at {weight}; "


def skipped_cause(first: WeekResult) -> str:
    return f"Week {first.week} skipped: "
