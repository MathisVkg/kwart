"""The database connection."""

from functools import cache

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from .config import database_url


@cache
def engine():
    # hide_parameters: a database error must never write values to the logs.
    return create_engine(database_url(), pool_pre_ping=True, hide_parameters=True, connect_args={"options": "-c timezone=UTC"})


@cache
def _maker():
    return sessionmaker(engine(), expire_on_commit=False)


def open_db():
    """A database session for one request: `with open_db() as db`."""
    return _maker()()
