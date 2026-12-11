"""The API's check endpoints on SQLite and a temporary folder: upload, status, history, delete, result.

The worker is not involved: rows are moved on by hand where a test needs a finished check.
"""

import io
import json
import logging
import os
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402
from pypdf import PdfReader  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from nocap import logs  # noqa: E402
from nocap.api.app import app_from_env, create_app, display_name  # noqa: E402
from nocap.api.problems import MAX_UPLOAD_BYTES  # noqa: E402
from nocap.db import CheckRow, engine_for, upgrade  # noqa: E402
from nocap.settings import Settings  # noqa: E402

EXAMPLES = ROOT / "contracts" / "examples"
INVOICE = (ROOT / "validator" / "fixtures" / "01.01a-INVOICE_ubl.xml").read_bytes()


def captured_log(test: unittest.TestCase) -> io.StringIO:
    """nocap's JSON log lines for one test, with the loggers put back as they were afterwards."""
    for logger in (logs.logger, logging.getLogger("pypdf")):
        test.addCleanup(setattr, logger, "handlers", logger.handlers[:])
        test.addCleanup(setattr, logger, "propagate", logger.propagate)
        test.addCleanup(logger.setLevel, logger.level)
    stream = io.StringIO()
    logs.configure(stream)
    return stream


def example(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
    return data


class Server(unittest.TestCase):
    """A fresh API on its own database and folder, with a clock the test can move."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        url = f"sqlite:///{Path(tmp.name, 'db.sqlite3').as_posix()}"
        upgrade(url)
        self.engine = engine_for(url)
        self.addCleanup(self.engine.dispose)
        self.settings = Settings(url, Path(tmp.name, "uploads"), "http://kosit:8080", timedelta(hours=24), 1000)
        self.now = datetime(2026, 11, 27, 17, 31, 15, tzinfo=UTC)
        self.app = create_app(self.settings, clock=lambda: self.now)
        self.client = self.new_client()

    def new_client(self) -> TestClient:
        client = TestClient(self.app)
        self.addCleanup(client.close)
        return client

    def upload(self, name: str = "Rechnung_Nov.xml", data: bytes = INVOICE, client: TestClient | None = None) -> Any:
        return (client or self.client).post("/v1/checks", files={"file": (name, data, "application/xml")})

    def uploaded(self, name: str = "a.xml", client: TestClient | None = None) -> str:
        response = self.upload(name, client=client)
        self.assertEqual(response.status_code, 202, response.text)
        return str(response.json()["id"])

    def set_row(self, check_id: str, **values: Any) -> None:
        with Session(self.engine) as db, db.begin():
            row = db.get(CheckRow, check_id)
            assert row is not None
            for key, value in values.items():
                setattr(row, key, value)

    def stored(self, check_id: str) -> Path:
        return self.settings.storage_dir / check_id

    def assertProblem(self, response: Any, status: int, code: str) -> dict[str, Any]:
        self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(response.headers["content-type"], "application/problem+json")
        body: dict[str, Any] = response.json()
        self.assertEqual((body["status"], body["code"]), (status, code))
        return body


class UploadTest(Server):
    def test_a_database_failure_leaves_no_file_behind(self) -> None:
        log = captured_log(self)
        with mock.patch("sqlalchemy.orm.Session.add", side_effect=RuntimeError("database gone")):
            response = self.upload()
        self.assertEqual(response.status_code, 500)
        self.assertEqual(list(self.settings.storage_dir.iterdir()), [])
        self.assertIn('"error": "RuntimeError"', log.getvalue())

    def test_the_server_is_built_from_the_environment(self) -> None:
        captured_log(self)  # app_from_env sets up logging; put it back afterwards
        env = {"DATABASE_URL": self.settings.database_url, "NOCAP_STORAGE_DIR": str(self.settings.storage_dir)}
        with mock.patch.dict(os.environ, env):
            app = app_from_env()
        with TestClient(app) as client:
            self.assertEqual(client.get("/healthz").json(), {"status": "ok"})

    def test_an_upload_is_queued_and_answered_at_once(self) -> None:
        response = self.upload()
        self.assertEqual(response.status_code, 202)
        body = response.json()
        check_id = body["id"]
        self.assertEqual(response.headers["location"], f"/v1/checks/{check_id}")
        expected = example("check-created.json")
        expected["id"] = check_id
        expected["file"]["size_bytes"] = len(INVOICE)
        expected["links"]["self"] = f"/v1/checks/{check_id}"
        self.assertEqual(body, expected)
        self.assertEqual((self.stored(check_id) / "upload").read_bytes(), INVOICE)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")

    def test_the_session_cookie_is_http_only_and_kept(self) -> None:
        cookie = self.upload().headers["set-cookie"]
        for flag in ("nocap_session=", "HttpOnly", "Max-Age=86400", "Path=/", "SameSite=lax"):
            self.assertIn(flag, cookie)
        self.assertNotIn("Secure", cookie)  # plain HTTP here
        token = self.client.cookies["nocap_session"]
        self.upload()
        self.assertEqual(self.client.cookies["nocap_session"], token)
        with Session(self.engine) as db:
            self.assertNotIn(token, [row.session_hash for row in db.query(CheckRow)])

    def test_over_https_the_cookie_is_secure(self) -> None:
        client = TestClient(self.app, base_url="https://testserver")
        self.addCleanup(client.close)
        self.assertIn("Secure", self.upload(client=client).headers["set-cookie"])

    def test_a_made_up_cookie_gets_a_new_session(self) -> None:
        self.client.cookies.set("nocap_session", "admin")
        self.assertRegex(self.upload().headers["set-cookie"], r"^nocap_session=[A-Za-z0-9_-]{43};")

    def test_only_xml_and_pdf_files(self) -> None:
        for name in ("notes.txt", "invoice", "invoice.xml.exe", ".xml.bak"):
            with self.subTest(name):
                self.assertProblem(self.upload(name), 415, "unsupported_type")
        self.assertEqual(self.upload("INVOICE.XML").status_code, 202)
        self.assertEqual(self.upload("a.pdf", b"%PDF-1.4").status_code, 202)

    def test_a_request_without_a_file_field(self) -> None:
        expected = example("error-unsupported-type.json")
        for response in (
            self.client.post("/v1/checks", data={"other": "x"}),
            self.client.post("/v1/checks", content=INVOICE, headers={"content-type": "application/xml"}),
            self.client.post("/v1/checks", content=b"broken", headers={"content-type": "multipart/form-data"}),
        ):
            self.assertEqual(self.assertProblem(response, 415, "unsupported_type"), expected)
        self.assertFalse(self.settings.storage_dir.exists())

    def test_the_size_limit_is_ten_megabytes(self) -> None:
        self.assertEqual(self.upload("big.xml", b"<" * MAX_UPLOAD_BYTES).status_code, 202)
        size = int(14.2 * 1024 * 1024)
        body = self.assertProblem(self.upload("bigger.xml", b"<" * size), 413, "file_too_large")
        self.assertEqual(body, example("error-file-too-large.json"))
        self.assertProblem(self.upload("one-too-many.xml", b"<" * (MAX_UPLOAD_BYTES + 1)), 413, "file_too_large")

    def test_the_file_name_is_only_for_showing(self) -> None:
        for sent, shown in (
            ("../../etc/passwd.xml", "passwd.xml"),
            ("C:\\Users\\x\\Rechnung.xml", "Rechnung.xml"),
            ("x" * 300 + ".xml", "x" * 251 + ".xml"),
        ):
            with self.subTest(sent):
                self.assertEqual(self.upload(sent).json()["file"]["name"], shown)
        self.assertEqual(display_name("Rech\tnung\n.xml"), "Rechnung.xml")  # a client that sends them raw
        self.assertEqual(display_name(None), "")


class StatusDeleteResultTest(Server):
    def test_only_the_session_that_uploaded_sees_the_check(self) -> None:
        check_id = self.uploaded()
        self.assertEqual(self.client.get(f"/v1/checks/{check_id}").json()["id"], check_id)
        other = self.new_client()
        self.uploaded(client=other)  # has its own session cookie now
        expected = example("error-not-found.json")
        for client, path in (
            (other, f"/v1/checks/{check_id}"),
            (other, f"/v1/checks/{check_id}/result"),
            (self.new_client(), f"/v1/checks/{check_id}"),  # no cookie at all
            (self.client, "/v1/checks/00000000-0000-4000-8000-000000000000"),
            (self.client, "/v1/checks/not-an-id"),
        ):
            with self.subTest(path):
                self.assertEqual(self.assertProblem(client.get(path), 404, "not_found"), expected)
        self.assertProblem(other.delete(f"/v1/checks/{check_id}"), 404, "not_found")
        self.assertTrue(self.stored(check_id).exists())

    def test_delete_removes_the_row_and_the_files(self) -> None:
        check_id = self.uploaded()
        response = self.client.delete(f"/v1/checks/{check_id}")
        self.assertEqual((response.status_code, response.content), (204, b""))
        self.assertFalse(self.stored(check_id).exists())
        with Session(self.engine) as db:
            self.assertIsNone(db.get(CheckRow, check_id))
        self.assertProblem(self.client.get(f"/v1/checks/{check_id}"), 404, "not_found")
        self.assertProblem(self.client.delete(f"/v1/checks/{check_id}"), 404, "not_found")

    def test_an_expired_check_is_gone_even_before_the_clean_up(self) -> None:
        check_id = self.uploaded()
        self.now += timedelta(hours=24)
        self.assertProblem(self.client.get(f"/v1/checks/{check_id}"), 404, "not_found")
        self.assertEqual(self.client.get("/v1/checks").json()["items"], [])

    def test_the_result_waits_for_done(self) -> None:
        check_id = self.uploaded()
        url = f"/v1/checks/{check_id}/result"
        self.assertEqual(
            self.assertProblem(self.client.get(url), 409, "result_not_ready"), example("error-result-not-ready.json")
        )
        self.set_row(check_id, status="validating")
        self.assertProblem(self.client.get(url), 409, "result_not_ready")
        self.set_row(check_id, status="failed", error_code="validator_unavailable")
        self.assertIn("failed", self.assertProblem(self.client.get(url), 409, "result_not_ready")["detail"])
        self.assertEqual(self.client.get(f"/v1/checks/{check_id}").json()["error"]["code"], "validator_unavailable")
        self.set_row(check_id, status="done", result={"id": check_id, "status": "done"})
        self.assertEqual(self.client.get(url).json(), {"id": check_id, "status": "done"})
        self.assertEqual(self.client.get(f"/v1/checks/{check_id}").json()["links"]["result"], url)


class EvidenceTest(Server):
    def finished(self, name: str = "result-invalid.json", reports: bool = True) -> str:
        check_id = self.uploaded()
        self.set_row(check_id, status="done", result=example(name))
        if reports:
            (self.stored(check_id) / "report.xml").write_bytes(b"<report/>\r\n")
            (self.stored(check_id) / "report.html").write_bytes(b"<html/>")
        return check_id

    def test_the_reports_come_back_byte_for_byte(self) -> None:
        check_id = self.finished()
        url = f"/v1/checks/{check_id}/report"
        xml = self.client.get(url, params={"format": "xml"})
        self.assertEqual((xml.content, xml.headers["content-type"]), (b"<report/>\r\n", "application/xml"))
        html = self.client.get(url, params={"format": "html"})
        self.assertEqual((html.content, html.headers["content-type"]), (b"<html/>", "text/html; charset=utf-8"))
        self.assertIn("sandbox", html.headers["content-security-policy"])
        self.assertIn("default-src 'none'", html.headers["content-security-policy"])
        self.assertEqual(html.headers["content-disposition"], f'inline; filename="kosit-report-{check_id[:8]}.html"')

    def test_exports_are_attachments_named_after_the_check(self) -> None:
        check_id = self.finished()
        url = f"/v1/checks/{check_id}/export"
        table = self.client.get(url, params={"format": "csv"})
        self.assertEqual(table.headers["content-type"], "text/csv; charset=utf-8")
        self.assertEqual(table.headers["content-disposition"], f'attachment; filename="nocap-check-{check_id[:8]}.csv"')
        self.assertTrue(table.content.startswith(b"\xef\xbb\xbffile;invoice_number;"))
        pdf = self.client.get(url, params={"format": "pdf"})
        self.assertEqual(pdf.headers["content-type"], "application/pdf")
        self.assertEqual(
            sorted(PdfReader(io.BytesIO(pdf.content)).attachments), ["kosit-report.html", "kosit-report.xml"]
        )

    def test_without_a_kosit_report(self) -> None:
        check_id = self.finished("result-no-embedded-xml.json", reports=False)
        base = f"/v1/checks/{check_id}"
        self.assertProblem(self.client.get(f"{base}/report", params={"format": "xml"}), 404, "not_found")
        pdf = self.client.get(f"{base}/export", params={"format": "pdf"})
        self.assertEqual((pdf.status_code, dict(PdfReader(io.BytesIO(pdf.content)).attachments)), (200, {}))

    def test_a_report_that_is_gone_is_left_out_of_the_pdf(self) -> None:
        check_id = self.finished()
        (self.stored(check_id) / "report.html").unlink()
        pdf = self.client.get(f"/v1/checks/{check_id}/export", params={"format": "pdf"})
        self.assertEqual(sorted(PdfReader(io.BytesIO(pdf.content)).attachments), ["kosit-report.xml"])

    def test_other_formats_unfinished_checks_and_other_sessions(self) -> None:
        check_id = self.finished()
        base = f"/v1/checks/{check_id}"
        for path in (f"{base}/report", f"{base}/export"):
            for params in ({}, {"format": "docx"}):
                with self.subTest(path=path, params=params):
                    self.assertProblem(self.client.get(path, params=params), 404, "not_found")
            self.assertProblem(self.new_client().get(path, params={"format": "xml"}), 404, "not_found")
        queued = self.uploaded()
        for path in (f"/v1/checks/{queued}/report?format=xml", f"/v1/checks/{queued}/export?format=csv"):
            self.assertProblem(self.client.get(path), 409, "result_not_ready")


class HistoryTest(Server):
    def test_newest_first_twenty_a_page(self) -> None:
        ids = []
        for i in range(23):
            self.now += timedelta(seconds=i % 2)  # pairs share a time: the id breaks the tie
            ids.append(self.uploaded(f"{i}.xml"))
        other = self.new_client()
        self.uploaded(client=other)
        first = self.client.get("/v1/checks").json()
        self.assertEqual(len(first["items"]), 20)
        second = self.client.get("/v1/checks", params={"cursor": first["next_cursor"]}).json()
        self.assertEqual((len(second["items"]), second["next_cursor"]), (3, None))
        listed = [item["id"] for item in first["items"] + second["items"]]
        self.assertEqual(sorted(listed), sorted(ids))
        times = [item["created_at"] for item in first["items"] + second["items"]]
        self.assertEqual(times, sorted(times, reverse=True))
        item = first["items"][0]
        self.assertEqual((item["status"], item["outcome"], item["error_count"]), ("queued", None, None))

    def test_no_session_or_a_broken_cursor_gives_an_empty_page(self) -> None:
        empty: dict[str, Any] = {"items": [], "next_cursor": None}
        self.assertEqual(self.client.get("/v1/checks").json(), empty)
        self.uploaded()
        for cursor in ("", "x", "!!!", "bm90fGEtdXVpZA=="):
            with self.subTest(cursor):
                self.assertEqual(self.client.get("/v1/checks", params={"cursor": cursor}).json(), empty)


class OtherAddressesTest(Server):
    def test_unknown_paths_and_methods_are_problems_too(self) -> None:
        self.assertProblem(self.client.get("/v1/nothing"), 404, "not_found")
        self.assertProblem(self.client.put("/v1/checks"), 405, "not_found")
        self.assertProblem(self.client.get("/docs"), 404, "not_found")
        self.assertProblem(self.client.get("/openapi.json"), 404, "not_found")


if __name__ == "__main__":
    unittest.main()
