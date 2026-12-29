"""The HTTP API of contracts/openapi.yaml: upload, status, history, delete, result, evidence.

The API never checks a file. It stores the upload, writes a queued row and answers 202; the worker
(nocap.worker) does the check. Access is per anonymous session cookie: a check from another
session answers 404, the same as one that never existed. Request ids, logs, the rate limit and the
size limit are in nocap.api.guard; GET /healthz says whether the database answers.
"""

from __future__ import annotations

import base64
import binascii
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import FastAPI, File, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from nocap import logs
from nocap.api.guard import RateLimiter, RequestLog, UploadGuard
from nocap.api.problems import (
    MAX_UPLOAD_BYTES,
    Problem,
    add_handlers,
    file_too_large,
    not_found,
    nothing_to_ask,
    result_not_ready,
    unsupported_language,
    unsupported_type,
)
from nocap.checks import (
    SESSION_COOKIE,
    is_session_token,
    link,
    list_item,
    new_check,
    new_session_token,
    session_hash,
    status_document,
)
from nocap.db import CheckRow, engine_for
from nocap.export import csv_export, pdf_export
from nocap.settings import Settings
from nocap.storage import REPORT_HTML, REPORT_XML, UPLOAD, FileName, LocalStorage, Storage

PAGE_SIZE = 20
# KoSIT's HTML report is served from the app's own address: no scripts, nothing loaded from anywhere.
REPORT_CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox"
REPORT_FILES: dict[str, tuple[FileName, str]] = {
    "xml": (REPORT_XML, "application/xml"),
    "html": (REPORT_HTML, "text/html; charset=utf-8"),
}
Format = Annotated[str | None, Query(alias="format")]
Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)


def app_from_env() -> FastAPI:
    logs.configure()
    return create_app(Settings.from_env())


