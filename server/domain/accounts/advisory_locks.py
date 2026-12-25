"""Locks that are held while Hevy answers. No transaction may be open then, so they belong to a
connection, and Postgres lets go of them when it ends: also when this process dies."""

from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import timedelta

from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import OperationalError

# How long a lock can keep others out when its machine is gone and nobody closed the connection.
# Longer than what is done under one takes.
ABANDONED_AFTER = timedelta(minutes=2)
TRY = "SELECT pg_try_advisory_lock{shared}(hashtextextended(:name, 0))"
UNLOCK = "SELECT pg_advisory_unlock{shared}(hashtextextended(:name, 0))"


@contextmanager
def try_advisory_lock(engine: Engine, name: str, *, shared: bool = False) -> Iterator[Connection]:
    """`Taken` when somebody else has the lock, or waits for it. A shared one is only kept from
    whoever wants it alone."""
    kind = "_shared" if shared else ""
    connection = engine.connect()
    locked = False
    try:
        # Outside a transaction, because inside one `idle_session_timeout` does not count.
        connection.execution_options(isolation_level="AUTOCOMMIT")
        locked = connection.scalar(text(TRY.format(shared=kind)), {"name": name}) is True
        if locked:
            # Its place in the pool is given back: a slow Hevy must not use up the connections that
            # every other request needs. Closing it then ends the connection.
            connection.detach()
    finally:
        if not locked:
            connection.close()
    if not locked:
        raise Taken
    with connection:
        connection.execute(
            text("SELECT set_config('idle_session_timeout', :milliseconds, false)"),
            {"milliseconds": str(ABANDONED_AFTER // timedelta(milliseconds=1))},
        )
        try:
            yield connection
        finally:
            # Closing would do, but only a moment later, and whoever comes next would have to wait.
            # The connection can be gone already, and the lock with it.
            if not connection.invalidated:
                with suppress(OperationalError):
                    connection.execute(text(UNLOCK.format(shared=kind)), {"name": name})


class Taken(Exception):
    pass
