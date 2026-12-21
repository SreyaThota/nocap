"""The KoSIT runner (validator/runner) and its client, nocap.kosit.run_kosit_http.

The API worker asks KoSIT over HTTP instead of starting a container per check. That is only
allowed if it changes nothing about the result: the slow tests start the runner from the pinned
image and compare its reports with the one-container-per-file command (run_kosit) on the same
files, byte for byte apart from the time of the check. The fast tests use a small local HTTP
server that answers like the runner, with KoSIT's recorded reports.
"""

import base64
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar
from unittest import mock

from ci import slow
from test_kosit import docker_available

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from nocap.kosit import IMAGE, KositError, parse_report, run_kosit, run_kosit_http, runner_healthy  # noqa: E402

REPORTS = ROOT / "tests" / "fixtures" / "kosit-reports"
ACCEPTED = REPORTS / "01.01a-INVOICE_ubl-report.xml"
REJECTED = REPORTS / "ubl-no-buyer-reference-report.xml"
HTML = b"<html><body>Pruefbericht</body></html>"


def runner_answer(report_xml: bytes, report_html: bytes = HTML, exit_code: int = 0) -> bytes:
    """What the runner sends back for a check (validator/runner/KositRunner.java)."""
    return json.dumps(
        {
            "exit": exit_code,
            "report_xml": base64.b64encode(report_xml).decode(),
            "report_html": base64.b64encode(report_html).decode(),
        }
    ).encode()