def create_app(
    settings: Settings,
    *,
    storage: Storage | None = None,
    clock: Clock = utc_now,
    ticks: Callable[[], float] = time.monotonic,
) -> FastAPI:
    engine = engine_for(settings.database_url)
    sessions = sessionmaker(engine, expire_on_commit=False)
    files = storage or LocalStorage(settings.storage_dir)
    # No /openapi.json or /docs: the contract is contracts/openapi.yaml, and a second, generated one
    # would drift from it.
    app = FastAPI(title="NoCap API", openapi_url=None, docs_url=None, redoc_url=None)
    add_handlers(app)
    app.add_middleware(UploadGuard, limiter=RateLimiter(settings.uploads_per_minute, ticks))
    app.add_middleware(RequestLog)  # added last, so it is outermost and sees every answer

    @app.get("/healthz")
    def healthz() -> Response:
        try:
            with sessions() as db:
                db.execute(select(CheckRow.id).limit(1))  # the database answers and the table is there
        except SQLAlchemyError:
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return JSONResponse({"status": "ok"})

    def find(request: Request, check_id: str, db: Session) -> CheckRow:
        """This session's check with this id, or 404."""
        token = request.cookies.get(SESSION_COOKIE)
        if token is None or not is_session_token(token) or not _is_uuid(check_id):
            raise not_found()
        row = db.get(CheckRow, check_id)
        if row is None or row.session_hash != session_hash(token) or row.delete_after <= clock():
            raise not_found()
        return row

    @app.post("/v1/checks", status_code=202)
    def create_check(request: Request, file: Annotated[UploadFile | None, File()] = None) -> Response:
        if file is None:
            raise unsupported_type()
        name = display_name(file.filename)
        if not name.lower().endswith((".xml", ".pdf")):
            raise unsupported_type()
        data = file.file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise file_too_large(file.size)
        token = request.cookies.get(SESSION_COOKIE)
        if token is None or not is_session_token(token):
            token = new_session_token()
        row = new_check(str(uuid.uuid4()), token, name, len(data), clock(), settings.retention)
        files.save(row.id, UPLOAD, data)
        try:
            with sessions.begin() as db:
                db.add(row)
        except Exception:
            files.delete(row.id)
            raise
        # The one line that ties a request to its check; the worker's lines name the check id.
        logs.event("check_queued", request_id=request.state.request_id, check_id=row.id, bytes=len(data))
        response = JSONResponse(status_document(row), status_code=202, headers={"Location": link(row.id)})
        response.set_cookie(
            SESSION_COOKIE,
            token,
            max_age=int(settings.retention.total_seconds()),
            httponly=True,
            samesite="lax",
            secure=request.url.scheme == "https",
        )
        return response

    @app.get("/v1/checks")
    def list_checks(request: Request, cursor: str | None = None) -> Response:
        empty = JSONResponse({"items": [], "next_cursor": None})
        token = request.cookies.get(SESSION_COOKIE)
        if token is None or not is_session_token(token):
            return empty
        query = select(CheckRow).where(CheckRow.session_hash == session_hash(token), CheckRow.delete_after > clock())
        if cursor is not None:
            position = read_cursor(cursor)
            if position is None:
                return empty
            created, last = position
            older = or_(CheckRow.created_at < created, and_(CheckRow.created_at == created, CheckRow.id < last))
            query = query.where(older)
        newest_first = query.order_by(CheckRow.created_at.desc(), CheckRow.id.desc()).limit(PAGE_SIZE + 1)
        with sessions() as db:
            rows = db.scalars(newest_first).all()
        page = rows[:PAGE_SIZE]
        more = write_cursor(page[-1]) if len(rows) > PAGE_SIZE else None
        return JSONResponse({"items": [list_item(row) for row in page], "next_cursor": more})

    @app.get("/v1/checks/{check_id}")
    def get_check(request: Request, check_id: str) -> Response:
        with sessions() as db:
            return JSONResponse(status_document(find(request, check_id, db)))

    @app.delete("/v1/checks/{check_id}", status_code=204)
    def delete_check(request: Request, check_id: str) -> Response:
        with sessions.begin() as db:
            db.delete(find(request, check_id, db))
        files.delete(check_id)  # after the row: the worker sees the row gone and removes what it adds
        return Response(status_code=204)

    @app.get("/v1/checks/{check_id}/result")
    def get_result(request: Request, check_id: str) -> Response:
        with sessions() as db:
            row = find(request, check_id, db)
        return JSONResponse(finished(row))

    def kosit_file(check_id: str, name: FileName) -> bytes:
        """KoSIT's report as it wrote it, or 404 (it was not asked, or wrote no such file)."""
        try:
            data = files.load(check_id, name)
        except FileNotFoundError:
            data = b""
        if not data:
            raise not_found("The official validator has no report for this file.")
        return data

    @app.get("/v1/checks/{check_id}/report")
    def get_report(request: Request, check_id: str, kind: Format = None) -> Response:
        with sessions() as db:
            row = find(request, check_id, db)
        finished(row)
        if kind not in REPORT_FILES:
            raise not_found("There is no report in this format.")
        name, media_type = REPORT_FILES[kind]
        headers = {"Content-Disposition": f'inline; filename="kosit-report-{row.id[:8]}.{kind}"'}
        if kind == "html":
            headers["Content-Security-Policy"] = REPORT_CSP
        return Response(kosit_file(row.id, name), media_type=media_type, headers=headers)

    @app.get("/v1/checks/{check_id}/export")
    def get_export(request: Request, check_id: str, kind: Format = None) -> Response:
        with sessions() as db:
            row = find(request, check_id, db)
        result = finished(row)
        headers = {"Content-Disposition": f'attachment; filename="nocap-check-{row.id[:8]}.{kind}"'}
        if kind == "csv":
            return Response(csv_export(result), media_type="text/csv; charset=utf-8", headers=headers)
        if kind != "pdf":
            raise not_found("There is no export in this format.")
        reports = {}
        for fmt, (name, _) in REPORT_FILES.items():
            if result["links"][f"report_{fmt}"] is not None:
                try:
                    reports[f"kosit-report.{fmt}"] = kosit_file(row.id, name)
                except Problem:  # KoSIT wrote none of this kind: the PDF carries what there is
                    continue
        return Response(pdf_export(result, reports), media_type="application/pdf", headers=headers)

    @app.post("/v1/checks/{check_id}/correction-request")
    def draft_correction_request(request: Request, check_id: str, body: dict[str, Any] | None = None) -> Response:
        """A draft email for the user to send themselves. Reads the stored result only; writes nothing."""
        from nocap.agent import draft_for, mailto, snapshot_of

        with sessions() as db:
            row = find(request, check_id, db)
        result = finished(row)
        language = (body or {}).get("language", "de")
        if language not in ("de", "en") or set(body or {}) - {"language"}:
            raise unsupported_language()
        if not snapshot_of(row.id, result).problems:
            raise nothing_to_ask()
        outcome, shown = draft_for(row.id, result, language)
        logs.event("correction_draft", source=outcome.source, reason=outcome.reason, rules=len(shown.cited_rules))
        return JSONResponse(
            {
                "language": language,
                "subject": shown.subject,
                "body": shown.body,
                "mailto": mailto(shown),
                "source": outcome.source,
                "cited_rules": list(shown.cited_rules),
            }
        )

    return app


def finished(row: CheckRow) -> dict[str, Any]:
    """The result of a done check, or 409."""
    if row.status == "failed":
        raise result_not_ready("The check failed, so there is no result. Please upload the file again.")
    if row.status != "done" or row.result is None:
        raise result_not_ready()
    return row.result


def display_name(filename: str | None) -> str:
    """The uploaded name without folders or control characters, only for showing, never used as a path."""
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(c for c in name if c.isprintable()).strip()[-255:]  # the end keeps the extension


def write_cursor(row: CheckRow) -> str:
    return base64.urlsafe_b64encode(f"{row.created_at.isoformat()}|{row.id}".encode()).decode()


def read_cursor(cursor: str) -> tuple[datetime, str] | None:
    try:
        created, check_id = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        moment = datetime.fromisoformat(created)
    except (binascii.Error, ValueError):  # UnicodeDecodeError is a ValueError
        return None
    return (moment, check_id) if moment.tzinfo is not None and _is_uuid(check_id) else None


def _is_uuid(value: str) -> bool:
    try:
        return str(uuid.UUID(value)) == value
    except ValueError:
        return False
