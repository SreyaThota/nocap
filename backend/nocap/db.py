"""The tables the API and the worker share, and `python -m nocap.db`, which creates them.

`checks` has one row per upload. It is the history the user reads and also the job queue the worker
takes from (docs/DECISIONS.md, 2026-12-10). PostgreSQL in Docker Compose, SQLite in the quick tests;
the schema comes from the Alembic migrations in nocap/migrations for both.

What is kept per check: the session (only a hash of the cookie, so the table alone opens no one's
history), the file name and size, progress, KoSIT's result as the API returns it, and the invoice
number and seller identifiers for the "possible duplicate" hint. Rows and files are deleted after
the retention time (nocap.worker).
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO

from alembic import command
from alembic.config import Config
from sqlalchemy import JSON, BigInteger, DateTime, Dialect, Engine, Index, Integer, String, TypeDecorator, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.pool import NullPool

from nocap.cli import Parser, parse, refuse

MIGRATIONS = Path(__file__).parent / "migrations"


class UtcDateTime(TypeDecorator[datetime]):
    """A timestamp that is always UTC. SQLite forgets time zones, so they are put back on reading."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("timestamps must carry a time zone")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class Base(DeclarativeBase):
    pass


class CheckRow(Base):
    __tablename__ = "checks"
    __table_args__ = (
        Index("ix_checks_session_newest", "session_hash", "created_at", "id"),  # the history list
        Index("ix_checks_queue", "status", "created_at"),  # the worker's next job
        Index("ix_checks_delete_after", "delete_after"),  # the clean-up
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime)
    delete_after: Mapped[datetime] = mapped_column(UtcDateTime)
    file_name: Mapped[str] = mapped_column(String(255))
    file_size: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))
    step_read: Mapped[str] = mapped_column(String(8))
    step_validate: Mapped[str] = mapped_column(String(8))
    step_explain: Mapped[str] = mapped_column(String(8))
    error_code: Mapped[str | None] = mapped_column(String(32))
    outcome: Mapped[str | None] = mapped_column(String(32))
    error_count: Mapped[int | None] = mapped_column(Integer)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    invoice_key: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    claimed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    attempts: Mapped[int] = mapped_column(Integer)


class ClaudeSpendRow(Base):
    """What Claude cost this month, in micro-USD, reservations included (nocap.spend.DbBudget)."""

    __tablename__ = "claude_spend"

    month: Mapped[str] = mapped_column(String(7), primary_key=True)  # "2027-01", UTC
    micro_usd: Mapped[int] = mapped_column(BigInteger)


class ExplainPauseRow(Base):
    """A rule the model failed to explain: not asked again until `until` (P4-01, nocap.spend)."""

    __tablename__ = "explain_pauses"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256, no rule input
    until: Mapped[datetime] = mapped_column(UtcDateTime)


def sqlalchemy_url(url: str) -> str:
    """The URL as written in .env (`postgresql://…`), with the driver NoCap installs (psycopg 3)."""
    return "postgresql+psycopg://" + url.removeprefix("postgresql://") if url.startswith("postgresql://") else url


def engine_for(url: str) -> Engine:
    url = sqlalchemy_url(url)
    if url.startswith("sqlite"):  # no pool: no open handle keeps the file locked (Windows)
        return create_engine(url, connect_args={"check_same_thread": False}, poolclass=NullPool)
    return create_engine(url, pool_pre_ping=True)


def upgrade(url: str) -> None:
    """Create or update the tables at `url`. Safe to run again."""
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.set_main_option("sqlalchemy.url", sqlalchemy_url(url).replace("%", "%%"))
    command.upgrade(config, "head")


def main(argv: list[str], env: Mapping[str, str] = os.environ, *, err: TextIO | None = None) -> int:
    parser = Parser(
        "python -m nocap.db",
        "Create or update the database tables at DATABASE_URL (the Alembic migrations in nocap/migrations)."
        " Safe to run again. Exit 0 when the database is up to date, 2 for a usage error.",
    )
    args = parse(parser, argv)
    if isinstance(args, int):  # argparse has already printed why
        return args
    url = env.get("DATABASE_URL", "").strip()
    if not url:
        return refuse(parser.prog, "DATABASE_URL is not set (see .env.example)", err)
    upgrade(url)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
