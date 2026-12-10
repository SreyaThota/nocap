"""The local folder storage: whole files, deleted completely, no path built from input."""

import os
import shutil
import sys
import tempfile
import unittest
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from nocap.storage import REPORT_HTML, REPORT_XML, UPLOAD, LocalStorage  # noqa: E402


class LocalStorageTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name, "uploads")
        self.storage = LocalStorage(self.root)
        self.check = str(uuid.uuid4())

    def test_saved_files_come_back_and_leave_nothing_else_behind(self) -> None:
        self.storage.save(self.check, UPLOAD, b"<Invoice/>")
        self.storage.save(self.check, REPORT_XML, b"<report/>")
        self.storage.save(self.check, REPORT_XML, b"<report>2</report>")
        self.assertEqual(self.storage.load(self.check, UPLOAD), b"<Invoice/>")
        self.assertEqual(self.storage.load(self.check, REPORT_XML), b"<report>2</report>")
        self.assertEqual(sorted(p.name for p in (self.root / self.check).iterdir()), ["report.xml", "upload"])
        with self.assertRaises(FileNotFoundError):
            self.storage.load(self.check, REPORT_HTML)

    def test_delete_removes_everything_and_nothing_there_is_fine(self) -> None:
        self.storage.save(self.check, UPLOAD, b"x")
        self.storage.delete(self.check)
        self.assertFalse((self.root / self.check).exists())
        self.storage.delete(self.check)

    def test_a_write_that_fails_leaves_the_old_file_and_no_half_one(self) -> None:
        self.storage.save(self.check, UPLOAD, b"old")
        with mock.patch("nocap.storage.atomic.replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.storage.save(self.check, UPLOAD, b"new")
        self.assertEqual([p.name for p in (self.root / self.check).iterdir()], ["upload"])
        self.assertEqual(self.storage.load(self.check, UPLOAD), b"old")

    def test_delete_tries_once_more_when_the_folder_is_busy(self) -> None:
        self.storage.save(self.check, UPLOAD, b"x")
        real = shutil.rmtree
        tries: list[bool] = []

        def busy_once(path: Path, ignore_errors: bool = False) -> None:
            tries.append(ignore_errors)
            if len(tries) == 1:
                raise OSError("busy")
            real(path, ignore_errors=ignore_errors)

        with mock.patch("nocap.storage.shutil.rmtree", side_effect=busy_once):
            self.storage.delete(self.check)
        self.assertEqual((tries, (self.root / self.check).exists()), ([False, True], False))

    def test_delete_says_so_when_the_files_stay(self) -> None:
        self.storage.save(self.check, UPLOAD, b"x")
        stuck = mock.patch("nocap.storage.shutil.rmtree", side_effect=[OSError("busy"), None])
        with stuck, self.assertRaisesRegex(OSError, "busy"):
            self.storage.delete(self.check)

    def test_sweep_passes_over_a_check_deleted_while_it_looks(self) -> None:
        self.storage.save(self.check, UPLOAD, b"x")
        with mock.patch.object(LocalStorage, "delete", side_effect=FileNotFoundError):
            self.assertEqual(self.storage.sweep(datetime.now(UTC) + timedelta(hours=1)), [])

    def test_no_path_is_built_from_anything_but_a_check_id_and_the_three_names(self) -> None:
        for check_id in ("..", "../x", self.check.upper(), "{" + self.check + "}", self.check.replace("-", "")):
            with self.subTest(check_id), self.assertRaisesRegex(ValueError, "not a check id"):
                self.storage.save(check_id, UPLOAD, b"x")
        with self.assertRaisesRegex(ValueError, "not a stored file name"):
            self.storage.save(self.check, "../upload", b"x")  # type: ignore[arg-type]  # the mistake under test
        self.assertFalse(self.root.exists())

    def test_sweep_deletes_only_checks_older_than_the_limit(self) -> None:
        now = datetime.now(UTC)
        old, new = str(uuid.uuid4()), str(uuid.uuid4())
        for check_id in (old, new):
            self.storage.save(check_id, UPLOAD, b"x")
        stale = (now - timedelta(hours=30)).timestamp()
        os.utime(self.root / old, (stale, stale))
        (self.root / "not-a-check").mkdir()
        os.utime(self.root / "not-a-check", (stale, stale))
        self.assertEqual(self.storage.sweep(now - timedelta(hours=25)), [old])
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), sorted([new, "not-a-check"]))

    def test_sweep_of_a_folder_that_does_not_exist_yet(self) -> None:
        self.assertEqual(self.storage.sweep(datetime.now(UTC)), [])


if __name__ == "__main__":
    unittest.main()
