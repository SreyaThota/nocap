"""Every nocap command line fails politely (backend/nocap/cli.py). Run as real `python -m` processes.

1. `-h` / `--help` (also for `evaluation record` and `evaluation preview`): usage on stdout, nothing
   on stderr, exit 0. Before this, `python -m nocap.evaluation --help` read "--help" as a file name
   and died with FileNotFoundError and a traceback.
2. An unknown or misspelt option, a missing argument, a bad day: one line on stderr that names the
   command, exit 2, nothing on stdout.
3. A file that isn't there, or an output folder that isn't there: the same, one line, exit 2.
4. The list below is every nocap module with a `__main__` block: a new CLI that isn't in it fails.

No case reaches Docker, the API or a file write: each stops at argument checking.
"""

import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

from ci import slow

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
GONE = "no-such-folder"  # relative to backend/, and checked not to exist

HELP = {
    "nocap.evaluation": [
        ["--help"],
        ["-h"],
        ["record", "--help"],
        ["preview", "-h"],
        ["estimate", "--help"],
    ],
    "nocap.result": [["--help"], ["-h"]],
    "nocap.review_sheet": [["--help"], ["-h"]],
    "nocap.cost_report": [["--help"], ["-h"]],
    "nocap.de_strings": [["--help"], ["-h"]],
    "nocap.demo": [["--help"], ["-h"]],
    "nocap.timing": [["--help"], ["-h"]],
    "nocap.db": [["--help"], ["-h"]],
    "nocap.worker": [["--help"], ["-h"]],
    "nocap.compare": [["--help"], ["-h"]],
    "nocap.agent": [["--help"], ["-h"]],
}

USAGE_ERRORS = {
    "nocap.evaluation": [
        ["--nope"],
        ["record"],
        ["record", "--res", "x.json"],  # never taken for --resume: record makes paid requests
        ["preview", "--json", "x.json"],
        [f"{GONE}/recording.json"],
        ["record", f"{GONE}/x.json"],
        ["preview", f"{GONE}/x.json"],
    ],
    "nocap.result": [[], ["--nope", "x.xml"], [f"{GONE}/invoice.xml"], [f"{GONE}/i.xml", "--day", "02.12.2026"]],
    "nocap.review_sheet": [[], ["--nope", "x.md"], [f"{GONE}/sheet.md"]],
    "nocap.cost_report": [[], ["--nope", "x.log"], [f"{GONE}/app.log"]],
    "nocap.de_strings": [[], ["--nope", "x.md"], ["a.md", "b.md"], [f"{GONE}/DE_REVIEW.md"]],
    "nocap.demo": [[], ["--nope", "x.md"], ["a.md", "b.md"], [f"{GONE}/DEMO.md"]],
    "nocap.timing": [[], ["--nope", "x.xml"], [f"{GONE}/invoice.xml"], [GONE]],
    "nocap.db": [["--nope"], ["head"]],
    "nocap.worker": [["--nope"], ["twice"]],
    "nocap.compare": [
        ["--nope"],
        ["run", "--nope", "x.jsonl"],
        ["run", "--max", "1", "x.jsonl"],  # never taken for --max-usd
        ["run", f"{GONE}/run.jsonl"],
        ["report", f"{GONE}/run.jsonl"],
        ["judge", "--real", "--max-usd", "1", f"{GONE}/run.jsonl"],
    ],
    "nocap.agent": [[], ["--nope", "x.json"], ["send", "x.json"], ["trace", f"{GONE}/r.json"], ["sheet", f"{GONE}/s.md"]],
}


def run(module: str, argv: list[str]) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "NOCAP_MODEL")}
    return subprocess.run(
        [sys.executable, "-m", module, *argv],
        cwd=BACKEND,
        env={**env, "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )


class HelpTest(unittest.TestCase):
    def test_help_prints_usage_and_exits_0(self) -> None:
        for module, cases in HELP.items():
            for argv in cases:
                with self.subTest(module=module, argv=argv):
                    proc = run(module, argv)
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    self.assertEqual(proc.stderr, "")
                    command = f"python -m {module}" + (
                        f" {argv[0]}" if argv[0] in ("record", "preview", "estimate") else ""
                    )
                    self.assertTrue(proc.stdout.startswith(f"usage: {command} ["), proc.stdout)

    def test_evaluation_help_names_the_other_commands(self) -> None:
        out = run("nocap.evaluation", ["--help"]).stdout
        self.assertIn("python -m nocap.evaluation record [--real] [--resume] --max-usd N OUT.json", out)
        self.assertIn("python -m nocap.evaluation preview [--excerpt] OUT", out)
        self.assertIn("python -m nocap.evaluation estimate [--json]", out)


@slow
class UsageErrorTest(unittest.TestCase):
    def test_one_plain_line_and_exit_2(self) -> None:
        self.assertFalse((BACKEND / GONE).exists())
        for module, cases in USAGE_ERRORS.items():
            for argv in cases:
                with self.subTest(module=module, argv=argv):
                    proc = run(module, argv)
                    self.assertEqual(proc.returncode, 2, proc.stderr)
                    self.assertEqual(proc.stdout, "")
                    self.assertNotIn("Traceback", proc.stderr)
                    self.assertEqual(proc.stderr.count("\n"), 1, proc.stderr)
                    self.assertTrue(proc.stderr.startswith(f"python -m {module}"), proc.stderr)
        self.assertFalse((BACKEND / GONE).exists())


class EveryCliTest(unittest.TestCase):
    def test_every_module_with_a_main_block_is_listed(self) -> None:
        main_block = re.compile(r'^if __name__ == "__main__":', re.MULTILINE)
        found = {
            f"nocap.{path.stem}"
            for path in (BACKEND / "nocap").glob("*.py")
            if main_block.search(path.read_text(encoding="utf-8"))
        }
        self.assertEqual(found, set(HELP))
        self.assertEqual(set(USAGE_ERRORS), set(HELP))


if __name__ == "__main__":
    unittest.main()
