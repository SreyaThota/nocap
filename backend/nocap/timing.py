"""How long one check takes, measured: `python -m nocap.timing PATH [PATH ...]` (from backend/, Docker running).

Runs check_file with the API off on every .xml and .pdf file under the given files and folders, one
after the other, exactly as the app checks an upload: one file = one KoSIT container
(nocap.kosit.run_kosit), never the batched run the tests use (run_kosit_many). So the numbers include
a container start per file, which is what a user waits for today. With `--runner URL` each file is
posted to the KoSIT runner instead (validator/README.md), the way the API worker asks KoSIT: the same
command, started in a long-running container.

Each check is split into three steps, measured around the validator call without changing check_file:
- pre-KoSIT: reading the file, finding the format, taking the XML out of a PDF;
- KoSIT: the validator call (container start, JVM, XRechnung configuration, the check, the report);
- after: reading the invoice summary, the headline, the explanations (API off: the written ones or
  `unavailable`), the sanity hints.
A file decided before KoSIT (not an e-invoice, a ZUGFeRD profile not allowed or not covered) has no
KoSIT step; its whole time counts as pre-KoSIT and it is left out of the KoSIT row. Those files are
also counted by why they were decided (the result's invalid_reason, or not_covered, plus the profile
if there is one), so "invalid" never hides which files KoSIT did not see.

Prints the number of files, the outcomes, and median, 95th percentile and maximum seconds per file
for each step and the total. A file where the validator itself failed is counted and named, and left
out of the times. Exit 0 when every file got a result, 1 if the validator failed on any, 2 for a
usage error (nocap.cli).

One laptop run is not a server benchmark: the numbers are for spotting where the time goes.
"""

from __future__ import annotations

import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

from nocap.cli import Parser, parse, refuse
from nocap.cost_report import percentile
from nocap.kosit import KositError, KositRun, run_kosit_http
from nocap.result import Validate, berlin_today, check_file, explainer_from_env, validate_with_kosit

Clock = Callable[[], float]
STEPS = ("pre-KoSIT", "KoSIT", "after", "total")


@dataclass(frozen=True)
class FileTime:
    """One file's check, in milliseconds. `kosit_ms` is None if KoSIT was not asked; then `decided`
    says why, e.g. "no_embedded_xml" or "not_covered EXTENDED"."""

    name: str
    outcome: str
    pre_ms: int
    kosit_ms: int | None
    after_ms: int
    decided: str | None = None

    @property
    def total_ms(self) -> int:
        return self.pre_ms + (self.kosit_ms or 0) + self.after_ms

    def step_ms(self, step: str) -> int | None:
        return {"pre-KoSIT": self.pre_ms, "KoSIT": self.kosit_ms, "after": self.after_ms, "total": self.total_ms}[step]


def invoice_files(paths: Iterable[Path]) -> list[Path]:
    """Every .xml and .pdf file: a file as given, a folder searched recursively. Sorted, no duplicates."""
    found: set[Path] = set()
    for path in paths:
        if path.is_dir():
            found.update(p for p in path.rglob("*") if p.is_file() and p.suffix.lower() in (".xml", ".pdf"))
        else:
            found.add(path)
    return sorted(found)


def time_file(path: Path, *, validate: Validate, clock: Clock = time.perf_counter) -> FileTime:
    """Check one file with the API off and time its steps. Raises KositError if the validator fails."""
    marks: list[float] = []

    def timed(xml: bytes) -> KositRun:
        marks.append(clock())
        try:
            return validate(xml)
        finally:
            marks.append(clock())

    explainer = explainer_from_env({})  # no key in this mapping: always ApiOff, whatever the shell has
    start = clock()
    checked = check_file(path.name, path.read_bytes(), checked_on=berlin_today(), validate=timed, explainer=explainer)
    end = clock()
    validation = checked.body["validation"]
    outcome = str(validation["outcome"])
    if not marks:
        return FileTime(path.name, outcome, _ms(start, end), None, 0, _decided(validation, checked.body["format"]))
    asked, answered = marks
    return FileTime(path.name, outcome, _ms(start, asked), _ms(asked, answered), _ms(answered, end))


