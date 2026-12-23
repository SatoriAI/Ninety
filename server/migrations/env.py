import logging

from alembic import context
from sqlalchemy import NullPool, create_engine

from server.config.settings import Settings
from server.domain.base import Base

# Imported for the tables they declare: a model that is not listed here is invisible to Alembic.
from server.domain.webhooks import models as webhooks  # noqa: F401

logging.basicConfig(level=logging.INFO)

engine = create_engine(Settings().database_url.get_secret_value(), poolclass=NullPool)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
