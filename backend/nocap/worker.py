"""`python -m nocap.worker`: takes queued checks one at a time, runs them, and deletes expired ones.

A check is nocap.result.check_file, the same code the command line uses, with KoSIT asked through
the runner (nocap.kosit.run_kosit_http), once more if it gives no answer. Its status moves queued →
reading → validating → explaining → done, or failed when the validator (or anything else) breaks:
then the file was not judged and the user is told to upload it again.

The checks table is the queue (docs/DECISIONS.md, 2026-12-10). A check is claimed by changing its
status only if it is still "queued", so two workers never take the same one. A claim left behind by
a crashed worker is queued again once, then marked failed. Checks older than the retention time are
deleted, rows and files; the file sweep also catches anything a crash left without a row.
"""

from __future__ import annotations

import functools
import logging
import os
import signal
import sys
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, TextIO, cast

from sqlalchemy import CursorResult, delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from nocap import logs
from nocap.checks import RUNNING
from nocap.cli import Parser, parse, refuse
from nocap.db import CheckRow, engine_for
from nocap.explanation import Explanation
from nocap.hints import PreviousCheck
from nocap.kosit import Finding, KositError, KositRun, run_kosit_http
from nocap.model import Invoice
from nocap.result import (
    Checked,
    Explainer,
    Validate,
    berlin_today,
    check_file,
    explainer_from_env,
    result_document,
)
from nocap.settings import Settings, SettingsError
from nocap.spend import SpendSettingsError
from nocap.storage import REPORT_HTML, REPORT_XML, UPLOAD, LocalStorage, Storage

CLAIM_TIMEOUT = timedelta(minutes=10)  # longer than any check; only a crashed worker leaves one this old
MAX_ATTEMPTS = 2
SWEEP_MARGIN = timedelta(hours=1)
CLEANUP_EVERY_S = 60.0
IDLE_WAIT_S = 1.0
ERROR_WAIT_S = 5.0
VALIDATOR_RETRY_WAIT_S = 5.0  # long enough for a restarting runner to answer again
Clock = Callable[[], datetime]


class Gone(Exception):
    """The user deleted the check while it was running."""


