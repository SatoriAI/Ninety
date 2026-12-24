from dataclasses import dataclass

from ninety_engine.codec import from_json
from ninety_engine.prefs import UserPrefs
from ninety_engine.program import ProgramDefinition
from ninety_engine.state import ProgramState
from sqlalchemy.orm import Session

from server.domain.programs.catalogue import PROGRAMS
from server.domain.programs.models import Program


@dataclass(frozen=True)
class CurrentProgram:
    definition: ProgramDefinition
    state: ProgramState
    prefs: UserPrefs
    demo: bool
    version: int


def read_current_program(session: Session, account_id: int) -> CurrentProgram | None:
    row = session.get(Program, account_id, populate_existing=True)
    if row is None:
        return None
    return CurrentProgram(
        definition=PROGRAMS[row.program],
        state=from_json(ProgramState, row.state),
        prefs=from_json(UserPrefs, row.preferences),
        demo=row.demo,
        version=row.version,
    )
