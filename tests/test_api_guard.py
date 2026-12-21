"""The upload limits, the rate limit, the request log, errors and /healthz (nocap.api.guard)."""

import json
import sys
import unittest
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from fastapi.testclient import TestClient  # noqa: E402
from starlette.types import ASGIApp  # noqa: E402
from test_api import INVOICE, Server, captured_log, example  # noqa: E402
from uvicorn._types import ASGI3Application  # noqa: E402
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware  # noqa: E402

from nocap.api.app import create_app  # noqa: E402
from nocap.api.guard import BODY_LIMIT, RateLimiter  # noqa: E402
from nocap.settings import Settings  # noqa: E402
from nocap.storage import FileName, LocalStorage  # noqa: E402


class Logged(Server):
    def setUp(self) -> None:
        super().setUp()
        self.log = captured_log(self)

    def lines(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.log.getvalue().splitlines()]


class RateLimitTest(Server):
    def setUp(self) -> None:
        super().setUp()
        self.seconds = 1000.0
        limited = Settings(
            self.settings.database_url, self.settings.storage_dir, "", timedelta(hours=24), uploads_per_minute=2
        )
        self.app = create_app(limited, clock=lambda: self.now, ticks=lambda: self.seconds)
        self.client = self.new_client()

    def test_two_uploads_a_minute_then_429_until_the_minute_is_over(self) -> None:
        self.assertEqual(self.upload().status_code, 202)
        self.assertEqual(self.upload().status_code, 202)
        response = self.upload()
        body = self.assertProblem(response, 429, "rate_limited")
        self.assertEqual(body, example("error-rate-limited.json"))
        self.assertEqual(response.headers["retry-after"], "60")
        self.assertEqual(self.upload(client=self.new_client()).status_code, 429)  # the same address, no cookie
        self.seconds += 59
        self.assertEqual(self.upload().headers["retry-after"], "1")  # refused tries are not counted
        self.seconds += 1
        self.assertEqual(self.upload().status_code, 202)

    def test_reading_is_not_limited(self) -> None:
        for _ in range(5):
            self.assertEqual(self.client.get("/v1/checks").status_code, 200)

    def test_each_key_has_its_own_window(self) -> None:
        now = [0.0]
        limiter = RateLimiter(1, lambda: now[0])
        self.assertEqual(limiter.wait_for("ip:a", "session:1"), 0)
        self.assertEqual(limiter.wait_for("ip:b", "session:1"), 60)  # the session has had its upload
        self.assertEqual(limiter.wait_for("ip:b"), 0)  # which was not counted against the address
        self.assertEqual(limiter.wait_for("ip:a"), 60)

    def test_old_addresses_are_forgotten(self) -> None:
        now = [0.0]
        limiter = RateLimiter(5, lambda: now[0])
        limiter.wait_for("ip:old")
        now[0] = 120.0
        for i in range(1000):
            limiter.wait_for(f"ip:{i}")
        self.assertNotIn("ip:old", limiter._hits)  # noqa: SLF001 - what pruning is for
        self.assertEqual(len(limiter._hits), 1000)  # noqa: SLF001


class ForwardedHeadersTest(Server):
    proxy_ip = "172.31.0.2"

    def proxy_application(self) -> ASGIApp:
        settings = Settings(
            self.settings.database_url, self.settings.storage_dir, "", timedelta(hours=24), uploads_per_minute=1
        )
        app = ProxyHeadersMiddleware(
            cast(ASGI3Application, create_app(settings, clock=lambda: self.now)), trusted_hosts=self.proxy_ip
        )
        return cast(ASGIApp, app)

    def proxy_client(self, peer: str, app: ASGIApp | None = None) -> TestClient:
        client = TestClient(app or self.proxy_application(), client=(peer, 12345))
        self.addCleanup(client.close)
        return client

    def test_direct_clients_cannot_spoof_their_way_around_the_upload_limit(self) -> None:
        app = self.proxy_application()
        first = self.proxy_client("198.51.100.10", app)
        second = self.proxy_client("198.51.100.10", app)
        self.assertEqual(self.upload(client=first).status_code, 202)
        limited = second.post(
            "/v1/checks",
            files={"file": ("invoice.xml", INVOICE)},
            headers={"X-Forwarded-For": "198.51.100.11"},
        )
        self.assertEqual(limited.status_code, 429)

    def test_only_the_trusted_web_proxy_can_set_client_ip_and_https_scheme(self) -> None:
        app = self.proxy_application()
        proxy = self.proxy_client(self.proxy_ip, app)
        response = proxy.post(
            "/v1/checks",
            files={"file": ("invoice.xml", INVOICE)},
            headers={"X-Forwarded-For": "198.51.100.12", "X-Forwarded-Proto": "https"},
        )
        self.assertEqual(response.status_code, 202)
        self.assertIn("Secure", response.headers["set-cookie"])

        direct = self.proxy_client("198.51.100.20", app)
        response = direct.post(
            "/v1/checks",
            files={"file": ("invoice.xml", INVOICE)},
            headers={"X-Forwarded-For": "198.51.100.21", "X-Forwarded-Proto": "https"},
        )
        self.assertEqual(response.status_code, 202)
        self.assertNotIn("Secure", response.headers["set-cookie"])


