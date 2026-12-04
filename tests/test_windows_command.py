"""The documented Windows validator command runs on a default Windows machine.

Windows refuses every script by default (execution policy Restricted), so a plain
`.\\validator\\validate.ps1 -File ...` fails for a stranger with "running scripts is disabled".
The docs therefore show `powershell -ExecutionPolicy Bypass -File .\\validator\\validate.ps1 ...`:
the flag applies to that one process and changes no setting on the machine. A permanent
policy change is never suggested (decided 2026-12-03, task P2-82).

Checked here: every doc that tells you to run validate.ps1 carries the flag, no doc suggests the
permanent change, and the command from validator/README.md really loads the script.
"""

import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "validator" / "README.md"
# The docs say `powershell` (Windows PowerShell, on every Windows); CI on Linux only has pwsh.
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")

PREFIX = "powershell -ExecutionPolicy Bypass -File "
# A run of the script: its path followed by its -File argument.
RUN = re.compile(r"(\S*validate\.ps1) -File ")
# Built from two parts so this file never matches its own search.
PERMANENT = "Set-" + "ExecutionPolicy"
# Both PowerShells name the failing cmdlet; only Windows PowerShell 5.1 also prints its error id.
RESOLVE_PATH = "Resolve-Path"


def tracked(*patterns: str) -> list[Path]:
    """Committed files matching the git pathspecs (untracked scratch files are not docs)."""
    out = subprocess.run(["git", "ls-files", *patterns], cwd=ROOT, capture_output=True, text=True, check=True)
    return [ROOT / name for name in out.stdout.splitlines()]


def runs_without_flag(text: str) -> list[str]:
    """Every validate.ps1 run in the text that is not started through `powershell -ExecutionPolicy Bypass -File`."""
    bad = []
    for match in RUN.finditer(text):
        before = text[: match.start()]
        if not before.endswith(PREFIX):
            bad.append(text[max(0, match.start() - 40) : match.end()])
    return bad


def readme_command() -> str:
    """The one line in validator/README.md's powershell block."""
    blocks: list[str] = re.findall(r"```powershell\n(.*?)```", README.read_text(encoding="utf-8"), re.DOTALL)
    if len(blocks) != 1:
        raise AssertionError(f"validator/README.md: expected one powershell block, found {len(blocks)}")
    lines = blocks[0].strip().splitlines()
    if len(lines) != 1:
        raise AssertionError(f"validator/README.md: expected one command line, found {lines}")
    return lines[0]


class DocumentedCommandTest(unittest.TestCase):
    def test_readme_command_carries_the_per_process_flag(self) -> None:
        self.assertTrue(readme_command().startswith(PREFIX + ".\\validator\\validate.ps1 -File "), readme_command())

    def test_readme_says_why_and_that_nothing_on_the_machine_changes(self) -> None:
        text = " ".join(README.read_text(encoding="utf-8").split())
        self.assertIn("running scripts is disabled", text)
        self.assertIn("applies only to this one PowerShell process and changes no setting", text)

    def test_every_documented_run_carries_the_flag(self) -> None:
        files = tracked("*.md", "*.ps1", "Makefile", "*/Makefile")
        self.assertIn(README, files)
        bad = {
            str(f.relative_to(ROOT)): runs for f in files if (runs := runs_without_flag(f.read_text(encoding="utf-8")))
        }
        self.assertEqual(bad, {})

    def test_no_doc_suggests_a_permanent_policy_change(self) -> None:
        files = tracked("*.md", "*.ps1", "*.py", "*.yml", "*.yaml", "Makefile", "*/Makefile")
        bad = [str(f.relative_to(ROOT)) for f in files if PERMANENT.lower() in f.read_text(encoding="utf-8").lower()]
        self.assertEqual(bad, [])

    def test_a_run_without_the_flag_is_caught(self) -> None:
        self.assertEqual(runs_without_flag(PREFIX + ".\\validator\\validate.ps1 -File x.xml"), [])
        self.assertEqual(len(runs_without_flag("run `.\\validator\\validate.ps1 -File x.xml`")), 1)
        self.assertEqual(len(runs_without_flag("powershell -File .\\validator\\validate.ps1 -File x.xml")), 1)


@unittest.skipIf(POWERSHELL is None, "PowerShell is not available")
class DocumentedCommandRunsTest(unittest.TestCase):
    """Runs the README line on a missing invoice: the script must load and stop at Resolve-Path.

    No Docker needed: the script resolves the file before it builds anything. A refused script
    fails with the error id UnauthorizedAccess instead. The cmdlet name and error id are checked, not
    the message, because the message is translated on a German Windows. The cmdlet name, not its error
    id ResolvePathCommand: pwsh 7 (CI) prints errors in its short view, which leaves the id out.
    """

    def run_line(self, line: str) -> subprocess.CompletedProcess[str]:
        args = line.split()
        args[0] = str(POWERSHELL)
        if sys.platform != "win32":  # pwsh on Linux (CI) wants / in paths
            args = [a.replace("\\", "/") for a in args]
        return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=120)

    def test_readme_command_loads_the_script(self) -> None:
        line = readme_command().rsplit(" ", 1)[0] + " .\\does-not-exist.xml"
        done = self.run_line(line)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(RESOLVE_PATH, done.stderr)
        self.assertNotIn("UnauthorizedAccess", done.stderr)

    def test_without_bypass_windows_refuses_the_script(self) -> None:
        # Proves the flag is what makes the difference. Only Windows has execution policies;
        # pwsh on Linux ignores them, so there the line must simply not be refused either.
        line = readme_command().replace("-ExecutionPolicy Bypass", "-ExecutionPolicy Restricted")
        line = line.rsplit(" ", 1)[0] + " .\\does-not-exist.xml"
        done = self.run_line(line)
        self.assertNotEqual(done.returncode, 0)
        if sys.platform == "win32":
            self.assertIn("UnauthorizedAccess", done.stderr)
            self.assertNotIn(RESOLVE_PATH, done.stderr)
        else:
            self.assertIn(RESOLVE_PATH, done.stderr)


if __name__ == "__main__":
    unittest.main()
