"""What a planned routine is in Hevy."""

from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal

from ninety_engine.core import to_hevy_kg
from ninety_engine.plans import RoutinePlan, SetRole
from ninety_engine.program import ProgramDefinition

from server.hevy.api import RepRange, Routine, RoutineSet
from server.hevy.contents import ExerciseContent, RepRangeContent, RoutineContent, SetContent


def name_of(definition: ProgramDefinition, plan: RoutinePlan) -> str:
    return next(one.name for one in definition.sessions if one.slug == plan.session)


def describe(
    plan: RoutinePlan, title: str, folder_id: str, templates: Mapping[str, str]
) -> RoutineContent:
    """Section 2 of the rules for the types of the sets, 7.4 for the weights, 9.3 for the note. Hevy
    has no type for an AMRAP set: the note says which one it is."""
    return RoutineContent(
        title=title,
        folder_id=folder_id,
        exercises=tuple(
            ExerciseContent(
                template_id=templates[exercise.lift],
                notes=("\n".join(exercise.note),),
                sets=tuple(
                    SetContent.planned(
                        "warmup" if one.role is SetRole.WARMUP else "normal",
                        to_hevy_kg(one.load.weight),
                        one.reps,
                    )
                    for one in exercise.sets
                ),
            )
            for exercise in plan.exercises
        ),
    )


def exercises_of(routine: Routine) -> tuple[ExerciseContent, ...]:
    """What Hevy holds, as Ninety would write it. Without the rest times and supersets, which it
    does not write."""
    return tuple(
        ExerciseContent(
            template_id=exercise.exercise_template_id,
            notes=tuple(note.content for note in exercise.pinned_notes),
            sets=tuple(map(as_held, exercise.sets)),
        )
        for exercise in routine.exercises
    )


def as_held(one: RoutineSet) -> SetContent:
    return SetContent(
        type=one.type,
        weight_kg=exact(one.weight_kg),
        reps=whole(one.reps),
        rep_range=None if one.rep_range is None else as_range(one.rep_range),
        distance_meters=whole(one.distance_meters),
        duration_seconds=whole(one.duration_seconds),
        custom_metric=exact(one.custom_metric),
    )


def as_range(told: RepRange) -> RepRangeContent | None:
    """None for one that says nothing."""
    if told.start is None and told.end is None:
        return None
    return RepRangeContent(exact(told.start), exact(told.end))


def exact(figure: int | Decimal | None) -> Decimal | None:
    return None if figure is None else Decimal(figure)


def whole(figure: int | Decimal | None) -> int | None:
    """Hevy documents that it reads these out as any number and takes only whole ones. The nearest,
    because a body it refuses would keep the whole routine from coming back."""
    return None if figure is None else int(Decimal(figure).to_integral_value(ROUND_HALF_UP))
