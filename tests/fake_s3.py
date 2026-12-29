"""A fake S3 bucket for tests/test_backup.py: never a real bucket, never the network.

It answers the four calls scripts/s3.sh makes (PUT, GET, DELETE, ListObjectsV2) on
http://127.0.0.1:<port>/<bucket>/..., keeps objects in memory, and checks what real S3 would:
the AWS Signature Version 4 of every request (with the test key), the payload hash of an upload,
and the server-side encryption header. A request that fails a check gets 403, as from S3.
"""

import hashlib
import hmac
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, quote, urlsplit

REGION = "eu-central-1"
AUTH = re.compile(
    r"AWS4-HMAC-SHA256 Credential=(?P<key>[^/]+)/(?P<date>\d{8})/(?P<region>[^/]+)/s3/aws4_request,\s*"
    r"SignedHeaders=(?P<headers>[^,]+),\s*Signature=(?P<signature>[0-9a-f]{64})"
)


def _hmac(key: bytes, text: str) -> bytes:
    return hmac.new(key, text.encode(), hashlib.sha256).digest()


class FakeS3:
    def __init__(self, bucket: str, key_id: str, secret: str) -> None:
        self.bucket, self.key_id, self.secret = bucket, key_id, secret
        self.objects: dict[str, bytes] = {}
        self.encrypted: set[str] = set()
        self.refused: list[str] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:  # quiet test output
                pass

            def do_PUT(self) -> None:
                fake.handle(self, "PUT")

            def do_GET(self) -> None:
                fake.handle(self, "GET")

            def do_DELETE(self) -> None:
                fake.handle(self, "DELETE")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/{bucket}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> "FakeS3":
        self.thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()

    def handle(self, request: BaseHTTPRequestHandler, method: str) -> None:
        length = int(request.headers.get("Content-Length") or 0)
        body = request.rfile.read(length) if length else b""
        problem = self.signature_problem(request, method, body)
        if problem:
            self.refused.append(f"{method} {request.path}: {problem}")
            self.reply(request, 403, f"<Error><Code>SignatureDoesNotMatch</Code><Message>{problem}</Message></Error>")
            return
        parts = urlsplit(request.path)
        prefix = f"/{self.bucket}/"
        if not (parts.path + "/").startswith(prefix):
            self.reply(request, 404, "<Error><Code>NoSuchBucket</Code></Error>")
            return
        key = parts.path[len(prefix) :]
        if method == "GET" and not key:
            wanted = dict(parse_qsl(parts.query)).get("prefix", "")
            keys = "".join(f"<Contents><Key>{k}</Key></Contents>" for k in sorted(self.objects) if k.startswith(wanted))
            self.reply(request, 200, f"<ListBucketResult>{keys}</ListBucketResult>")
        elif method == "PUT":
            if request.headers.get("x-amz-server-side-encryption") != "AES256":
                self.refused.append(f"PUT {key}: no server-side encryption header")
                self.reply(request, 400, "<Error><Code>InvalidRequest</Code></Error>")
                return
            self.objects[key] = body
            self.encrypted.add(key)
            self.reply(request, 200, "")
        elif method == "GET":
            if key not in self.objects:
                self.reply(request, 404, "<Error><Code>NoSuchKey</Code></Error>")
                return
            self.reply(request, 200, self.objects[key])
        else:
            self.objects.pop(key, None)
            self.reply(request, 204, "")

    def signature_problem(self, request: BaseHTTPRequestHandler, method: str, body: bytes) -> str:
        match = AUTH.fullmatch(request.headers.get("Authorization", ""))
        if not match:
            return "no AWS4-HMAC-SHA256 Authorization header"
        if match["key"] != self.key_id or match["region"] != REGION:
            return "wrong key id or region"
        payload_hash = request.headers.get("x-amz-content-sha256", "")
        if payload_hash != hashlib.sha256(body).hexdigest():
            return "x-amz-content-sha256 does not match the body"
        signed = match["headers"].split(";")
        parts = urlsplit(request.path)
        query = "&".join(
            f"{quote(k, safe='-_.~')}={quote(v, safe='-_.~')}"
            for k, v in sorted(parse_qsl(parts.query, keep_blank_values=True))
        )
        headers = "".join(f"{name}:{' '.join((request.headers.get(name) or '').split())}\n" for name in signed)
        canonical = "\n".join((method, parts.path, query, headers, ";".join(signed), payload_hash))
        amz_date = request.headers.get("x-amz-date", "")
        scope = f"{match['date']}/{REGION}/s3/aws4_request"
        to_sign = "\n".join(("AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical.encode()).hexdigest()))
        key = _hmac(("AWS4" + self.secret).encode(), match["date"])
        for part in (REGION, "s3", "aws4_request"):
            key = _hmac(key, part)
        if not hmac.compare_digest(hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest(), match["signature"]):
            return "signature does not match"
        return ""

    @staticmethod
    def reply(request: BaseHTTPRequestHandler, status: int, body: str | bytes) -> None:
        data = body.encode() if isinstance(body, str) else body
        request.send_response(status)
        request.send_header("Content-Length", str(len(data)))
        request.end_headers()
        request.wfile.write(data)
