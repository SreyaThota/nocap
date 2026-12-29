"""Errors as RFC 9457 problem details, with the contract's codes, titles and texts."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

MEDIA_TYPE = "application/problem+json"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # contract: FileTooLargeProblem.limit_bytes


class Problem(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        title: str,
        detail: str,
        *,
        headers: dict[str, str] | None = None,
        **extra: Any,
    ) -> None:
        super().__init__(code)
        self.status = status
        self.body: dict[str, Any] = {"type": f"https://nocap.example/problems/{code.replace('_', '-')}"}
        self.body |= {"title": title, "status": status, "detail": detail, "code": code, **extra}
        self.headers = headers

    def response(self) -> JSONResponse:
        return JSONResponse(self.body, status_code=self.status, headers=self.headers, media_type=MEDIA_TYPE)


def not_found(detail: str = "This check does not exist or was deleted.") -> Problem:
    return Problem(404, "not_found", "Check not found", detail)


def result_not_ready(detail: str = "The check is still running. Fetch the result when status is done.") -> Problem:
    return Problem(409, "result_not_ready", "Result not ready", detail)


def nothing_to_ask() -> Problem:
    detail = "KoSIT reported no error to ask the sender about."
    return Problem(409, "nothing_to_ask", "Nothing to ask the sender about", detail)


def unsupported_language() -> Problem:
    detail = 'Ask for {"language": "de"} or {"language": "en"}.'
    return Problem(400, "unsupported_language", "Unsupported language", detail)


def unsupported_type() -> Problem:
    detail = "Upload an XRechnung (.xml) or a ZUGFeRD/Factur-X invoice (.pdf)."
    return Problem(415, "unsupported_type", "Unsupported file type", detail)


def file_too_large(size: int | None) -> Problem:
    """`size` is None when the request did not say how long it is."""
    if size is None:
        detail = "The file is larger than 10 MB."
    else:
        detail = f"The file is {size / (1024 * 1024):.1f} MB. The limit is 10 MB."
    return Problem(413, "file_too_large", "File too large", detail, limit_bytes=MAX_UPLOAD_BYTES)


def add_handlers(app: FastAPI) -> None:
    @app.exception_handler(Problem)
    def problem(request: Request, exc: Problem) -> JSONResponse:
        return exc.response()

    @app.exception_handler(RequestValidationError)
    def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        return unsupported_type().response()  # only the upload has input FastAPI validates

    @app.exception_handler(HTTPException)
    def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        if exc.status_code == 400:  # a body that is not readable multipart
            return unsupported_type().response()
        if exc.status_code == 413:  # nocap.api.guard stopped a body without a length
            return file_too_large(None).response()
        title = "Method not allowed" if exc.status_code == 405 else "Not found"
        error = Problem(exc.status_code, "not_found", title, "There is nothing at this address.")
        error.headers = dict(exc.headers) if exc.headers else None
        return error.response()
