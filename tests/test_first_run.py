"""docs/FIRST_RUN.md can be followed word for word on the day the key arrives. No API call.

1. Every `python -m nocap.<tool> ...` line on the page is parsed by that tool's real parser and
   accepted. The parse is stopped right there, so nothing is sent, written or started.
2. The page covers the whole run: record, record --resume, scoring.
3. The --max-usd on the page is at least the code's upper bound for recording that model, so the
   recording always fits under it; and the bound the page quotes is the code's.
4. Every file the page names or links exists (the recordings folder is the one the page creates),
   and `.env`, where the key goes, is git-ignored.
5. The summary lines the page explains are the ones `record` prints.
6. The set-up makes the .venv the way `make venv` does (same lock file, same pip flags, nothing
   left out), with the Python version the project and the lock use, and its check line runs.
7. The .env loader line, run by real PowerShell on sample .env files, loads only the two variables,
   with or without quotes and spaces, and never an empty key.
"""

import argparse
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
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
SET_UP = TEXT.split("## Set up once", 1)[1].split("\n## ", 1)[0]
LINES = [line for block in BLOCKS for line in block.splitlines()]
POWERSHELL = shutil.which("pwsh") or shutil.which("powershell")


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
        self.assertIn(["record", "--real", "--max-usd", self.limit(), OUT], argvs)
        self.assertIn(["record", "--real", "--resume", "--max-usd", self.limit(), OUT], argvs)
        self.assertIn([], argvs)  # the self-check plus every recording, as CI runs it
        self.assertIn([OUT], argvs)

    def limit(self) -> str:
        limits: set[str] = set(re.findall(r"--max-usd ([\d.]+)", TEXT))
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
        total = len(load_references())
        cases = load_references()[:2]
        data = record(
            FakeMessages(*(message(json.dumps(c.reference.model_dump())) for c in cases)).create, MODEL, cases
        )
        lines = record_summary(data, total, 2).splitlines()
        explained = [
            "`mode:` `REAL API RUN`",
            "`run metadata:`",
            f"`N of {total} cases recorded with {MODEL}`",
            "`outcomes:`",
            "`cost:`",
            "`tokens in/out:`",
            "`cache tokens:`",
            "`prompt cache:` `seen` or `not seen`",
            "`latency median/max:`",
            "`all-check pass rate:`",
        ]
        printed = [
            "mode: FAKE/RECORDED — NOT A REAL-MODEL SCORE",
            f"run metadata: model {MODEL}; prompt explain-v1; guards guards-v1; date",
            f"2 of {total} cases recorded with {MODEL}",
            "outcomes:",
            "cost:",
            "tokens in/out:",
            "cache tokens:",
            "prompt cache: seen",
            "latency median/max:",
            "all-check pass rate:",
        ]
        for doc, start, line in zip(explained, printed, lines, strict=True):
            with self.subTest(doc):
                self.assertIn(f"- {doc}", TEXT)
                self.assertTrue(line.startswith(start), line)
        outcomes = next(line for line in lines if line.startswith("outcomes:"))
        for label in ("ready", "rejected by a guard", "invalid output", "refused", "API error"):
            self.assertIn(label, outcomes)
            self.assertIn(label, TEXT)


