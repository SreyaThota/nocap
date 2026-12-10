"""Swapping files into place, with the short retry Windows needs."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from nocap import atomic  # noqa: E402


class ReplaceTest(unittest.TestCase):
    def test_the_new_file_takes_the_place_of_the_old_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            new, target = Path(tmp, "new"), Path(tmp, "target")
            new.write_bytes(b"new")
            target.write_bytes(b"old")
            atomic.replace(new, target)
            self.assertEqual(target.read_bytes(), b"new")
            self.assertFalse(new.exists())

    # Below the disk is faked: a real lock on top of the faked ones would change the counts.

    def test_a_target_held_open_for_a_moment_is_tried_again(self) -> None:
        answers = [PermissionError("held open")] * 3 + [None]
        sleeping = mock.patch("nocap.atomic.time.sleep")
        with mock.patch("nocap.atomic.os.replace", side_effect=answers) as swapped, sleeping as slept:
            atomic.replace("new", Path("target"))
        self.assertEqual(swapped.call_args_list, [mock.call("new", Path("target"))] * 4)
        self.assertEqual(slept.call_count, 3)

    def test_a_target_that_stays_locked_is_an_error(self) -> None:
        locked = mock.patch("nocap.atomic.os.replace", side_effect=PermissionError("held open"))
        with locked as swapped, mock.patch("nocap.atomic.time.sleep"), self.assertRaises(PermissionError):
            atomic.replace("new", Path("target"))
        self.assertEqual(swapped.call_count, atomic.ATTEMPTS)


if __name__ == "__main__":
    unittest.main()
