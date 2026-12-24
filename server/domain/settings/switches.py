from dataclasses import asdict, dataclass

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from server.domain.settings.models import AccountSettings


@dataclass(frozen=True)
class Switches:
    """Off for a new account: whatever writes without asking is switched on by the user."""

    automatic: bool = False
    mcp_writes: bool = False
    paused: bool = False


def read_switches(session: Session, account_id: int) -> Switches:
    row = session.get(AccountSettings, account_id)
    if row is None:
        return Switches()
    return Switches(automatic=row.automatic, mcp_writes=row.mcp_writes, paused=row.paused)


def replace_switches(session: Session, account_id: int, switches: Switches) -> None:
    values = asdict(switches)
    # One statement, because two requests can both find no row.
    session.execute(
        insert(AccountSettings)
        .values(account_id=account_id, **values)
        .on_conflict_do_update(index_elements=[AccountSettings.account_id], set_=values)
    )
