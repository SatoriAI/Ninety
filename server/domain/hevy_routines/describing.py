"""What a planned routine is in Hevy."""

from collections.abc import Mapping

from ninety_engine.core import to_hevy_kg
from ninety_engine.plans import RoutinePlan, SetRole
from ninety_engine.program import ProgramDefinition

from server.hevy.contents import ExerciseContent, RoutineContent, SetContent


def name_of(definition: ProgramDefinition, plan: RoutinePlan) -> str:
    return next(one.name for one in definition.sessions if one.slug == plan.session)


def describe(
    plan: RoutinePlan, title: str, folder_id: int, templates: Mapping[str, str]
) -> RoutineContent:
    """Section 2 of the rules for the types of the sets, 7.4 for the weights, 9.3 for the note. Hevy
    has no type for an AMRAP set: the note says which one it is."""
    return RoutineContent(
        title=title,
        folder_id=folder_id,
        exercises=tuple(
            ExerciseContent(
                template_id=templates[exercise.lift],
                note="\n".join(exercise.note),
                sets=tuple(
                    SetContent(
                        type="warmup" if one.role is SetRole.WARMUP else "normal",
                        weight=to_hevy_kg(one.load.weight),
                        reps=one.reps,
                    )
                    for one in exercise.sets
                ),
            )
            for exercise in plan.exercises
        ),
    )
