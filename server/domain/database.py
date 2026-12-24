import psycopg
from sqlalchemy import create_engine, event
from sqlalchemy.engine import ExceptionContext
from sqlalchemy.orm import Session, sessionmaker

from server.config.settings import Settings


def remove_values(context: ExceptionContext) -> None:
    """Rewrite a database error before anyone sees it, because its message can quote a whole row.

    Done where the error is born, so that no log has to remember it: the web server prints the
    traceback of an unhandled error by itself. `orig.diag` still has everything for code to read.
    """
    error = context.original_exception
    sqlstate = constraint = None
    if isinstance(error, psycopg.Error):
        sqlstate, constraint = error.sqlstate, error.diag.constraint_name
        if isinstance(error, psycopg.OperationalError) and sqlstate is None:
            # The connection itself failed: the message has the host and the reason, and no row.
            return
    message = f"SQLSTATE {sqlstate}, constraint {constraint}; the message is hidden"
    error.args = (message,)
    # A conversion error can have been raised from another one that quotes the value too.
    error.__cause__ = error.__context__ = None
    if context.sqlalchemy_exception is not None:
        name = f"{type(error).__module__}.{type(error).__qualname__}"
        context.sqlalchemy_exception.args = (f"({name}) {message}",)


def session_factory(settings: Settings, connections: int = 15) -> sessionmaker[Session]:
    """One per process: it owns the connection pool. Connects on first use, not here."""
    engine = create_engine(
        settings.database_url.get_secret_value(),
        pool_size=connections,
        # As many as `server/api/admission.py` lets in, so the API never needs one more.
        max_overflow=0,
        # A database restart leaves dead connections in the pool, and the next request gets one.
        pool_pre_ping=True,
        # SQLAlchemy adds the parameters to a message by itself; `remove_values` does the rest.
        hide_parameters=True,
    )
    event.listen(engine, "handle_error", remove_values)
    # A closed session otherwise starts again on its next use, and nobody commits that.
    return sessionmaker(engine, close_resets_only=False)
