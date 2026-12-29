"""scripts/server-health.sh: the disk and backup checks, against a fake S3 bucket (tests/fake_s3.py).

The cert, services and smoke checks need the production stack behind Caddy; they were run by hand
against it (docs/walkthroughs/E.md). Here: the logic that decides OK or PROBLEM.
"""

import os
import secrets
import shutil
import subprocess
import time
import unittest
from pathlib import Path

from fake_s3 import FakeS3

ROOT = Path(__file__).resolve().parents[1]
SH = shutil.which("sh")
KEY_ID = "AKIAFAKEFORTESTS0001"


@unittest.skipUnless(SH and shutil.which("curl"), "needs sh and curl")
class ServerHealthTest(unittest.TestCase):
    def setUp(self) -> None:
        self.secret = secrets.token_hex(20)

    def run_health(self, checks: str, fake: FakeS3 | None = None, **changes: str) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "NOCAP_HEALTH_CHECKS": checks, **changes}
        if fake is not None:
            env |= {
                "NOCAP_BACKUP_BUCKET": fake.bucket,
                "NOCAP_BACKUP_KEY_ID": KEY_ID,
                "NOCAP_BACKUP_SECRET": self.secret,
                "NOCAP_BACKUP_URL": fake.url,
            }
        assert SH
        return subprocess.run(
            [SH, "scripts/server-health.sh"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60, check=False
        )

    def test_disk_below_the_limit_is_ok_and_above_is_a_problem(self) -> None:
        ok = self.run_health("disk", NOCAP_HEALTH_DISK_PERCENT="101", NOCAP_HEALTH_DISK_PATH=str(ROOT))
        full = self.run_health("disk", NOCAP_HEALTH_DISK_PERCENT="0", NOCAP_HEALTH_DISK_PATH=str(ROOT))
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertRegex(ok.stdout, r"disk\s+OK\s+\d+ % used")
        self.assertEqual(full.returncode, 1)
        self.assertRegex(full.stdout, r"disk\s+PROBLEM")

    def test_a_backup_from_this_morning_is_ok(self) -> None:
        now = int(time.time())
        with FakeS3("nocap-backups", KEY_ID, self.secret) as fake:
            fake.objects[f"backups/{now - 30 * 3600}.dump"] = b"old"
            fake.objects[f"backups/{now - 3 * 3600}.dump"] = b"new"
            result = self.run_health("backup", fake)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, r"backup\s+OK\s+newest backup is 3 hours old")
        self.assertNotIn(self.secret, result.stdout + result.stderr)

    def test_only_old_backups_or_none_is_a_problem(self) -> None:
        now = int(time.time())
        with FakeS3("nocap-backups", KEY_ID, self.secret) as fake:
            empty = self.run_health("backup", fake)
            fake.objects[f"backups/{now - 27 * 3600}.dump"] = b"old"
            fake.objects["notes/123.dump"] = b"not a backup"
            old = self.run_health("backup", fake)
        self.assertEqual(empty.returncode, 1)
        self.assertIn("no backup found", empty.stdout)
        self.assertEqual(old.returncode, 1)
        self.assertIn("27 hours old", old.stdout)

    def test_a_bucket_it_cannot_read_is_a_problem_not_a_pass(self) -> None:
        with FakeS3("nocap-backups", KEY_ID, self.secret) as fake:
            fake.objects[f"backups/{int(time.time())}.dump"] = b"new"
            self.secret = "wrong"
            result = self.run_health("backup", fake)
        self.assertEqual(result.returncode, 1)
        self.assertIn("no backup found", result.stdout)

    def test_every_check_runs_even_after_a_problem(self) -> None:
        result = self.run_health("disk nonsense disk", NOCAP_HEALTH_DISK_PERCENT="0", NOCAP_HEALTH_DISK_PATH=str(ROOT))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.count("PROBLEM"), 3)
        self.assertIn("server health: 3 problem(s)", result.stdout)


if __name__ == "__main__":
    unittest.main()
