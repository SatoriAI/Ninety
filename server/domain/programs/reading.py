from dataclasses import dataclass

from ninety_engine.codec import from_json
from ninety_engine.prefs import UserPrefs
from ninety_engine.program import ProgramDefinition
from ninety_engine.state import ProgramState
from ninety_engine.validating import validate_prefs, validate_state
from sqlalchemy.orm import Session

from server.domain.programs.catalogue import PROGRAMS
from server.domain.programs.models import Program


class BrokenProgram(Exception):
    """What is stored cannot be gone on from. It is our fault and never the user's, so it is not a
    `ValueError`, which is how the engine refuses what was asked. It names fields and no value."""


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
    definition = PROGRAMS[row.program]
    try:
        state = from_json(ProgramState, row.state)
        prefs = from_json(UserPrefs, row.preferences)
    except ValueError:
        # Its message can quote what is stored.
        raise BrokenProgram("The stored program has another form") from None
    problems = (*validate_state(definition, state), *validate_prefs(definition, prefs))
    if problems:
        wrong = ", ".join(problem.where for problem in problems)
        raise BrokenProgram(f"The stored program breaks its definition at {wrong}")
    return CurrentProgram(
        definition=definition,
        state=state,
        prefs=prefs,
        demo=row.demo,
        version=row.version,
    )
