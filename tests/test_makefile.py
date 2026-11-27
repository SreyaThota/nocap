"""Checks that the root `make validate` hands an absolute file path on to validator/Makefile.

Dry-run only (`make -n`): the real Docker run is covered by test_validator.py.
Needs GNU make; skipped (not passed) when make is unavailable, e.g. on Windows without make.
"""

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = "validator/fixtures/01.01a-INVOICE_ubl.xml"


def make(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["make", "--no-print-directory", *args], cwd=ROOT,
                          capture_output=True, text=True, timeout=60)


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


if __name__ == "__main__":
    unittest.main()
