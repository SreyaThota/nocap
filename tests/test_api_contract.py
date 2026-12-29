"""Every example in contracts/examples/ comes out of the running server.

A real uvicorn server on a local port and the real worker, on SQLite. KoSIT is replaced by its
recorded report of each file (tests/test_example_sources.py keeps those equal to a fresh run). Two
things in an example are the server's to choose, so they are lined up first: the check's id, and
the clock, which is set to the example's timestamps. With no API key every explanation is
"unavailable", so the result examples are compared in that state.

The examples built from ZUGFeRD samples need data/samples/zugferd (CI downloads them).
"""

import json
import sys
import tempfile
import threading
import time
import unittest
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import httpx2  # noqa: E402
import uvicorn  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.routing import APIRoute  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from test_api import captured_log  # noqa: E402
from test_example_sources import SOURCES as KOSIT_SOURCES  # noqa: E402
from test_openapi import OPERATIONS  # noqa: E402
from test_pre_kosit import SOURCES as PRE_KOSIT_SOURCES  # noqa: E402
from test_result import api_off, load, present, recorded  # noqa: E402

from nocap.api.app import create_app  # noqa: E402
from nocap.db import engine_for, upgrade  # noqa: E402
from nocap.kosit import KositError, KositRun  # noqa: E402
from nocap.result import ApiOff  # noqa: E402
from nocap.settings import Settings  # noqa: E402
from nocap.storage import LocalStorage  # noqa: E402
from nocap.worker import Worker  # noqa: E402

EXAMPLES = ROOT / "contracts" / "examples"
# Every source file by its name: the status and list examples name the file they are about.
FILES: dict[str, tuple[Path, str | None]] = {path.name: (path, report) for path, report in KOSIT_SOURCES.values()}
FILES |= {path.name: (path, None) for path in PRE_KOSIT_SOURCES.values()}
FINISHED_STATUSES = (
    "check-status-done.json",
    "check-status-done-nothing-to-explain.json",
    "check-status-done-not-checked.json",
)
ERRORS = (
    "error-file-too-large.json",
    "error-not-found.json",
    "error-rate-limited.json",
    "error-result-not-ready.json",
    "error-unsupported-type.json",
    "error-nothing-to-ask.json",
    "error-unsupported-language.json",
)


def moment(text: str) -> datetime:
    return datetime.fromisoformat(text)


def with_ids(document: Any, ids: dict[str, str]) -> Any:
    """The document with each of the server's ids written as the example's."""
    text = json.dumps(document)
    for real, example in ids.items():
        text = text.replace(real, example)
    return json.loads(text)


class Running(unittest.TestCase):
    """A server on a free local port, a worker on the same database, and a clock for both."""

    retention = timedelta(hours=24)
    uploads_per_minute = 1000

    def setUp(self) -> None:
        captured_log(self)  # keeps the server's and the worker's log lines out of the test output
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        url = f"sqlite:///{Path(tmp.name, 'db.sqlite3').as_posix()}"
        upgrade(url)
        files = LocalStorage(Path(tmp.name, "uploads"))
        settings = Settings(url, files.root, "", self.retention, self.uploads_per_minute)
        self.now = datetime(2026, 11, 27, 17, 0, tzinfo=UTC)
        self.report: str | None = None  # KoSIT's recorded report for the next check
        self.during: Callable[[], None] = lambda: None  # runs while "KoSIT" is working
        engine = engine_for(url)
        self.addCleanup(engine.dispose)
        sessions = sessionmaker(engine, expire_on_commit=False)
        self.worker = Worker(sessions, files, self.kosit, ApiOff(), self.retention, lambda: self.now, retry_wait_s=0)
        self.app = create_app(settings, storage=files, clock=lambda: self.now, ticks=lambda: 0.0)
        self.url = self.serve(self.app)

    def serve(self, app: FastAPI) -> str:
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="critical", lifespan="off"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()

        def stop() -> None:
            server.should_exit = True
            thread.join(timeout=10)

        self.addCleanup(stop)
        deadline = time.monotonic() + 10
        while not server.started:
            self.assertLess(time.monotonic(), deadline, "the server did not start")
            time.sleep(0.01)
        return f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"

    def kosit(self, xml: bytes) -> KositRun:
        self.during()
        assert self.report is not None, "KoSIT must not be asked for this file"
        return recorded(self.report)(xml)

    def client(self) -> httpx2.Client:
        client = httpx2.Client(base_url=self.url, timeout=30, trust_env=False)  # one browser session
        self.addCleanup(client.close)
        return client

    def upload(self, client: httpx2.Client, name: str, data: bytes) -> httpx2.Response:
        return client.post("/v1/checks", files={"file": (name, data)})

    def check(self, client: httpx2.Client, name: str, created: str, finished: str) -> str:
        """Upload the source file of that name at `created` and run it at `finished`."""
        path, self.report = FILES[name]
        self.now = moment(created)
        response = self.upload(client, name, path.read_bytes())
        self.assertEqual(response.status_code, 202, response.text)
        self.now = moment(finished)
        self.assertEqual(self.worker.drain(), 1)
        return str(response.json()["id"])


class ResultExamplesTest(Running):
    def assert_result(self, name: str, expected: dict[str, Any]) -> None:
        with self.subTest(name):
            client = self.client()  # a new session each time, so nothing counts as a duplicate
            file_name = expected["file"]["name"]
            check_id = self.check(client, file_name, expected["created_at"], expected["completed_at"])
            response = client.get(f"/v1/checks/{check_id}/result")
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(with_ids(response.json(), {check_id: expected["id"]}), expected)

    def test_files_kosit_judged(self) -> None:
        for name in KOSIT_SOURCES:
            self.assert_result(name, api_off(load(name)))

    def test_files_kosit_is_never_asked_about(self) -> None:
        for name, path in PRE_KOSIT_SOURCES.items():
            if present(path, self):
                self.assert_result(name, load(name))


