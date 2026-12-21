"""The worker on SQLite: statuses, results, reports, failures, deletion mid-check, duplicates, clean-up.

KoSIT is replaced by its recorded reports; the real one is asked in tests/test_kosit_runner.py and
scripts/smoke.sh. Uploads go through the API, so the two are tested against the same database.
"""

import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import UTC, datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from test_api import captured_log  # noqa: E402
from test_kosit_runner import FakeRunner, runner_answer  # noqa: E402

from nocap.api.app import create_app  # noqa: E402
from nocap.db import CheckRow, engine_for, upgrade  # noqa: E402
from nocap.explanation import Explanation  # noqa: E402
from nocap.kosit import Finding, KositError, KositRun, parse_report  # noqa: E402
from nocap.result import ApiOff  # noqa: E402
from nocap.settings import Settings  # noqa: E402
from nocap.storage import LocalStorage  # noqa: E402
from nocap.worker import CLAIM_TIMEOUT, IDLE_WAIT_S, Worker, invoice_key, main  # noqa: E402

REPORTS = ROOT / "tests" / "fixtures" / "kosit-reports"
BROKEN = ROOT / "data" / "broken"
VALID_FILE = ROOT / "validator" / "fixtures" / "01.01a-INVOICE_ubl.xml"
NO_REFERENCE = BROKEN / "ubl-no-buyer-reference.xml"
TRUNCATED_PDF = ROOT / "tests" / "fixtures" / "pre-kosit" / "truncated.pdf"


def kosit_run(report_name: str) -> KositRun:
    raw = (REPORTS / report_name).read_bytes()
    return KositRun(report=parse_report(raw), report_xml=raw, report_html=b"<html>report</html>")


class FakeKosit:
    """Answers with the recorded report for the uploaded file; `before` runs first (to look around)."""

    def __init__(self) -> None:
        self.asked = 0
        self.before: Any = None
        self.report = "ubl-no-buyer-reference-report.xml"

    def __call__(self, xml: bytes) -> KositRun:
        self.asked += 1
        if self.before is not None:
            self.before()
        return kosit_run(self.report)


