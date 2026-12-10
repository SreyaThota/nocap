"""A check as the API sees it: the session it belongs to and the JSON the contract defines for it.

Shared by the API (which creates and reads checks) and the worker (which moves them through
queued → reading → validating → explaining → done, or failed).
"""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta
from typing import Any, Literal

from nocap.db import CheckRow
from nocap.result import timestamp

Status = Literal["queued", "reading", "validating", "explaining", "done", "failed"]
StepState = Literal["pending", "active", "done", "skipped", "failed"]
RUNNING: tuple[Status, ...] = ("reading", "validating", "explaining")

SESSION_COOKIE = "nocap_session"
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")  # secrets.token_urlsafe(32)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def is_session_token(value: str | None) -> bool:
    return value is not None and _TOKEN.fullmatch(value) is not None


def session_hash(token: str) -> str:
    """What the database keeps of a session: enough to match it, not enough to use it."""
    return hashlib.sha256(token.encode()).hexdigest()


def new_check(check_id: str, session: str, file_name: str, size: int, now: datetime, retention: timedelta) -> CheckRow:
    return CheckRow(
        id=check_id,
        session_hash=session_hash(session),
        created_at=now,
        updated_at=now,
        delete_after=now + retention,
        file_name=file_name,
        file_size=size,
        status="queued",
        step_read="pending",
        step_validate="pending",
        step_explain="pending",
        attempts=0,
    )


def link(check_id: str) -> str:
    return f"/v1/checks/{check_id}"


def status_document(row: CheckRow) -> dict[str, Any]:
    """CheckStatus in the contract."""
    return {
        "id": row.id,
        "status": row.status,
        "steps": [
            {"key": "read", "state": row.step_read},
            {"key": "validate", "state": row.step_validate},
            {"key": "explain", "state": row.step_explain},
        ],
        "created_at": timestamp(row.created_at),
        "updated_at": timestamp(row.updated_at),
        "file": {"name": row.file_name, "size_bytes": row.file_size},
        "error": validator_unavailable() if row.status == "failed" else None,
        "links": {"self": link(row.id), "result": f"{link(row.id)}/result" if row.status == "done" else None},
    }


def list_item(row: CheckRow) -> dict[str, Any]:
    """CheckListItem in the contract."""
    return {
        "id": row.id,
        "file_name": row.file_name,
        "created_at": timestamp(row.created_at),
        "status": row.status,
        "outcome": row.outcome,
        "error_count": row.error_count,
        "links": {"self": link(row.id)},
    }


def validator_unavailable() -> dict[str, Any]:
    """The error of a failed check: it has no result, because the file was never judged."""
    return {
        "type": "https://nocap.example/problems/validator-unavailable",
        "title": "Validator unavailable",
        "status": 503,
        "code": "validator_unavailable",
        "detail": "The official validator did not answer in time. Your file was not checked. Please try again.",
    }
