"""JSON log lines for the API and the worker. Never anything from an invoice or its file name.

Every nocap.* logger writes one JSON object per line to stdout. Errors are logged as the exception's
type and the places in the code, never its message: a message can quote the file it came from.
"""

from __future__ import annotations

import json
import logging
import sys
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO

logger = logging.getLogger("nocap")


def configure(stream: TextIO | None = None) -> None:
    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))  # the messages are JSON already
    logger.handlers[:] = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)  # its warnings can quote the PDF they are about


def event(name: str, level: int = logging.INFO, **fields: Any) -> None:
    moment = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    logger.log(level, json.dumps({"time": moment, "event": name, **fields}, ensure_ascii=False))


def where(exc: BaseException) -> list[str]:
    """The code locations of an exception, newest last: enough to find it, nothing from the data."""
    return [f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in traceback.extract_tb(exc.__traceback__)]