class SizeTest(Server):
    def test_a_request_that_says_it_is_too_long_is_refused_unread(self) -> None:
        response = self.client.post(
            "/v1/checks",
            content=iter([b"never read"]),
            headers={"content-type": "multipart/form-data; boundary=x", "content-length": str(BODY_LIMIT + 1)},
        )
        self.assertProblem(response, 413, "file_too_large")
        self.assertFalse(self.settings.storage_dir.exists())

    def test_a_body_without_a_length_is_stopped_at_the_limit(self) -> None:
        def endless() -> Iterator[bytes]:
            yield b'--x\r\nContent-Disposition: form-data; name="file"; filename="a.xml"\r\n\r\n'
            for _ in range(12):
                yield b"<" * (1024 * 1024)
            yield b"\r\n--x--\r\n"

        response = self.client.post(
            "/v1/checks", content=endless(), headers={"content-type": "multipart/form-data; boundary=x"}
        )
        body = self.assertProblem(response, 413, "file_too_large")
        self.assertEqual(body["detail"], "The file is larger than 10 MB.")
        self.assertFalse(self.settings.storage_dir.exists())


class LogTest(Logged):
    def test_one_line_per_request_with_the_route_and_the_id_but_no_file(self) -> None:
        response = self.upload("Rechnung Mustermann GmbH.xml")
        check_id = response.json()["id"]
        status = self.client.get(f"/v1/checks/{check_id}?cursor=secret")
        unknown = self.client.get("/v1/Mustermann")
        queued, first, second, third = self.lines()
        self.assertEqual(
            (queued["event"], queued["request_id"], queued["check_id"]),
            ("check_queued", response.headers["x-request-id"], check_id),
        )
        self.assertEqual(
            (first["event"], first["method"], first["route"], first["status"]), ("request", "POST", "/v1/checks", 202)
        )
        self.assertEqual(second["route"], "/v1/checks/{check_id}")
        self.assertEqual((third["route"], third["status"]), (None, 404))
        for line, answer in zip((first, second, third), (response, status, unknown), strict=True):
            self.assertEqual(line["request_id"], answer.headers["x-request-id"])
            self.assertIn("ms", line)
        for secret in ("Mustermann", "secret"):
            self.assertNotIn(secret, self.log.getvalue())
        self.assertEqual(self.log.getvalue().count(check_id), 1)  # in check_queued, in no request line

    def test_a_crash_answers_500_and_logs_the_place_but_not_the_message(self) -> None:
        class Broken(LocalStorage):
            def save(self, check_id: str, name: FileName, data: bytes) -> None:
                raise OSError("disk full while writing invoice of Mustermann")

        client = TestClient(create_app(self.settings, storage=Broken(self.settings.storage_dir)))
        self.addCleanup(client.close)
        response = client.post("/v1/checks", files={"file": ("a.xml", INVOICE)})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.headers["content-type"], "application/problem+json")
        self.assertNotIn("Mustermann", response.text + self.log.getvalue())
        error, request = self.lines()
        self.assertEqual((error["event"], error["error"]), ("request_error", "OSError"))
        self.assertIn("test_api_guard.py", error["at"][-1])
        self.assertEqual((request["status"], request["request_id"]), (500, response.headers["x-request-id"]))


class HealthTest(Logged):
    def test_ok_while_the_database_answers(self) -> None:
        self.assertEqual(self.client.get("/healthz").json(), {"status": "ok"})

    def test_503_when_it_does_not(self) -> None:
        missing = self.settings.storage_dir / "nowhere" / "db.sqlite3"
        broken = Settings(f"sqlite:///{missing.as_posix()}", self.settings.storage_dir, "", timedelta(hours=1), 1)
        client = TestClient(create_app(broken))
        self.addCleanup(client.close)
        response = client.get("/healthz")
        self.assertEqual((response.status_code, response.json()), (503, {"status": "unavailable"}))


if __name__ == "__main__":
    unittest.main()
