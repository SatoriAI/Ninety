import logging

from alembic import context
from sqlalchemy import NullPool, create_engine

from server.config.settings import Settings

# The models are imported for the tables they declare: one not listed is invisible to Alembic.
from server.domain.accounts import models as accounts  # noqa: F401
from server.domain.base import Base
from server.domain.changes import models as changes  # noqa: F401
from server.domain.hevy_routines import models as hevy_routines  # noqa: F401
from server.domain.programs import models as programs  # noqa: F401
from server.domain.proposals import models as proposals  # noqa: F401
from server.domain.settings import models as settings  # noqa: F401
from server.domain.webhooks import models as webhooks  # noqa: F401
from server.domain.workouts import models as workouts  # noqa: F401

logging.basicConfig(level=logging.INFO)

engine = create_engine(Settings().database_url.get_secret_value(), poolclass=NullPool)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
