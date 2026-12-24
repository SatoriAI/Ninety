"""Whether a routine in Hevy is still what Ninety wrote."""

from ninety_engine.plans import RoutinePlan
from ninety_engine.program import ProgramDefinition
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.domain.hevy_routines.creating import title_with_code
from server.domain.hevy_routines.describing import describe, name_of
from server.domain.hevy_routines.models import HevyExercise, HevyRoutine
from server.hevy.api import Routine
from server.hevy.contents import RoutineContent


def holds(routine: Routine, content: RoutineContent) -> bool:
    """Whether writing the content would change nothing that Ninety writes."""
    return routine.folder_id == content.folder_id and essence(routine) == wanted(content)


def holds_plan(
    session: Session,
    account_id: int,
    routine: Routine,
    definition: ProgramDefinition,
    plan: RoutinePlan,
) -> bool:
    """Under its title or the one with the code, which Ninety gives a routine until it is named."""
    known = session.scalars(select(HevyExercise).where(HevyExercise.account_id == account_id))
    templates = {row.lift: row.template_id for row in known}
    name = name_of(definition, plan)
    titles = [name]
    if row := session.get(HevyRoutine, (account_id, plan.session)):
        titles.append(title_with_code(name, row.code))
    held = essence(routine)
    return any(held == wanted(describe(plan, title, "0", templates)) for title in titles)


def essence(routine: Routine) -> object:
    """What Ninety writes, and not what it leaves out: Hevy does not document what it puts there."""
    return routine.title, [
        (
            exercise.exercise_template_id,
            [note.content for note in exercise.pinned_notes],
            [(one.type, one.weight_kg, one.reps) for one in exercise.sets],
        )
        for exercise in routine.exercises
    ]


def wanted(content: RoutineContent) -> object:
    return content.title, [
        (
            exercise.template_id,
            [exercise.note],
            [(one.type, one.weight.amount, one.reps) for one in exercise.sets],
        )
        for exercise in content.exercises
    ]
