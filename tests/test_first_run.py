"""docs/FIRST_RUN.md can be followed word for word on the day the key arrives. No API call.

1. Every `python -m nocap.<tool> ...` line on the page is parsed by that tool's real parser and
   accepted. The parse is stopped right there, so nothing is sent, written or started.
2. The page covers the whole run: record, record --resume, scoring.
3. The --max-usd on the page is at least the code's upper bound for recording that model, so the
   recording always fits under it; and the bound the page quotes is the code's.
4. Every file the page names or links exists (the recordings folder is the one the page creates),
   and `.env`, where the key goes, is git-ignored.
5. The summary lines the page explains are the ones `record` prints.
"""

import argparse
import importlib
import json
import re
import subprocess
import sys
import unittest
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from test_claude import FakeMessages, message  # noqa: E402

from nocap.evaluation import load_references, record, record_summary, recording_cost_bound  # noqa: E402

DOC = ROOT / "docs" / "FIRST_RUN.md"
TEXT = DOC.read_text(encoding="utf-8")
BLOCKS = re.findall(r"^```powershell\n(.*?)^```", TEXT, re.MULTILINE | re.DOTALL)
COMMAND = re.compile(r"-m (nocap\.\w+)(.*)$")
OUT = "x.json"  # stands in for $out, the file name the page sets once
MODEL = "claude-haiku-5-5"


class Parsed(Exception):
    """Raised instead of running the command: the parser accepted every argument."""


def accept(self: argparse.ArgumentParser, args: list[str] | None = None, namespace: object = None) -> None:
    parsed, extra = argparse.ArgumentParser.parse_known_args(self, args)
    if extra:
        self.error(f"unrecognized arguments: {' '.join(extra)}")
    raise Parsed(parsed)


def commands() -> list[tuple[str, list[str]]]:
    found = []
    for block in BLOCKS:
        for line in block.splitlines():
            if match := COMMAND.search(line):
                found.append((match[1], match[2].replace("$out", OUT).split()))
    return found


class FirstRunTest(unittest.TestCase):
    def test_every_command_is_accepted_by_its_parser(self) -> None:
        self.assertGreaterEqual(len(commands()), 4)
        for module, argv in commands():
            with self.subTest(module=module, argv=argv):
                main = importlib.import_module(module).main
                with (
                    mock.patch.object(argparse.ArgumentParser, "parse_args", accept),
                    mock.patch("anthropic.Anthropic") as client,
                ):
                    with self.assertRaises(Parsed):
                        main(argv, env={})  # parsing comes before the key check: no key needed
                    client.assert_not_called()

    def test_a_wrong_command_would_be_caught(self) -> None:
        from nocap.evaluation import main

        with mock.patch.object(argparse.ArgumentParser, "parse_args", accept), mock.patch("sys.stderr"):
            for argv in (["record", "--max", "0.30", OUT], ["record", "--max-usd", "abc", OUT], ["record"]):
                with self.subTest(argv=argv):
                    self.assertEqual(main(argv, env={}), 2)

    def test_the_page_covers_record_resume_and_scoring(self) -> None:
        argvs = [argv for module, argv in commands() if module == "nocap.evaluation"]
        self.assertIn(["record", "--max-usd", self.limit(), OUT], argvs)
        self.assertIn(["record", "--resume", "--max-usd", self.limit(), OUT], argvs)
        self.assertIn([], argvs)  # the self-check plus every recording, as CI runs it
        self.assertIn([OUT], argvs)

    def limit(self) -> str:
        limits = set(re.findall(r"--max-usd ([\d.]+)", TEXT))
        self.assertEqual(len(limits), 1, limits)  # the same limit everywhere on the page
        return limits.pop()

    def test_the_limit_fits_the_whole_recording(self) -> None:
        bound = recording_cost_bound(load_references(), MODEL)
        self.assertGreaterEqual(Decimal(self.limit()), bound)
        cents = bound.quantize(Decimal("0.01"), rounding=ROUND_CEILING)
        self.assertIn(f"costs at most **{cents} USD**", TEXT)
        self.assertIn(f"compare with the {cents} USD bound", TEXT)
        self.assertIn(f'$out = "..\\data\\eval\\recorded\\{MODEL}-', TEXT)

    def test_every_named_file_exists_and_env_is_ignored(self) -> None:
        links = [link for link in re.findall(r"\]\(([^)#]+)", TEXT) if "://" not in link]
        named = re.findall(r"`((?:backend|data|docs|tests)/[\w./-]+|\.env\.example)`", TEXT)
        self.assertGreater(len(links) + len(named), 8)
        for path in [(DOC.parent / link).resolve() for link in links] + [ROOT / name for name in named]:
            with self.subTest(path=path):
                if path == ROOT / "data/eval/recorded/":
                    self.assertIn("New-Item -ItemType Directory -Force ..\\data\\eval\\recorded\n", TEXT)
                    continue
                self.assertTrue(path.exists(), path)
        for name in re.findall(r"`(tests/test_\w+\.py)`", TEXT):
            self.assertTrue((ROOT / name).is_file(), name)
        ignored = subprocess.run(["git", "check-ignore", "-q", ".env"], cwd=ROOT, check=False)
        self.assertEqual(ignored.returncode, 0, ".env must be git-ignored")

    def test_the_summary_lines_it_explains_are_printed_by_record(self) -> None:
        cases = load_references()[:2]
        data = record(
            FakeMessages(*(message(json.dumps(c.reference.model_dump())) for c in cases)).create, MODEL, cases
        )
        lines = record_summary(data, 32, 2).splitlines()
        explained = [
            f"`N of 32 cases recorded with {MODEL}`",
            "`outcomes:`",
            "`cost:`",
            "`cache tokens:`",
            "`prompt cache:` `seen` or `not seen`",
        ]
        printed = [f"2 of 32 cases recorded with {MODEL}", "outcomes:", "cost:", "cache tokens:", "prompt cache: seen"]
        for doc, start, line in zip(explained, printed, lines, strict=True):
            with self.subTest(doc):
                self.assertIn(f"- {doc}", TEXT)
                self.assertTrue(line.startswith(start), line)
        for label in ("ready", "rejected by a guard", "invalid output", "refused", "API error"):
            self.assertIn(label, lines[1])
            self.assertIn(label, TEXT)


if __name__ == "__main__":
    unittest.main()
