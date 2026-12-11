"""Alembic runs this file to migrate the database whose URL nocap.db.upgrade put in the config."""

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from nocap.db import Base


def run() -> None:
    url = context.config.get_main_option("sqlalchemy.url")
    assert url, "nocap.db.upgrade sets sqlalchemy.url"
    engine = create_engine(url, poolclass=NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run()
