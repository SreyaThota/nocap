"""Where uploads and KoSIT's reports live: one folder per check, behind a small interface.

A local folder now (shared by the API and the worker containers); S3 in Phase E. Check ids and
file names are NoCap's own (a UUID and three fixed names), never anything a user sent, and both are
checked anyway, so a path can't be built from input.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal, Protocol, get_args

from nocap import atomic

FileName = Literal["upload", "report.xml", "report.html"]
UPLOAD: FileName = "upload"
REPORT_XML: FileName = "report.xml"
REPORT_HTML: FileName = "report.html"


class Storage(Protocol):
    def save(self, check_id: str, name: FileName, data: bytes) -> None: ...

    def load(self, check_id: str, name: FileName) -> bytes:
        """Raises FileNotFoundError if there is no such file."""
        ...

    def delete(self, check_id: str) -> None:
        """Everything stored for this check. Nothing stored is fine."""
        ...

    def sweep(self, older_than: datetime) -> list[str]:
        """Delete every check last written before `older_than`; the ids deleted. A safety net behind the
        rows' own expiry, so nothing a crash left behind outlives the retention time."""
        ...


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self.root = root

    def save(self, check_id: str, name: FileName, data: bytes) -> None:
        folder = self._folder(check_id)
        path = folder / _checked(name)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        handle, temp = tempfile.mkstemp(dir=folder, prefix=".writing-")  # mode 0600
        try:
            with os.fdopen(handle, "wb") as file:
                file.write(data)
            atomic.replace(temp, path)  # readers see the whole file or none
        except BaseException:
            Path(temp).unlink(missing_ok=True)
            raise

    def load(self, check_id: str, name: FileName) -> bytes:
        return (self._folder(check_id) / _checked(name)).read_bytes()

    def delete(self, check_id: str) -> None:
        folder = self._folder(check_id)
        try:
            shutil.rmtree(folder)
        except FileNotFoundError:
            return
        except OSError:  # e.g. the worker wrote a report into it just now: once more, then say so
            shutil.rmtree(folder, ignore_errors=True)
            if folder.exists():
                raise

    def sweep(self, older_than: datetime) -> list[str]:
        if not self.root.is_dir():
            return []
        deleted = []
        for folder in self.root.iterdir():
            if not folder.is_dir() or not _is_check_id(folder.name):
                continue
            try:
                if folder.stat().st_mtime < older_than.timestamp():
                    self.delete(folder.name)
                    deleted.append(folder.name)
            except FileNotFoundError:  # deleted by someone else meanwhile
                continue
        return deleted

    def _folder(self, check_id: str) -> Path:
        if not _is_check_id(check_id):
            raise ValueError("not a check id")
        return self.root / check_id


def _is_check_id(value: str) -> bool:
    try:
        return str(uuid.UUID(value)) == value
    except ValueError:
        return False


def _checked(name: str) -> str:
    if name not in get_args(FileName):
        raise ValueError("not a stored file name")
    return name
