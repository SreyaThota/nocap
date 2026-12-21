"""The database: the Alembic migrations build exactly the models, and timestamps stay UTC. SQLite."""

import io
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from alembic.autogenerate import compare_metadata  # noqa: E402
from alembic.migration import MigrationContext  # noqa: E402
from sqlalchemy import inspect, select  # noqa: E402
from sqlalchemy.exc import StatementError  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from nocap.db import Base, CheckRow, engine_for, main, sqlalchemy_url, upgrade  # noqa: E402
from nocap.settings import Settings, SettingsError  # noqa: E402


def sqlite_url(folder: str) -> str:
    return f"sqlite:///{Path(folder, 'nocap.sqlite3').as_posix()}"


def row(created_at: datetime) -> CheckRow:
    return CheckRow(
        id="7b2e9d4c-1a3f-4e8b-9c5d-6f0a2b1c3d50",
        session_hash="0" * 64,
        created_at=created_at,
        updated_at=created_at,
        delete_after=created_at + timedelta(hours=24),
        file_name="a.xml",
        file_size=1,
        status="queued",
        step_read="pending",
        step_validate="pending",
        step_explain="pending",
        attempts=0,
    )


class DatabaseTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.url = sqlite_url(tmp.name)
        upgrade(self.url)
        self.engine = engine_for(self.url)
        self.addCleanup(self.engine.dispose)

    def test_the_migrations_build_exactly_the_models(self) -> None:
        with self.engine.connect() as connection:
            self.assertEqual(compare_metadata(MigrationContext.configure(connection), Base.metadata), [])
        names = {index["name"] for index in inspect(self.engine).get_indexes("checks")}
        self.assertEqual(names, {"ix_checks_session_newest", "ix_checks_queue", "ix_checks_delete_after"})

    def test_running_the_migrations_again_changes_nothing(self) -> None:
        upgrade(self.url)
        self.assertIn("checks", inspect(self.engine).get_table_names())

    def test_timestamps_come_back_in_utc_and_none_stays_none(self) -> None:
        berlin = datetime(2026, 12, 10, 3, 0, tzinfo=timezone(timedelta(hours=1)))
        with Session(self.engine) as session, session.begin():
            session.add(row(berlin))
        with Session(self.engine) as session:
            found = session.scalars(select(CheckRow)).one()
            self.assertEqual(found.created_at, datetime(2026, 12, 10, 2, 0, tzinfo=UTC))
            self.assertIs(found.created_at.tzinfo, UTC)
            self.assertIsNone(found.claimed_at)
            self.assertIsNone(found.result)

    def test_a_timestamp_without_a_zone_is_refused(self) -> None:
        with self.assertRaisesRegex(StatementError, "time zone"), Session(self.engine) as session, session.begin():
            session.add(row(datetime(2026, 12, 10, 2, 0)))  # noqa: DTZ001 - the mistake under test


class CommandTest(unittest.TestCase):
    def test_python_m_nocap_db_creates_the_tables(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(main([], {"DATABASE_URL": sqlite_url(tmp)}), 0)
            engine = engine_for(sqlite_url(tmp))
            self.assertIn("checks", inspect(engine).get_table_names())
            engine.dispose()

    def test_without_database_url_it_says_so(self) -> None:
        err = io.StringIO()
        self.assertEqual(main([], {}, err=err), 2)
        self.assertEqual(err.getvalue(), "python -m nocap.db: DATABASE_URL is not set (see .env.example)\n")

    def test_the_postgres_url_gets_the_psycopg_driver(self) -> None:
        self.assertEqual(sqlalchemy_url("postgresql://u:p@db:5432/n"), "postgresql+psycopg://u:p@db:5432/n")
        self.assertEqual(sqlalchemy_url("sqlite:///x.db"), "sqlite:///x.db")


class SettingsTest(unittest.TestCase):
    def test_defaults(self) -> None:
        settings = Settings.from_env({"DATABASE_URL": "sqlite://"})
        self.assertEqual(settings.retention, timedelta(hours=24))
        self.assertEqual(settings.uploads_per_minute, 10)
        self.assertEqual(settings.kosit_url, "http://localhost:8081")
        self.assertEqual(settings.storage_dir, Path.home() / ".cache" / "nocap" / "uploads")

    def test_set_values(self) -> None:
        settings = Settings.from_env(
            {
                "DATABASE_URL": "postgresql://a",
                "NOCAP_STORAGE_DIR": "/data",
                "KOSIT_VALIDATOR_URL": "http://kosit:8080",
                "NOCAP_RETENTION_HOURS": "2",
                "NOCAP_UPLOADS_PER_MINUTE": "3",
            }
        )
        self.assertEqual(
            (settings.storage_dir, settings.kosit_url, settings.retention, settings.uploads_per_minute),
            (Path("/data"), "http://kosit:8080", timedelta(hours=2), 3),
        )

    def test_bad_values_name_the_variable(self) -> None:
        for env, name in (
            ({}, "DATABASE_URL"),
            ({"DATABASE_URL": "x", "NOCAP_RETENTION_HOURS": "0"}, "NOCAP_RETENTION_HOURS"),
            ({"DATABASE_URL": "x", "NOCAP_UPLOADS_PER_MINUTE": "ten"}, "NOCAP_UPLOADS_PER_MINUTE"),
        ):
            with self.subTest(env), self.assertRaisesRegex(SettingsError, name):
                Settings.from_env(env)


if __name__ == "__main__":
    unittest.main()
