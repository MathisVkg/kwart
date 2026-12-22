from alembic import context

from sqlalchemy import create_engine

from kwart.db import engine
from kwart.models import Base

# A restored copy is brought up to date before it takes the place of the real database.
other = context.config.attributes.get("url")
with (create_engine(other, hide_parameters=True) if other else engine()).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