class SetUpTest(unittest.TestCase):
    def test_the_venv_is_made_like_make_venv(self) -> None:
        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
        recipe = re.search(r"^venv:\n((?:\t.*\n)+)", makefile, re.MULTILINE)
        assert recipe
        # make venv is exactly: create the venv, install the lock. If it ever does more, so must the page.
        self.assertEqual(len(recipe[1].splitlines()), 2, recipe[1])
        self.assertIn("python3 -m venv .venv", recipe[1])
        make = re.search(r"pip install (.*) -r (\S+)", recipe[1])
        page = re.search(r"^\.venv\\Scripts\\python\.exe -m pip install (.*) -r (\S+)$", SET_UP, re.MULTILINE)
        assert make and page
        self.assertEqual(page[2].replace("\\", "/"), make[2])
        self.assertEqual(set(page[1].split()) - {"-q"}, set(make[1].split()) - {"-q"})
        self.assertIn("\npy -3.12 -m venv .venv\n", SET_UP)

    def test_the_python_version_is_the_one_the_project_and_the_lock_use(self) -> None:
        pyproject = (ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('requires-python = ">=3.12,<3.13"', pyproject)
        lock = (ROOT / "backend" / "requirements-dev.lock").read_text(encoding="utf-8")
        self.assertIn("autogenerated by pip-compile with Python 3.12\n", lock)
        self.assertEqual(set(re.findall(r"py -(\d+\.\d+)", SET_UP)), {"3.12"})
        self.assertIn("must print `Python 3.12.`", SET_UP)

    def test_the_check_line_runs(self) -> None:
        line = next(line for line in LINES if line.startswith(".venv\\Scripts\\python.exe -c "))
        code = re.fullmatch(r'\.venv\\Scripts\\python\.exe -c "(.*)"', line)
        assert code
        printed = subprocess.run([sys.executable, "-c", code[1]], capture_output=True, text=True, check=True).stdout
        self.assertRegex(printed, rf"^Python {re.escape(sys.version.split()[0])} \| anthropic \d+\.\d+")

    def test_later_steps_use_the_venv_it_makes(self) -> None:
        later = TEXT.split("## 1. Put the key in `.env`", 1)[1]
        runs = re.findall(r"^(\S*python\.exe) ", later, re.MULTILINE)
        self.assertGreaterEqual(len(runs), 4)
        self.assertEqual(set(runs), {"..\\.venv\\Scripts\\python.exe"})  # run from backend/: the root .venv


@unittest.skipIf(POWERSHELL is None, "PowerShell is not available")
class EnvLoaderTest(unittest.TestCase):
    """Runs the page's step-2 lines (loader + check) in PowerShell, from backend/ next to a sample .env."""

    def load(self, env_file: bytes) -> list[str]:
        loader = next(line for line in LINES if line.startswith("Get-Content ..\\.env "))
        check = next(line for line in LINES if line.startswith("if ($env:ANTHROPIC_API_KEY)"))
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / ".env").write_bytes(env_file)
            (Path(tmp) / "backend").mkdir()
            script = Path(tmp) / "load.ps1"
            script.write_text(f'{loader}\n{check}\n"[$env:ANTHROPIC_API_KEY][$env:NOCAP_MODEL]"\n', encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if k.upper() not in ("ANTHROPIC_API_KEY", "NOCAP_MODEL")}
            ps = [str(POWERSHELL), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)]
            done = subprocess.run(ps, cwd=Path(tmp) / "backend", env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout.splitlines()

    def test_plain_values_with_bom_crlf_and_equals_in_the_key(self) -> None:
        env = "﻿ANTHROPIC_API_KEY=sk-ant-a=b\r\nNOCAP_MODEL=claude-haiku-5-5\r\nDATABASE_URL=postgresql://x\r\n"
        env += "# ANTHROPIC_API_KEY=commented-out\r\n"
        self.assertEqual(
            self.load(env.encode()), ["key loaded, model claude-haiku-5-5", "[sk-ant-a=b][claude-haiku-5-5]"]
        )

    def test_quotes_and_spaces_are_removed(self) -> None:
        env = b" ANTHROPIC_API_KEY = \"sk-ant-q\" \nNOCAP_MODEL='claude-haiku-5-5'\n"
        self.assertEqual(self.load(env), ["key loaded, model claude-haiku-5-5", "[sk-ant-q][claude-haiku-5-5]"])

    def test_an_empty_key_sets_nothing(self) -> None:
        for env in (b"ANTHROPIC_API_KEY=\nNOCAP_MODEL=claude-haiku-5-5\n", b'ANTHROPIC_API_KEY=""\n'):
            with self.subTest(env=env):
                self.assertEqual(self.load(env)[0], "no key: check .env")

    def test_the_template_as_copied_loads_no_key(self) -> None:
        template = (ROOT / ".env.example").read_bytes()
        self.assertEqual(self.load(template), ["no key: check .env", "[][claude-haiku-5-5]"])


if __name__ == "__main__":
    unittest.main()