class StatusExamplesTest(Running):
    def status(self, client: httpx2.Client, check_id: str, example: dict[str, Any]) -> None:
        response = client.get(f"/v1/checks/{check_id}")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(with_ids(response.json(), {check_id: example["id"]}), example)

    def test_just_uploaded(self) -> None:
        example = load("check-created.json")
        self.now = moment(example["created_at"])
        file = example["file"]
        response = self.upload(self.client(), file["name"], b"<Invoice>".ljust(file["size_bytes"]))
        self.assertEqual(response.status_code, 202, response.text)
        check_id = response.json()["id"]
        self.assertEqual(with_ids(response.json(), {check_id: example["id"]}), example)
        self.assertEqual(response.headers["location"], f"/v1/checks/{check_id}")

    def test_while_kosit_is_working_and_after(self) -> None:
        validating, done = load("check-status-validating.json"), load("check-status-done.json")
        client = self.client()
        path, self.report = FILES[done["file"]["name"]]
        self.now = moment(done["created_at"])
        check_id = self.upload(client, path.name, path.read_bytes()).json()["id"]

        def look() -> None:
            self.status(client, check_id, validating)
            self.now = moment(done["updated_at"])

        self.during = look
        self.now = moment(validating["updated_at"])
        self.worker.drain()
        self.status(client, check_id, done)

    def test_finished(self) -> None:
        for name in FINISHED_STATUSES[1:]:
            example = load(name)
            if not present(FILES[example["file"]["name"]][0], self):
                continue
            with self.subTest(name):
                client = self.client()
                check_id = self.check(client, example["file"]["name"], example["created_at"], example["updated_at"])
                self.status(client, check_id, example)

    def test_failed(self) -> None:
        example = load("check-status-failed.json")
        client = self.client()
        self.now = moment(example["created_at"])
        file = example["file"]
        check_id = self.upload(client, file["name"], b"<Invoice>".ljust(file["size_bytes"])).json()["id"]

        def timeout() -> None:
            raise KositError("validator timed out")

        self.during = timeout
        self.now = moment(example["updated_at"])
        self.worker.drain()
        self.status(client, check_id, example)


class ListExampleTest(Running):
    retention = timedelta(days=3)  # the example's newest check is two days after its oldest

    def test_history(self) -> None:
        example = load("checks-list.json")
        if not all(present(FILES[item["file_name"]][0], self) for item in example["items"]):
            self.skipTest("ZUGFeRD samples not downloaded (python data/samples/zugferd/fetch.py)")
        client = self.client()
        ids = {}
        for item in reversed(example["items"]):  # oldest first, as they were uploaded
            ids[self.check(client, item["file_name"], item["created_at"], item["created_at"])] = item["id"]
        response = client.get("/v1/checks")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(with_ids(response.json(), ids), example)


class ErrorExamplesTest(Running):
    def assert_problem(self, response: httpx2.Response, name: str) -> None:
        example = load(name)
        self.assertEqual(response.status_code, example["status"], response.text)
        self.assertEqual(response.headers["content-type"], "application/problem+json")
        self.assertEqual(response.json(), example)

    def test_too_large(self) -> None:
        response = self.upload(self.client(), "big.xml", b"<" * int(14.2 * 1024 * 1024))
        self.assert_problem(response, "error-file-too-large.json")

    def test_not_found(self) -> None:
        self.assert_problem(self.client().get(f"/v1/checks/{uuid.uuid4()}"), "error-not-found.json")

    def test_result_not_ready(self) -> None:
        client = self.client()
        check_id = self.upload(client, "a.xml", b"<Invoice/>").json()["id"]
        self.assert_problem(client.get(f"/v1/checks/{check_id}/result"), "error-result-not-ready.json")

    def test_unsupported_type(self) -> None:
        self.assert_problem(self.upload(self.client(), "notes.txt", b"hello"), "error-unsupported-type.json")


class RateLimitExampleTest(Running):
    uploads_per_minute = 1

    def test_one_too_many(self) -> None:
        client = self.client()
        self.assertEqual(self.upload(client, "a.xml", b"<Invoice/>").status_code, 202)
        response = self.upload(client, "a.xml", b"<Invoice/>")
        self.assertEqual((response.status_code, response.headers["retry-after"]), (429, "60"))
        self.assertEqual(response.json(), load("error-rate-limited.json"))


class WholeContractTest(Running):
    def test_the_server_has_exactly_the_contracts_operations(self) -> None:
        served = {(m.lower(), r.path) for r in self.app.routes if isinstance(r, APIRoute) for m in r.methods or ()}
        self.assertEqual(served, OPERATIONS | {("get", "/healthz")})

    def test_no_example_is_left_out(self) -> None:
        covered = {*KOSIT_SOURCES, *PRE_KOSIT_SOURCES, *FINISHED_STATUSES, *ERRORS}
        covered |= {
            "check-created.json",
            "check-status-validating.json",
            "check-status-failed.json",
            "checks-list.json",
            "correction-draft.json",  # tests/test_agent.py: the server answers exactly this
        }
        self.assertEqual({p.name for p in EXAMPLES.glob("*.json")}, covered)


if __name__ == "__main__":
    unittest.main()
