from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from server.config.settings import Settings


def session_factory(settings: Settings) -> sessionmaker[Session]:
    """One per process: it owns the connection pool. Connects on first use, not here."""
    engine = create_engine(
        settings.database_url.get_secret_value(),
        # A database restart leaves dead connections in the pool, and the next request gets one.
        pool_pre_ping=True,
        # An error message otherwise carries the row it was about, and that would reach the log.
        hide_parameters=True,
    )
    return sessionmaker(engine)