@dataclass
class Worker:
    sessions: sessionmaker[Session]
    files: Storage
    validate: Validate
    explainer: Explainer
    retention: timedelta
    clock: Clock = lambda: datetime.now(UTC)
    retry_wait_s: float = VALIDATOR_RETRY_WAIT_S

    def claim(self) -> str | None:
        """The oldest queued check, now this worker's (status "reading"), or None."""
        now = self.clock()
        oldest = (
            select(CheckRow.id)
            .where(CheckRow.status == "queued", CheckRow.delete_after > now)
            .order_by(CheckRow.created_at, CheckRow.id)
            .limit(5)  # if another worker takes the first, try the next
        )
        with self.sessions() as db:
            waiting = db.scalars(oldest).all()
        for check_id in waiting:
            taken = update(CheckRow).where(CheckRow.id == check_id, CheckRow.status == "queued")
            taken = taken.values(status="reading", step_read="active", claimed_at=now, updated_at=now)
            with self.sessions.begin() as db:
                claimed = cast(CursorResult[Any], db.execute(taken.values(attempts=CheckRow.attempts + 1)))
                if claimed.rowcount == 1:
                    return check_id
        return None

    def run(self, check_id: str) -> None:
        """Check one claimed upload and store what came out. Never raises for a failed check."""
        started = time.monotonic()
        with self.sessions() as db:
            row = db.get(CheckRow, check_id)
        if row is None:
            return
        step = "read"
        explained = False

        def validate(xml: bytes) -> KositRun:
            nonlocal step
            if not self._update(check_id, status="validating", step_read="done", step_validate="active"):
                raise Gone
            step = "validate"
            return self._ask(check_id, xml)

        def explain(finding: Finding) -> Explanation:
            nonlocal step, explained
            if not explained:
                self._update(check_id, status="explaining", step_validate="done", step_explain="active")
                step, explained = "explain", True
            return self.explainer.explain(finding)

        try:
            data = self.files.load(check_id, UPLOAD)
            checked = check_file(
                row.file_name,
                data,
                checked_on=berlin_today(self.clock()),
                previous=self.previous(row),
                validate=validate,
                explainer=_Explainer(explain),
            )
            self._finish(row, checked, explained)
        except Gone:
            self.files.delete(check_id)
        except Exception as exc:  # noqa: BLE001 - whatever broke, the file was not judged
            self._fail(check_id, step, exc)
        else:
            outcome = checked.body["validation"]["outcome"]
            logs.event("check_done", check_id=check_id, outcome=outcome, ms=round((time.monotonic() - started) * 1000))

    def _ask(self, check_id: str, xml: bytes) -> KositRun:
        """KoSIT's answer, asked for once more when none came: one hiccup must not fail a check."""
        try:
            return self.validate(xml)
        except KositError as exc:
            logs.event("validator_retry", logging.WARNING, check_id=check_id, error=type(exc).__name__)
            time.sleep(self.retry_wait_s)
            return self.validate(xml)

    def previous(self, row: CheckRow) -> list[PreviousCheck]:
        """This session's earlier checked invoices, oldest first, for the "possible duplicate" hint."""
        earlier = (
            select(CheckRow.id, CheckRow.invoice_key)
            .where(
                CheckRow.session_hash == row.session_hash,
                CheckRow.status == "done",
                CheckRow.id != row.id,
                CheckRow.created_at <= row.created_at,
                CheckRow.delete_after > self.clock(),
                CheckRow.invoice_key.is_not(None),
            )
            .order_by(CheckRow.created_at, CheckRow.id)
        )
        with self.sessions() as db:
            found = db.execute(earlier).all()
        return [PreviousCheck(check_id=i, invoice=Invoice.model_validate(key)) for i, key in found]

    def _finish(self, row: CheckRow, checked: Checked, explained: bool) -> None:
        if checked.kosit is not None:
            self.files.save(row.id, REPORT_XML, checked.kosit.report_xml)
            self.files.save(row.id, REPORT_HTML, checked.kosit.report_html)
        now = self.clock()
        asked = checked.kosit is not None
        counts = checked.body["validation"]["counts"]
        stored = self._update(
            row.id,
            status="done",
            step_read="done",
            step_validate="done" if asked else "skipped",
            step_explain="done" if explained else "skipped",
            outcome=checked.body["validation"]["outcome"],
            error_count=counts["error"] if asked else None,
            result=result_document(row.id, row.created_at, now, row.delete_after, checked),
            invoice_key=invoice_key(checked.invoice),
            claimed_at=None,
        )
        if not stored:  # deleted while it ran: keep nothing
            self.files.delete(row.id)

    def _fail(self, check_id: str, step: str, exc: Exception) -> None:
        logs.event(
            "check_failed", logging.ERROR, check_id=check_id, step=step, error=type(exc).__name__, at=logs.where(exc)
        )
        values: dict[str, Any] = {f"step_{step}": "failed", "error_code": "validator_unavailable"}
        if not self._update(check_id, status="failed", claimed_at=None, **values):
            self.files.delete(check_id)

    def _update(self, check_id: str, **values: Any) -> bool:
        """False when the check no longer exists."""
        change = update(CheckRow).where(CheckRow.id == check_id).values(updated_at=self.clock(), **values)
        with self.sessions.begin() as db:
            return cast(CursorResult[Any], db.execute(change)).rowcount == 1

    def requeue_stale(self) -> None:
        """Claims a crashed worker left behind: queued again once, then failed."""
        cutoff = self.clock() - CLAIM_TIMEOUT
        with self.sessions.begin() as db:
            stale = db.scalars(select(CheckRow).where(CheckRow.status.in_(RUNNING), CheckRow.claimed_at < cutoff))
            for row in stale:
                if row.attempts < MAX_ATTEMPTS:
                    row.status, row.step_read, row.step_validate, row.step_explain = (
                        "queued",
                        "pending",
                        "pending",
                        "pending",
                    )
                else:
                    row.status, row.error_code = "failed", "validator_unavailable"
                    for step in ("step_read", "step_validate", "step_explain"):
                        if getattr(row, step) == "active":
                            setattr(row, step, "failed")
                row.claimed_at, row.updated_at = None, self.clock()
                logs.event("check_stale", logging.WARNING, check_id=row.id, now=row.status, attempts=row.attempts)

    def delete_expired(self) -> None:
        now = self.clock()
        with self.sessions.begin() as db:
            expired = db.scalars(select(CheckRow.id).where(CheckRow.delete_after <= now)).all()
            db.execute(delete(CheckRow).where(CheckRow.id.in_(expired)))
        for check_id in expired:
            self.files.delete(check_id)
        leftover = self.files.sweep(now - self.retention - SWEEP_MARGIN)
        if expired or leftover:
            logs.event("deleted_expired", checks=len(expired), leftover_folders=len(leftover))

    def tidy(self) -> None:
        self.requeue_stale()
        self.delete_expired()

    def drain(self) -> int:
        """Run everything queued now; how many checks that was."""
        done = 0
        while (check_id := self.claim()) is not None:
            self.run(check_id)
            done += 1
        return done

    def work(self, stop: threading.Event) -> None:
        """Until `stop` is set: one check at a time, tidying every minute. A database or disk problem is
        logged and tried again, not a reason to stop."""
        next_tidy = 0.0
        while not stop.is_set():
            try:
                if time.monotonic() >= next_tidy:
                    self.tidy()
                    next_tidy = time.monotonic() + CLEANUP_EVERY_S
                check_id = self.claim()
                if check_id is None:
                    stop.wait(IDLE_WAIT_S)
                else:
                    self.run(check_id)
            except Exception as exc:  # noqa: BLE001 - e.g. the database restarting
                logs.event("worker_error", logging.ERROR, error=type(exc).__name__, at=logs.where(exc))
                stop.wait(ERROR_WAIT_S)