class Stack(unittest.TestCase):
    """The API and one worker on a fresh database and folder."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.url = f"sqlite:///{Path(tmp.name, 'db.sqlite3').as_posix()}"
        upgrade(self.url)
        engine = engine_for(self.url)
        self.addCleanup(engine.dispose)
        self.settings = Settings(self.url, Path(tmp.name, "uploads"), "http://unused", timedelta(hours=24), 1000)
        self.now = datetime(2026, 11, 27, 17, 31, 15, tzinfo=UTC)
        self.client = TestClient(create_app(self.settings, clock=lambda: self.now))
        self.addCleanup(self.client.close)
        self.db = sessionmaker(engine, expire_on_commit=False)
        self.kosit = FakeKosit()
        self.files = LocalStorage(self.settings.storage_dir)
        self.worker = Worker(
            self.db, self.files, self.kosit, ApiOff(), self.settings.retention, lambda: self.now, retry_wait_s=0
        )
        self.log = captured_log(self)

    def upload(self, path: Path = NO_REFERENCE, name: str | None = None) -> str:
        response = self.client.post("/v1/checks", files={"file": (name or path.name, path.read_bytes())})
        self.assertEqual(response.status_code, 202, response.text)
        return str(response.json()["id"])

    def status(self, check_id: str) -> dict[str, Any]:
        body: dict[str, Any] = self.client.get(f"/v1/checks/{check_id}").json()
        return body

    def steps(self, check_id: str) -> tuple[str, str, str, str]:
        body = self.status(check_id)
        read, validate, explain = (step["state"] for step in body["steps"])
        return body["status"], read, validate, explain

    def row(self, check_id: str) -> CheckRow | None:
        with self.db() as session:
            return session.get(CheckRow, check_id)

    def log_events(self) -> list[dict[str, Any]]:
        """What the worker logged, without the lines of the API in the same process."""
        lines = [json.loads(line) for line in self.log.getvalue().splitlines()]
        return [line for line in lines if line["event"] not in ("request", "check_queued")]


class RunTest(Stack):
    def test_a_check_goes_through_every_status_and_stores_the_result(self) -> None:
        seen: list[tuple[str, str, str, str]] = []
        check_id = self.upload()
        self.kosit.before = lambda: seen.append(self.steps(check_id))
        explainer = self.worker.explainer

        class Watching:
            def explain(self_, finding: Finding) -> Explanation:  # noqa: N805
                seen.append(self.steps(check_id))
                return explainer.explain(finding)

        self.worker.explainer = Watching()
        self.assertEqual(self.worker.drain(), 1)
        self.assertEqual(seen, [("validating", "done", "active", "pending"), ("explaining", "done", "done", "active")])
        self.assertEqual(self.steps(check_id), ("done", "done", "done", "done"))
        result = self.client.get(f"/v1/checks/{check_id}/result").json()
        self.assertEqual(result["validation"]["outcome"], "invalid")
        self.assertEqual((result["id"], result["delete_after"]), (check_id, "2026-11-28T17:31:15Z"))
        self.assertEqual(
            self.files.load(check_id, "report.xml"), (REPORTS / "ubl-no-buyer-reference-report.xml").read_bytes()
        )
        self.assertEqual(self.files.load(check_id, "report.html"), b"<html>report</html>")
        listed = self.client.get("/v1/checks").json()["items"][0]
        self.assertEqual((listed["outcome"], listed["error_count"]), ("invalid", 1))
        self.assertEqual([e["event"] for e in self.log_events()], ["check_done"])

    def test_nothing_to_explain(self) -> None:
        check_id = self.upload(VALID_FILE)
        self.kosit.report = "01.01a-INVOICE_ubl-report.xml"
        self.worker.drain()
        self.assertEqual(self.steps(check_id), ("done", "done", "done", "skipped"))

    def test_a_file_kosit_never_sees(self) -> None:
        check_id = self.upload(TRUNCATED_PDF)
        self.worker.drain()
        self.assertEqual(self.kosit.asked, 0)
        self.assertEqual(self.steps(check_id), ("done", "done", "skipped", "skipped"))
        item = self.client.get("/v1/checks").json()["items"][0]
        self.assertEqual((item["outcome"], item["error_count"]), ("invalid", None))
        self.assertFalse((self.settings.storage_dir / check_id / "report.xml").exists())

    def test_a_broken_validator_fails_the_check_and_says_nothing_about_the_file(self) -> None:
        def broken() -> None:
            raise KositError("validator not reachable: URLError")

        check_id = self.upload()
        self.kosit.before = broken
        self.worker.drain()
        self.assertEqual(self.steps(check_id), ("failed", "done", "failed", "pending"))
        failed = json.loads((ROOT / "contracts" / "examples" / "check-status-failed.json").read_text(encoding="utf-8"))
        self.assertEqual(self.status(check_id)["error"], failed["error"])
        self.assertEqual(self.kosit.asked, 2)  # once more, then it gives up
        retried, event = self.log_events()
        self.assertEqual(retried["event"], "validator_retry")
        self.assertEqual((event["event"], event["error"], event["step"]), ("check_failed", "KositError", "validate"))

    def test_a_validator_that_fails_once_is_asked_again(self) -> None:
        def fail_the_first_time() -> None:
            if self.kosit.asked == 1:
                raise KositError("validator not reachable: URLError")

        check_id = self.upload()
        self.kosit.before = fail_the_first_time
        self.worker.drain()
        self.assertEqual((self.status(check_id)["status"], self.kosit.asked), ("done", 2))
        self.assertEqual([e["event"] for e in self.log_events()], ["validator_retry", "check_done"])

    def test_an_unexpected_error_is_logged_without_its_message(self) -> None:
        def surprise() -> None:
            raise RuntimeError("seller Mustermann GmbH, IBAN DE89 3704 0044 0532 0130 00")

        check_id = self.upload(name="Rechnung Mustermann.xml")
        self.kosit.before = surprise
        self.worker.drain()
        self.assertEqual(self.status(check_id)["status"], "failed")
        logged = self.log.getvalue()
        self.assertIn("RuntimeError", logged)
        self.assertIn("test_worker.py", logged)  # where it happened
        for secret in ("Mustermann", "IBAN", "DE89"):
            self.assertNotIn(secret, logged)

    def test_deleted_before_kosit_answers(self) -> None:
        check_id = self.upload()
        self.kosit.before = lambda: self.client.delete(f"/v1/checks/{check_id}")
        self.worker.drain()
        self.assertIsNone(self.row(check_id))
        self.assertFalse((self.settings.storage_dir / check_id).exists())

    def test_deleted_before_the_worker_gets_to_it(self) -> None:
        check_id = self.upload()
        self.worker.claim()
        self.client.delete(f"/v1/checks/{check_id}")
        self.worker.run(check_id)
        self.assertEqual((self.kosit.asked, self.log_events()), (0, []))

    def test_deleted_while_being_read_never_reaches_kosit(self) -> None:
        check_id = self.upload()

        def gone(row: CheckRow) -> list[Any]:
            self.client.delete(f"/v1/checks/{row.id}")
            return []

        with mock.patch.object(self.worker, "previous", side_effect=gone):
            self.worker.drain()
        self.assertEqual(self.kosit.asked, 0)
        self.assertFalse((self.settings.storage_dir / check_id).exists())

    def test_deleted_while_the_validator_breaks(self) -> None:
        check_id = self.upload()

        def delete_then_break() -> None:
            self.client.delete(f"/v1/checks/{check_id}")
            raise KositError("validator timed out")

        self.kosit.before = delete_then_break
        self.worker.drain()
        self.assertIsNone(self.row(check_id))
        self.assertFalse((self.settings.storage_dir / check_id).exists())

    def test_deleted_while_explaining_keeps_nothing(self) -> None:
        check_id = self.upload()
        explainer = self.worker.explainer

        class Deleting:
            def explain(self_, finding: Finding) -> Explanation:  # noqa: N805
                self.client.delete(f"/v1/checks/{check_id}")
                return explainer.explain(finding)

        self.worker.explainer = Deleting()
        self.worker.drain()
        self.assertIsNone(self.row(check_id))
        self.assertFalse((self.settings.storage_dir / check_id).exists())

    def test_the_second_upload_of_an_invoice_gets_the_duplicate_hint(self) -> None:
        first = self.upload()
        self.worker.drain()
        self.now += timedelta(minutes=1)
        second = self.upload()
        self.worker.drain()
        hints = self.client.get(f"/v1/checks/{second}/result").json()["hints"]
        self.assertEqual([h["code"] for h in hints], ["possible_duplicate"])
        self.assertEqual(hints[0]["values"]["previous_check_id"], first)
        self.assertEqual(self.client.get(f"/v1/checks/{first}/result").json()["hints"], [])
        self.client.cookies.clear()  # another person uploading the same invoice
        third = self.upload()
        self.worker.drain()
        self.assertEqual(self.client.get(f"/v1/checks/{third}/result").json()["hints"], [])
        stored = self.row(first)
        assert stored is not None
        self.assertEqual(set(stored.invoice_key or {}), {"syntax", "number", "seller"})


class MarkerLeakageTest(Stack):
    def test_uploaded_invoice_marker_stays_out_of_responses_and_logs(self) -> None:
        marker = "NOCAP-PRIVATE-MARKER-9f4b17"
        original = VALID_FILE.read_bytes()
        declaration_end = original.find(b"?>")
        self.assertGreaterEqual(declaration_end, 0)
        data = original[: declaration_end + 2] + f"\n<!-- {marker} -->".encode() + original[declaration_end + 2 :]
        seen_by_validator: list[bytes] = []

        def validate(xml: bytes) -> KositRun:
            seen_by_validator.append(xml)
            return kosit_run("ubl-no-buyer-reference-report.xml")

        self.worker.validate = validate

        uploaded = self.client.post("/v1/checks", files={"file": ("marked.xml", data)})
        self.assertEqual(uploaded.status_code, 202, uploaded.text)
        check_id = str(uploaded.json()["id"])
        self.assertIn(marker.encode(), self.files.load(check_id, "upload"))
        self.assertEqual(self.worker.drain(), 1)
        self.assertEqual(len(seen_by_validator), 1)
        self.assertIn(marker.encode(), seen_by_validator[0])

        responses = [
            uploaded,
            self.client.get(f"/v1/checks/{check_id}"),
            self.client.get("/v1/checks"),
            self.client.get(f"/v1/checks/{check_id}/result"),
            self.client.get(f"/v1/checks/{check_id}/report", params={"format": "xml"}),
            self.client.get(f"/v1/checks/{check_id}/report", params={"format": "html"}),
            self.client.get(f"/v1/checks/{check_id}/export", params={"format": "csv"}),
            self.client.get(f"/v1/checks/{check_id}/export", params={"format": "pdf"}),
        ]
        self.assertNotIn(marker.encode(), b"".join(response.content for response in responses))
        self.assertNotIn(marker, self.log.getvalue())


class QueueTest(Stack):
    def test_oldest_first_and_each_once(self) -> None:
        first = self.upload()
        self.now += timedelta(seconds=1)
        second = self.upload()
        self.assertEqual([self.worker.claim(), self.worker.claim(), self.worker.claim()], [first, second, None])
        row = self.row(first)
        assert row is not None
        self.assertEqual((row.status, row.step_read, row.attempts), ("reading", "active", 1))

    def test_a_claim_left_by_a_crash_is_queued_once_more_then_failed(self) -> None:
        check_id = self.upload()
        self.worker.claim()
        self.now += CLAIM_TIMEOUT
        self.worker.requeue_stale()
        self.assertEqual(self.status(check_id)["status"], "reading")  # not older than the limit yet
        self.now += timedelta(seconds=1)
        self.worker.requeue_stale()
        self.assertEqual(self.steps(check_id), ("queued", "pending", "pending", "pending"))
        self.assertEqual(self.worker.claim(), check_id)
        self.now += CLAIM_TIMEOUT + timedelta(seconds=1)
        self.worker.requeue_stale()
        self.assertEqual(self.steps(check_id), ("failed", "failed", "pending", "pending"))
        self.assertIsNone(self.worker.claim())

    def test_expired_checks_and_leftover_folders_are_deleted(self) -> None:
        old = self.upload()
        self.now += timedelta(hours=2)
        new = self.upload()
        orphan = "00000000-0000-4000-8000-000000000000"
        self.files.save(orphan, "upload", b"x")
        long_ago = (self.now - timedelta(days=2)).timestamp()
        os.utime(self.settings.storage_dir / orphan, (long_ago, long_ago))
        self.now += timedelta(hours=22)  # `old` expired, `new` not
        self.worker.tidy()
        self.assertIsNone(self.row(old))
        self.assertEqual([p.name for p in self.settings.storage_dir.iterdir()], [new])
        self.assertEqual(self.log_events()[-1]["event"], "deleted_expired")

    def test_an_expired_check_is_not_run(self) -> None:
        self.upload()
        self.now += timedelta(hours=24)
        self.assertIsNone(self.worker.claim())


class LoopTest(Stack):
    def test_the_loop_runs_what_is_queued_and_stops_when_told(self) -> None:
        check_id = self.upload()
        stop = threading.Event()
        self.kosit.before = stop.set  # stop after this one
        thread = threading.Thread(target=self.worker.work, args=(stop,), daemon=True)
        thread.start()
        thread.join(timeout=30)
        self.assertFalse(thread.is_alive())
        self.assertEqual(self.status(check_id)["status"], "done")

    def test_with_nothing_queued_it_waits_before_looking_again(self) -> None:
        stop = threading.Event()
        waited: list[float | None] = []

        def wait(timeout: float | None = None) -> bool:
            waited.append(timeout)
            stop.set()
            return True

        stop.wait = wait  # type: ignore[method-assign]  # to see the pause and stop after it
        self.worker.work(stop)
        self.assertEqual(waited, [IDLE_WAIT_S])

    def test_a_database_problem_is_logged_and_the_loop_goes_on(self) -> None:
        stop = threading.Event()
        broken_url = f"sqlite:///{self.settings.storage_dir.as_posix()}/missing/db.sqlite3"
        self.worker.sessions = sessionmaker(engine_for(broken_url))
        waited: list[float | None] = []

        def wait(timeout: float | None = None) -> bool:
            waited.append(timeout)
            if len(waited) == 2:
                stop.set()
            return True

        stop.wait = wait  # type: ignore[method-assign]  # to count the pauses and stop after two
        self.worker.work(stop)
        self.assertEqual(len(waited), 2)
        self.assertEqual([e["event"] for e in self.log_events()], ["worker_error", "worker_error"])


class CommandTest(unittest.TestCase):
    def test_once_runs_the_queue_through_the_runner_and_exits(self) -> None:
        FakeRunner.status = 200
        FakeRunner.body = runner_answer((REPORTS / "ubl-no-buyer-reference-report.xml").read_bytes(), exit_code=1)
        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeRunner)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with tempfile.TemporaryDirectory() as tmp:
            url = f"sqlite:///{Path(tmp, 'db.sqlite3').as_posix()}"
            upgrade(url)
            uploads = Path(tmp, "uploads")
            settings = Settings(url, uploads, "", timedelta(hours=24), 10)
            client = TestClient(create_app(settings))
            check_id = client.post("/v1/checks", files={"file": ("a.xml", NO_REFERENCE.read_bytes())}).json()["id"]
            env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
            env |= {"DATABASE_URL": url, "NOCAP_STORAGE_DIR": str(uploads)}
            env |= {"KOSIT_VALIDATOR_URL": f"http://127.0.0.1:{server.server_address[1]}"}
            done = subprocess.run(
                [sys.executable, "-m", "nocap.worker", "--once"],
                cwd=ROOT / "backend",
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(client.get(f"/v1/checks/{check_id}").json()["status"], "done")
            [line] = done.stdout.splitlines()
            self.assertEqual(json.loads(line)["event"], "check_done")
            client.close()

    def test_sigterm_stops_the_loop(self) -> None:
        log = captured_log(self)
        handlers: dict[int, Any] = {}
        stopped: list[bool] = []

        def work(worker: Worker, stop: threading.Event) -> None:
            handlers[signal.SIGTERM](signal.SIGTERM, None)
            stopped.append(stop.is_set())

        with tempfile.TemporaryDirectory() as tmp:
            env = {"DATABASE_URL": f"sqlite:///{Path(tmp, 'db.sqlite3').as_posix()}", "NOCAP_STORAGE_DIR": tmp}
            upgrade(env["DATABASE_URL"])
            catch = mock.patch("nocap.worker.signal.signal", side_effect=handlers.__setitem__)
            with catch, mock.patch.object(Worker, "work", work), mock.patch("nocap.worker.logs.configure"):
                self.assertEqual(main([], env), 0)
                self.assertEqual(main(["--once"], env), 0)  # nothing queued: tidy and leave
        self.assertEqual((stopped, set(handlers)), ([True], {signal.SIGTERM, signal.SIGINT}))
        events = [json.loads(line)["event"] for line in log.getvalue().splitlines()]
        self.assertEqual(events, ["worker_started", "worker_stopped"])

    def test_without_settings(self) -> None:
        err = io.StringIO()
        self.assertEqual(main(["--once"], {}, err=err), 2)
        self.assertEqual(err.getvalue(), "python -m nocap.worker: DATABASE_URL is not set (see .env.example)\n")


class InvoiceKeyTest(unittest.TestCase):
    def test_without_a_number_there_is_nothing_to_compare(self) -> None:
        self.assertIsNone(invoice_key(None))


class ExplainerLogTest(Stack):
    def test_a_failing_explainer_costs_only_the_explanation(self) -> None:
        class Broken:
            def explain(self_, finding: Finding) -> Explanation:  # noqa: N805
                raise TimeoutError("API says no")

        check_id = self.upload()
        self.worker.explainer = Broken()
        self.worker.drain()
        self.assertEqual(self.steps(check_id), ("done", "done", "done", "done"))
        result = self.client.get(f"/v1/checks/{check_id}/result").json()
        self.assertEqual(result["findings"][0]["explanation"]["status"], "unavailable")
        self.assertIn("explainer_failed", self.log.getvalue())
        self.assertNotIn("API says no", self.log.getvalue())


if __name__ == "__main__":
    unittest.main()
