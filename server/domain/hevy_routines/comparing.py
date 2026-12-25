"""Whether a routine in Hevy is still what Ninety wrote."""

from ninety_engine.plans import RoutinePlan
from ninety_engine.program import ProgramDefinition
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.domain.hevy_routines.creating import title_with_code
from server.domain.hevy_routines.describing import describe, exercises_of, name_of
from server.domain.hevy_routines.models import HevyExercise, HevyRoutine
from server.hevy.api import Routine
from server.hevy.contents import RoutineContent


def holds(routine: Routine, content: RoutineContent) -> bool:
    """Whether writing the content would change nothing that Ninety writes."""
    return (
        routine.folder_id == content.folder_id
        and routine.title == content.title
        and exercises_of(routine) == content.exercises
    )


def holds_plan(
    session: Session,
    account_id: int,
    routine: Routine,
    definition: ProgramDefinition,
    plan: RoutinePlan,
) -> bool:
    known = session.scalars(select(HevyExercise).where(HevyExercise.account_id == account_id))
    templates = {row.lift: row.template_id for row in known}
    planned = describe(plan, name_of(definition, plan), "0", templates)
    return has_title(session, account_id, routine, plan.session, planned.title) and (
        exercises_of(routine) == planned.exercises
    )


def holds_routine(
    session: Session, account_id: int, routine: Routine, slug: str, other: Routine
) -> bool:
    return has_title(session, account_id, routine, slug, other.title) and (
        exercises_of(routine) == exercises_of(other)
    )


def has_title(session: Session, account_id: int, routine: Routine, slug: str, title: str) -> bool:
    """Or the one with the code, which Ninety gives a routine until it is named."""
    row = session.get(HevyRoutine, (account_id, slug))
    return routine.title == title or (
        row is not None and routine.title == title_with_code(title, row.code)
    )