def closed_port() -> int:
    """A port that was free a moment ago: nothing listens there."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
    return port


class FakeRunner(BaseHTTPRequestHandler):
    """Answers POST /validate and GET /health with what the test set, like the runner would."""

    status: ClassVar[int] = 200
    body: ClassVar[bytes] = b""
    health: ClassVar[bytes] = b'{"status":"UP"}'
    received: ClassVar[list[tuple[str, str | None, bytes]]] = []

    def do_POST(self) -> None:  # noqa: N802 - the name http.server calls
        length = int(self.headers.get("Content-Length", "0"))
        FakeRunner.received.append((self.path, self.headers.get("Content-Type"), self.rfile.read(length)))
        self.send_response(FakeRunner.status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(FakeRunner.body)

    def do_GET(self) -> None:  # noqa: N802
        found = self.path == "/health"
        self.send_response(200 if found else 404)
        self.end_headers()
        self.wfile.write(FakeRunner.health if found else b"")

    def log_message(self, format: str, *args: object) -> None:  # keep the test output clean
        pass


class RunnerClientTest(unittest.TestCase):
    server: ClassVar[ThreadingHTTPServer]
    url: ClassVar[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeRunner)
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self) -> None:
        FakeRunner.health = b'{"status":"UP"}'

    def answer(self, status: int, body: bytes) -> None:
        FakeRunner.status, FakeRunner.body = status, body
        FakeRunner.received.clear()

    def test_the_document_is_posted_and_both_reports_come_back(self) -> None:
        self.answer(200, runner_answer(ACCEPTED.read_bytes()))
        run = run_kosit_http(b"<Invoice/>", url=self.url)
        self.assertEqual(FakeRunner.received, [("/validate", "application/xml", b"<Invoice/>")])
        self.assertEqual(run.report.assessment, "accept")
        self.assertEqual(run.report, parse_report(ACCEPTED.read_bytes()))
        self.assertEqual(run.report_xml, ACCEPTED.read_bytes())
        self.assertEqual(run.report_html, HTML)

    def test_a_rejected_invoice_is_a_result(self) -> None:
        self.answer(200, runner_answer(REJECTED.read_bytes(), b"", exit_code=1))
        run = run_kosit_http(b"<Invoice/>", url=self.url + "/")
        self.assertEqual(FakeRunner.received[0][0], "/validate")
        self.assertEqual(run.report.assessment, "reject")
        found = [(f.rule_id, f.severity) for f in run.report.findings]
        self.assertEqual(found, [("BR-DE-15", "error"), ("BR-DE-TMP-32", "information")])
        self.assertEqual(run.report_html, b"")  # KoSIT wrote no HTML: nothing to show, as with run_kosit

    def test_any_other_status_is_no_verdict(self) -> None:
        for status in (413, 500, 504):
            with self.subTest(status):
                self.answer(status, b'{"error":"timed out"}')
                with self.assertRaisesRegex(KositError, f"HTTP {status}"):
                    run_kosit_http(b"<Invoice/>", url=self.url)

    def test_an_answer_that_is_not_the_runners_is_no_verdict(self) -> None:
        not_a_report = base64.b64encode(b"<html>not a report</html>").decode()
        for body in (
            b"<html>not json</html>",
            b"[]",
            b'{"report_xml": ""}',
            b'{"report_xml": "%%%", "report_html": ""}',
            b'{"report_xml": 1, "report_html": ""}',
            json.dumps({"report_xml": not_a_report, "report_html": ""}).encode(),
        ):
            with self.subTest(body):
                self.answer(200, body)
                with self.assertRaises(KositError):
                    run_kosit_http(b"<Invoice/>", url=self.url)

    def test_only_an_http_url(self) -> None:
        for url in ("file:///etc/passwd", "ftp://kosit", "kosit:8080"):
            with self.subTest(url), self.assertRaisesRegex(KositError, "must start with http"):
                run_kosit_http(b"<Invoice/>", url=url)

    def test_proxy_settings_in_the_environment_are_ignored(self) -> None:
        # The invoice goes to the runner and nowhere else, even if the environment names a proxy.
        dead = f"http://127.0.0.1:{closed_port()}"
        self.answer(200, runner_answer(ACCEPTED.read_bytes()))
        names = ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY")
        with mock.patch.dict(os.environ, {name: dead for name in names} | {"no_proxy": "", "NO_PROXY": ""}):
            self.assertEqual(run_kosit_http(b"<Invoice/>", url=self.url).report.assessment, "accept")
            self.assertTrue(runner_healthy(self.url))

    def test_nobody_listening_is_no_verdict(self) -> None:
        url = f"http://127.0.0.1:{closed_port()}"
        # Refused at once on Linux; Windows retries a refused connect for about 2 s, so 0.5 s it is.
        with self.assertRaisesRegex(KositError, "not reachable"):
            run_kosit_http(b"<Invoice/>", url=url, timeout=0.5)
        self.assertFalse(runner_healthy(url, timeout=0.5))

    def test_health(self) -> None:
        self.assertTrue(runner_healthy(self.url))
        for health in (b'{"status":"DOWN"}', b"UP", b"[]"):
            with self.subTest(health):
                FakeRunner.health = health
                self.assertFalse(runner_healthy(self.url))


FIXTURES = [
    ROOT / "validator" / "fixtures" / "01.01a-INVOICE_ubl.xml",
    ROOT / "validator" / "fixtures" / "broken-no-buyer-reference_ubl.xml",
    ROOT / "data" / "broken" / "not-an-invoice.xml",
    ROOT / "data" / "broken" / "ubl-german-date-format.xml",  # schema errors: KoSIT's server mode had their lines wrong
    ROOT / "data" / "broken" / "cii-no-seller-vat-id.xml",
]

# The time of the check, in the XML report and in the HTML (also embedded in the XML report).
TIMES = [
    re.compile(rb"(<rep:timestamp>)[^<]*(</rep:timestamp>)"),
    re.compile(rb"(Zeitpunkt der Pr\xc3\xbcfung:\s*</dt>\s*<dd>)[^<]*(</dd>)"),
]
# The tmpfs mounts only the runner's user (uid 10001, validator/Dockerfile) can read.
TMPFS = ["--tmpfs", "/tmp", "--tmpfs", "/jansi:exec,size=4m",
         "--tmpfs", "/in:size=16m,uid=10001,mode=0700", "--tmpfs", "/out:size=64m,uid=10001,mode=0700"]  # fmt: skip
# Every field the runner ever logs: numbers and fixed words, nothing from a request but its id.
LOG_KEYS = {
    "time",
    "event",
    "port",
    "max_bytes",
    "timeout_seconds",
    "request_id",
    "status",
    "bytes",
    "kosit_exit",
    "ms",
    "error",
}


def without_times(document: bytes) -> tuple[bytes, int]:
    """The document with every time of the check blanked out, and how many were blanked."""
    count = 0
    for pattern in TIMES:
        document, n = pattern.subn(rb"\1(time)\2", document)
        count += n
    return document, count


def start_runner(name: str, *env: str) -> str:
    """Start the runner from the pinned image on a free local port; return its URL once healthy."""
    started = subprocess.run(
        ["docker", "run", "-d", "--rm", "--name", name, "-p", "127.0.0.1::8080", "--read-only", *TMPFS,
         *(f for e in env for f in ("-e", e)), "--entrypoint", "java", IMAGE, "-cp", "/opt/runner", "KositRunner"],
        capture_output=True, text=True,
    )  # fmt: skip
    if started.returncode != 0:
        raise RuntimeError(f"could not start the KoSIT runner: {started.stderr[-300:]}")
    port = subprocess.run(["docker", "port", name, "8080/tcp"], capture_output=True, text=True).stdout
    url = f"http://127.0.0.1:{port.split()[0].rsplit(':', 1)[1]}"
    deadline = time.monotonic() + 30
    while not runner_healthy(url, timeout=2):
        if time.monotonic() > deadline:
            subprocess.run(["docker", "stop", name], capture_output=True)
            raise RuntimeError("the KoSIT runner did not report UP within 30 s")
        time.sleep(0.2)
    return url


@slow
@unittest.skipUnless(docker_available(), "Docker is not running")
class RunnerEqualsCliTest(unittest.TestCase):
    """The same pinned image, asked through the runner and as a one-off container, says the same."""

    name: ClassVar[str]
    url: ClassVar[str]
    slow_name: ClassVar[str]
    slow_url: ClassVar[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls.name = f"nocap-kosit-runner-test-{os.getpid()}"
        cls.slow_name = cls.name + "-timeout"
        cls.url = start_runner(cls.name)
        try:
            cls.slow_url = start_runner(cls.slow_name, "TIMEOUT_SECONDS=1")
        except RuntimeError:
            subprocess.run(["docker", "stop", cls.name], capture_output=True)
            raise

    @classmethod
    def tearDownClass(cls) -> None:
        subprocess.run(["docker", "stop", cls.name, cls.slow_name], capture_output=True)

    def test_same_reports_as_one_container_per_file_apart_from_the_time(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp, "empty.xml")
            empty.write_bytes(b"")  # KoSIT rejects it; the runner must not refuse to ask
            self.compare([*FIXTURES, empty])

    def compare(self, paths: list[Path]) -> None:
        for path in paths:
            with self.subTest(path.name):
                cli = run_kosit(path)
                runner = run_kosit_http(path.read_bytes(), url=self.url)
                self.assertEqual(runner.report, cli.report)  # verdict, rules, messages, lines
                for ours, theirs in ((runner.report_xml, cli.report_xml), (runner.report_html, cli.report_html)):
                    (ours, n_ours), (theirs, n_theirs) = without_times(ours), without_times(theirs)
                    self.assertEqual(n_ours, n_theirs)
                    self.assertGreater(n_ours, 0)  # the times were found, so nothing else was masked
                    self.assertEqual(ours, theirs)

    def test_what_it_refuses(self) -> None:
        # Too large is refused from the header alone, before a byte of the body is read.
        host, port = self.url.removeprefix("http://").split(":")
        with socket.create_connection((host, int(port)), timeout=10) as s:
            s.sendall(b"POST /validate HTTP/1.1\r\nHost: kosit\r\nContent-Length: 10485761\r\n\r\n")
            self.assertTrue(s.recv(64).startswith(b"HTTP/1.1 413"))
        self.assertTrue(runner_healthy(self.url))

    def test_a_check_that_takes_too_long_is_stopped_and_the_next_one_runs(self) -> None:
        invoice = FIXTURES[0].read_bytes()
        for _ in range(2):  # the second one proves the first released the lock and its files
            with self.assertRaisesRegex(KositError, "HTTP 504"):
                run_kosit_http(invoice, url=self.slow_url, timeout=30)

    def test_logs_say_nothing_about_the_invoice(self) -> None:
        marker = "NOCAP-PRIVATE-MARKER-3ac82e"
        original = FIXTURES[3].read_bytes()
        declaration_end = original.find(b"?>")
        self.assertGreaterEqual(declaration_end, 0)
        document = original[: declaration_end + 2] + f"\n<!-- {marker} -->".encode() + original[declaration_end + 2 :]
        result = run_kosit_http(document, url=self.url)
        logs = subprocess.run(["docker", "logs", self.name], capture_output=True, text=True).stdout
        lines = [json.loads(line) for line in logs.splitlines()]
        self.assertIn("check", [line["event"] for line in lines])
        for line in lines:
            self.assertLessEqual(set(line), LOG_KEYS)
        self.assertNotIn("04.04.2016", logs)  # the date the schema error is about
        self.assertNotIn(marker, logs)
        self.assertNotIn(marker.encode(), result.report_xml + result.report_html)


if __name__ == "__main__":
    unittest.main()
