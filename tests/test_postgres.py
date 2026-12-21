"""The database code on a real PostgreSQL: the same image docker-compose.yml runs.

Every other API and worker test uses SQLite (docs/DECISIONS.md, 2026-12-10). This one starts a
throwaway Postgres container and checks what could differ there: the migrations, timestamps with
their time zone, the JSON columns, the history order, and two workers claiming at the same time.
"""

import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import yaml  # noqa: E402
from alembic.autogenerate import compare_metadata  # noqa: E402
from alembic.migration import MigrationContext  # noqa: E402
from ci import slow  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import delete  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from test_kosit import docker_available  # noqa: E402
from test_result import recorded  # noqa: E402

from nocap.api.app import create_app  # noqa: E402
from nocap.checks import new_check, new_session_token  # noqa: E402
from nocap.db import Base, CheckRow, engine_for, upgrade  # noqa: E402
from nocap.result import ApiOff  # noqa: E402
from nocap.settings import Settings  # noqa: E402
from nocap.storage import LocalStorage  # noqa: E402
from nocap.worker import Worker  # noqa: E402

COMPOSE = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
IMAGE = COMPOSE["services"]["postgres"]["image"]
INVOICE = ROOT / "data" / "broken" / "ubl-no-buyer-reference.xml"
REPORT = "ubl-no-buyer-reference-report.xml"


def docker(*args: str) -> str:
    done = subprocess.run(["docker", *args], capture_output=True, text=True, check=True, timeout=300)
    return done.stdout.strip()


@slow
@unittest.skipUnless(docker_available(), "needs Docker")
class PostgresTest(unittest.TestCase):
    url: str

    @classmethod
    def setUpClass(cls) -> None:
        container = subprocess.run(
            ["docker", "run", "-d", "--rm", "-e", "POSTGRES_PASSWORD=test", "-p", "127.0.0.1::5432", IMAGE],
            capture_output=True,
            text=True,
            check=True,
            timeout=300,  # the first time includes the download
        ).stdout.strip()
        cls.addClassCleanup(docker, "rm", "-f", container)
        deadline = time.monotonic() + 90
        # Over TCP: while it initialises, the server answers on its local socket only.
        ready = ["docker", "exec", container, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"]
        while subprocess.run(ready, capture_output=True).returncode != 0:
            if time.monotonic() > deadline:
                raise AssertionError("Postgres did not become ready:\n" + docker("logs", container))
            time.sleep(0.5)
        address = docker("port", container, "5432/tcp").splitlines()[0]
        cls.url = f"postgresql://postgres:test@{address}/postgres"
        upgrade(cls.url)

    def setUp(self) -> None:
        self.engine = engine_for(self.url)
        self.addCleanup(self.engine.dispose)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        with self.sessions.begin() as db:
            db.execute(delete(CheckRow))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.files = LocalStorage(Path(tmp.name))
        self.now = datetime(2026, 11, 27, 17, 31, 15, tzinfo=UTC)
        retention = timedelta(hours=24)
        self.settings = Settings(self.url, self.files.root, "", retention, 1000)
        self.worker = Worker(self.sessions, self.files, recorded(REPORT), ApiOff(), retention, lambda: self.now)

    def test_the_migrations_build_exactly_the_models(self) -> None:
        with self.engine.connect() as connection:
            self.assertEqual(compare_metadata(MigrationContext.configure(connection), Base.metadata), [])
        upgrade(self.url)  # again, as on every start of the api container: nothing to do

    def test_upload_check_history_delete_and_expiry(self) -> None:
        app = create_app(self.settings, storage=self.files, clock=lambda: self.now)
        with TestClient(app) as client:
            ids = []
            for _ in range(2):
                self.now += timedelta(seconds=1)
                response = client.post("/v1/checks", files={"file": ("a.xml", INVOICE.read_bytes())})
                self.assertEqual(response.status_code, 202, response.text)
                ids.append(response.json()["id"])
                self.assertEqual(self.worker.drain(), 1)
            result = client.get(f"/v1/checks/{ids[1]}/result").json()
            self.assertEqual(
                (result["validation"]["outcome"], result["created_at"]), ("invalid", "2026-11-27T17:31:17Z")
            )
            self.assertEqual([h["values"]["previous_check_id"] for h in result["hints"]], [ids[0]])
            listed = client.get("/v1/checks").json()["items"]
            self.assertEqual([item["id"] for item in listed], [ids[1], ids[0]])
            self.assertEqual(client.delete(f"/v1/checks/{ids[0]}").status_code, 204)
            self.assertEqual(client.get(f"/v1/checks/{ids[0]}").status_code, 404)
            self.now += timedelta(hours=24)
            self.worker.tidy()
            self.assertEqual(client.get("/v1/checks").json()["items"], [])
        self.assertEqual(list(self.files.root.iterdir()), [])

    def test_two_workers_never_take_the_same_check(self) -> None:
        session = new_session_token()
        rows = [new_check(str(uuid.uuid4()), session, "a.xml", 1, self.now, timedelta(hours=1)) for _ in range(60)]
        with self.sessions.begin() as db:
            db.add_all(rows)
        taken: list[list[str]] = [[], []]
        together = threading.Barrier(2)

        def take(mine: list[str]) -> None:
            together.wait(timeout=30)
            while (check_id := self.worker.claim()) is not None:
                mine.append(check_id)

        threads = [threading.Thread(target=take, args=(mine,)) for mine in taken]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
        everything = taken[0] + taken[1]
        self.assertEqual(sorted(everything), sorted(row.id for row in rows))  # each once, none left
        self.assertTrue(taken[0] and taken[1], "both claimed some, so they did compete")


if __name__ == "__main__":
    unittest.main()