CONTAINER_PER_FILE = "one KoSIT container per file, as the app does"
RUNNER = "the KoSIT runner, one KoSIT run per file, as the API worker does"


def report(times: list[FileTime], failed: list[str], *, how: str = CONTAINER_PER_FILE) -> str:
    out = [
        f"files checked       {len(times)} (API off, {how})",
        f"outcomes            {', '.join(f'{k} {v}' for k, v in sorted(Counter(t.outcome for t in times).items()))}",
    ]
    if failed:
        out.append(f"validator failed    {len(failed)}: {', '.join(failed)} (not in the times)")
    asked = sum(t.kosit_ms is not None for t in times)
    out.append(f"KoSIT asked         {asked} of {len(times)}")
    decided = Counter(t.decided or "unknown" for t in times if t.kosit_ms is None)
    if decided:
        why = ", ".join(f"{k} {v}" for k, v in sorted(decided.items(), key=lambda kv: (-kv[1], kv[0])))
        out.append(f"before KoSIT        {len(times) - asked}: {why}")
    out.append("")
    out.append(f"{'seconds per file':<18}{'files':>6}{'median':>9}{'p95':>9}{'max':>9}")
    for step in STEPS:
        values = [ms for t in times if (ms := t.step_ms(step)) is not None]
        if not values:
            out.append(f"{step:<18}{0:>6}{'-':>9}{'-':>9}{'-':>9}")
            continue
        p50, p95, top = percentile(values, 50), percentile(values, 95), max(values)
        out.append(f"{step:<18}{len(values):>6}{_s(p50):>9}{_s(p95):>9}{_s(top):>9}")
    return "\n".join(out)


def _decided(validation: Any, fmt: Any) -> str:
    """Why a file never reached KoSIT: its invalid_reason (or not_covered), plus the profile if known."""
    reason = str(validation.get("invalid_reason") or validation["outcome"])
    profile = fmt.get("profile") if isinstance(fmt, dict) else None
    return f"{reason} {profile}" if profile else reason


def _ms(start: float, end: float) -> int:
    return round((end - start) * 1000)


def _s(ms: int) -> str:
    return f"{ms / 1000:.2f}"


def runner_validate(url: str) -> Validate:
    """Validate by posting the document to the KoSIT runner at `url`, as the API worker does."""

    def validate(xml: bytes) -> KositRun:
        return run_kosit_http(xml, url=url)

    return validate


def main(
    argv: list[str],
    *,
    validate: Validate = validate_with_kosit,
    clock: Clock = time.perf_counter,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    out, err = out or sys.stdout, err or sys.stderr
    parser = Parser(
        "python -m nocap.timing",
        "Check every .xml and .pdf file under the given files and folders with the API off, one KoSIT"
        " container per file as the app does (Docker must be running), and print median, p95 and max"
        " seconds per file for the steps pre-KoSIT, KoSIT and after. Exit 0 if every file got a result,"
        " 1 if the validator failed on any, 2 for a usage error.",
    )
    parser.add_argument("paths", nargs="+", type=Path, metavar="PATH", help="an invoice file or a folder of them")
    parser.add_argument(
        "--runner",
        metavar="URL",
        help="post each file to the KoSIT runner at URL (validator/README.md) instead of starting a container",
    )
    args = parse(parser, argv)
    if isinstance(args, int):  # argparse has already printed why
        return args
    for path in args.paths:
        if not path.exists():
            return refuse(parser.prog, f"no such file or folder: {path}", err)
    if args.runner:
        validate = runner_validate(args.runner)
    files = invoice_files(args.paths)
    if not files:
        return refuse(parser.prog, "no .xml or .pdf file found", err)
    times: list[FileTime] = []
    failed: list[str] = []
    for path in files:
        try:
            times.append(time_file(path, validate=validate, clock=clock))
        except KositError:
            failed.append(path.name)
    out.write(report(times, failed, how=RUNNER if args.runner else CONTAINER_PER_FILE) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
