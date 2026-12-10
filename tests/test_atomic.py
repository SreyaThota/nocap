"""Swapping files into place, with the short retry Windows needs."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from nocap import atomic  # noqa: E402


class ReplaceTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.new, self.target = Path(tmp.name, "new"), Path(tmp.name, "target")
        self.new.write_bytes(b"new")
        self.target.write_bytes(b"old")

    def refusing(self, times: int) -> Any:
        real = os.replace
        calls = iter(range(times))

        def replace(source: Path, target: Path) -> None:
            if next(calls, None) is not None:
                raise PermissionError("held open")
            real(source, target)

        return mock.patch("nocap.atomic.os.replace", side_effect=replace)

    def test_a_target_held_open_for_a_moment_is_replaced_after_all(self) -> None:
        with self.refusing(3), mock.patch("nocap.atomic.time.sleep") as slept:
            atomic.replace(self.new, self.target)
        self.assertEqual(self.target.read_bytes(), b"new")
        self.assertEqual(slept.call_count, 3)

    def test_a_target_that_stays_locked_is_an_error(self) -> None:
        with self.refusing(atomic.ATTEMPTS), mock.patch("nocap.atomic.time.sleep"), self.assertRaises(PermissionError):
            atomic.replace(self.new, self.target)
        self.assertEqual(self.target.read_bytes(), b"old")


if __name__ == "__main__":
    unittest.main()
