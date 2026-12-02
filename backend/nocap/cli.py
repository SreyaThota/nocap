"""What every `python -m nocap.<tool>` has in common: the same answers to the same mistakes.

- `-h` / `--help`: usage and what the tool does on stdout, exit 0.
- An unknown option, a missing argument or a file that isn't there: one plain line on stderr that
  names the tool and the problem, exit 2. Never argparse's two-line usage dump, never a traceback:
  a typo in a demo should read like a sentence, not like a crash.

Each tool's `main(argv)` returns its exit code instead of calling sys.exit, so tests can run it
in-process; `parse` turns argparse's SystemExit back into that code.

Standard library only.
"""

from __future__ import annotations

import argparse
import sys
import textwrap
from collections.abc import Iterable
from datetime import date
from pathlib import Path
from typing import NoReturn, TextIO


class Parser(argparse.ArgumentParser):
    def __init__(self, prog: str, description: str, epilog: str | None = None) -> None:
        super().__init__(
            prog=prog,
            description=textwrap.fill(description, 100),  # the epilog keeps its own line breaks
            epilog=epilog,
            allow_abbrev=False,  # `--res` is a typo, not `--resume`: record makes paid requests
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )

    def error(self, message: str) -> NoReturn:
        self.exit(2, f"{self.prog}: {message} (see {self.prog} --help)\n")


def parse(parser: argparse.ArgumentParser, argv: list[str]) -> argparse.Namespace | int:
    """The parsed arguments, or the exit code when argparse is done already (help shown, or an error)."""
    try:
        return parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)


def refuse(prog: str, message: str, err: TextIO | None = None) -> int:
    """Says what is wrong in one line on stderr and gives the usage-error exit code."""
    print(f"{prog}: {message}", file=err or sys.stderr)
    return 2


def missing_file(paths: Iterable[Path]) -> str | None:
    """The plain line for the first path that is not a readable file, None if they all are."""
    for path in paths:
        if not path.is_file():
            return f"no such file: {path}"
    return None


def missing_folder(path: Path) -> str | None:
    """The plain line when the folder an output file would go into does not exist."""
    folder = path.parent
    return None if folder.is_dir() else f"no such folder: {folder} (for {path})"


def day(text: str) -> date:
    """argparse type for a day: YYYY-MM-DD, with a message a person can act on."""
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a day: {text!r}, expected YYYY-MM-DD") from None
