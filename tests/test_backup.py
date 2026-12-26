"""scripts/backup.sh against a fake S3 bucket (tests/fake_s3.py): upload, signature, encryption, 24 h deletion.

The dump itself is a fixed file here (NOCAP_BACKUP_DUMP_FILE); the real pg_dump and the restore
were run against the production compose stack (docs/walkthroughs/E.md).
"""

import os
import secrets
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from fake_s3 import FakeS3

ROOT = Path(__file__).resolve().parents[1]
SH = shutil.which("sh")
KEY_ID = "AKIAFAKEFORTESTS0001"


@unittest.skipUnless(SH and shutil.which("curl"), "needs sh and curl")
class BackupTest(unittest.TestCase):
    def setUp(self) -> None:
        self.secret = secrets.token_hex(20)
        self.dump = Path(tempfile.mkdtemp()) / "nocap.dump"
        self.dump.write_bytes(b"PGDMP" + secrets.token_bytes(500))
        self.addCleanup(shutil.rmtree, self.dump.parent)

    def run_backup(self, fake: FakeS3, **changes: str) -> subprocess.CompletedProcess[str]:
        env = {
            **os.environ,
            "NOCAP_BACKUP_BUCKET": fake.bucket,
            "NOCAP_BACKUP_KEY_ID": KEY_ID,
            "NOCAP_BACKUP_SECRET": self.secret,
            "NOCAP_BACKUP_URL": fake.url,
            "NOCAP_BACKUP_DUMP_FILE": str(self.dump),
            "NOCAP_BACKUP_KEEP_HOURS": "",
            **changes,
        }
        assert SH
        return subprocess.run(
            [SH, "scripts/backup.sh"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60, check=False
        )

    def test_uploads_a_signed_encrypted_copy_of_the_dump(self) -> None:
        with FakeS3("nocap-backups", KEY_ID, self.secret) as fake:
            result = self.run_backup(fake)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(fake.refused, [])
        [key] = fake.objects
        self.assertRegex(key, r"^backups/\d{10}\.dump$")
        self.assertEqual(fake.objects[key], self.dump.read_bytes())
        self.assertIn(key, fake.encrypted)
        self.assertNotIn(self.secret, result.stdout + result.stderr)

    def test_deletes_backups_older_than_23_hours_and_keeps_newer_ones(self) -> None:
        now = int(time.time())
        with FakeS3("nocap-backups", KEY_ID, self.secret) as fake:
            fake.objects[f"backups/{now - 30 * 3600}.dump"] = b"yesterday"
            fake.objects[f"backups/{now - 24 * 3600}.dump"] = b"one day"
            fake.objects[f"backups/{now - 2 * 3600}.dump"] = b"this morning"
            fake.objects["notes/readme.txt"] = b"not a backup"
            result = self.run_backup(fake)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        left = sorted(fake.objects)
        self.assertNotIn(f"backups/{now - 30 * 3600}.dump", left)
        self.assertNotIn(f"backups/{now - 24 * 3600}.dump", left)
        self.assertIn(f"backups/{now - 2 * 3600}.dump", left)
        self.assertIn("notes/readme.txt", left)
        self.assertEqual(len([k for k in left if k.startswith("backups/")]), 2)
        self.assertIn("hours old", result.stdout)

    def test_a_wrong_key_fails_and_stores_nothing(self) -> None:
        with FakeS3("nocap-backups", KEY_ID, self.secret) as fake:
            result = self.run_backup(fake, NOCAP_BACKUP_SECRET="not-the-secret")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(fake.objects, {})
        self.assertTrue(fake.refused)

    def test_missing_settings_and_an_empty_dump_are_refused(self) -> None:
        with FakeS3("nocap-backups", KEY_ID, self.secret) as fake:
            missing = self.run_backup(fake, NOCAP_BACKUP_BUCKET="")
            self.dump.write_bytes(b"")
            empty = self.run_backup(fake)
        self.assertEqual(missing.returncode, 1)
        self.assertIn("NOCAP_BACKUP_BUCKET", missing.stderr)
        self.assertEqual(empty.returncode, 1)
        self.assertIn("not uploading", empty.stdout)
        self.assertEqual(fake.objects, {})


if __name__ == "__main__":
    unittest.main()