@dataclass(frozen=True)
class _Explainer:
    explain: Callable[[Finding], Explanation]


def invoice_key(invoice: Invoice | None) -> dict[str, Any] | None:
    """What the duplicate hint compares, and nothing more of the invoice."""
    if invoice is None or invoice.number is None:
        return None
    seller = invoice.seller.model_dump(include={"name", "vat_id", "tax_number"})
    return {"syntax": invoice.syntax, "number": invoice.number, "seller": seller}


def worker_for(settings: Settings, env: Mapping[str, str]) -> Worker:
    sessions = sessionmaker(engine_for(settings.database_url), expire_on_commit=False)
    return Worker(
        sessions=sessions,
        files=LocalStorage(settings.storage_dir),
        validate=functools.partial(run_kosit_http, url=settings.kosit_url),
        explainer=explainer_from_env(env, sessions=sessions),  # with a key: the cap and pauses in the database
        retention=settings.retention,
    )


def main(argv: list[str], env: Mapping[str, str] = os.environ, *, err: TextIO | None = None) -> int:
    parser = Parser(
        "python -m nocap.worker",
        "Run queued checks one after the other, with KoSIT asked through the runner at KOSIT_VALIDATOR_URL,"
        " and delete checks older than the retention time. Stops after the current check on SIGTERM."
        " Settings: .env.example.",
    )
    parser.add_argument("--once", action="store_true", help="run what is queued now, delete what expired, exit")
    args = parse(parser, argv)
    if isinstance(args, int):  # argparse has already printed why
        return args
    try:
        settings = Settings.from_env(env)
    except SettingsError as exc:
        return refuse(parser.prog, str(exc), err)
    logs.configure()
    try:
        worker = worker_for(settings, env)
    except SpendSettingsError as exc:  # a key without a cap that can be worked out: refuse, never run uncapped
        return refuse(parser.prog, str(exc), err)
    if args.once:
        worker.tidy()
        worker.drain()
        return 0
    stop = threading.Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    logs.event("worker_started", kosit=settings.kosit_url, retention_hours=settings.retention.total_seconds() / 3600)
    worker.work(stop)
    logs.event("worker_stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
