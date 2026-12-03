"""Checks that the root `make validate` hands an absolute file path on to validator/Makefile.

Mostly dry-run (`make -n`). One test really runs `make validate` in Docker, because a dry run
can't show that the container's user may write into the report folder (it couldn't, on Linux).
Needs GNU make (and Docker for the real run); skipped (not passed) when they are unavailable,
e.g. on Windows without make. CI fails on any skip (tests/ci.py).
"""

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = "validator/fixtures/01.01a-INVOICE_ubl.xml"


def make(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["make", "--no-print-directory", *args], cwd=ROOT, capture_output=True, text=True, timeout=300
    )


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True).returncode == 0


@unittest.skipUnless(shutil.which("make"), "make is not available")
class RootMakefileTest(unittest.TestCase):
    def test_relative_file_is_mounted_from_its_absolute_folder(self) -> None:
        proc = make("-n", "validate", f"FILE={FIXTURE}")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        fixtures_dir = (ROOT / "validator" / "fixtures").as_posix()
        self.assertIn(f'-v "{fixtures_dir}":/in:ro', proc.stdout)
        self.assertIn('"/in/01.01a-INVOICE_ubl.xml"', proc.stdout)

    def test_missing_file_argument_fails_with_usage(self) -> None:
        proc = make("validate")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("usage: make validate FILE=", proc.stdout)

    def test_cost_report_reads_the_log_by_absolute_path(self) -> None:
        proc = make("-n", "cost-report", "LOG=logs/app.log")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(f'-m nocap.cost_report "{(ROOT / "logs" / "app.log").as_posix()}"', proc.stdout)

    def test_cost_report_without_a_log_fails_with_usage(self) -> None:
        proc = make("cost-report")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("usage: make cost-report LOG=", proc.stdout)

    def test_eval_scores_offline_from_backend(self) -> None:
        proc = make("-n", "eval")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("cd backend && ../.venv/bin/python -m nocap.evaluation", proc.stdout)
        self.assertNotIn("record", proc.stdout)

    def test_lock_keeps_the_pins_unless_told_to_upgrade(self) -> None:
        cases = {
            (): [],
            ("UPGRADE=all",): ["--upgrade"],
            ("UPGRADE=anthropic pydantic",): ["--upgrade-package", "anthropic", "--upgrade-package", "pydantic"],
        }
        for args, upgrade in cases.items():
            with self.subTest(args=args):
                proc = make("-n", "lock", *args)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                compiles = re.findall(r"pip-compile (.*?) pyproject\.toml", proc.stdout)
                self.assertEqual(len(compiles), 2, proc.stdout)  # runtime lock and dev lock, both upgraded alike
                for flags in compiles:
                    words = flags.split()
                    self.assertEqual([w for w in words if w.startswith("--upgrade") or w in upgrade], upgrade)


@unittest.skipUnless(shutil.which("make") and docker_available(), "make or Docker is not available")
class RootMakefileRealRunTest(unittest.TestCase):
    def test_validate_writes_reports_into_a_new_out_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # OUT does not exist yet, so the recipe's own mkdir + chmod is what gets tested.
            out = Path(tmp, "out")
            proc = make("validate", f"FILE={FIXTURE}", f"OUT={out}")
            self.assertEqual(proc.returncode, 0, proc.stdout[-2000:] + proc.stderr[-2000:])
            report = out / "01.01a-INVOICE_ubl-report.xml"
            self.assertTrue(report.exists(), f"no report written: {sorted(p.name for p in out.iterdir())}")
            self.assertIn(b"<rep:accept>", report.read_bytes())


if __name__ == "__main__":
    unittest.main()
