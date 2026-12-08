"""Checks the official KoSIT XRechnung test suite in data/samples/xrechnung.

1. Integrity (stdlib only): every sample is listed in SHA256SUMS and still has its official bytes.
2. Ground truth (needs Docker): the pinned KoSIT validator accepts every sample. A few official
   files carry error-level messages that KoSIT tolerates (extension and CVD scenarios); those are
   pinned below so a change in KoSIT's behaviour shows up as a failing test, not a silent drift.
"""

import hashlib
import shutil
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from ci import slow

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data" / "samples" / "xrechnung"
VALIDATOR_DIR = ROOT / "validator"
IMAGE = "nocap-validator:1.6.3-xr3.0.2-2026-08-31"
NS = {"rep": "http://www.xoev.de/de/validator/varl/1"}

# KoSIT: "Es wird empfohlen das Dokument anzunehmen und zu verarbeiten, da die vorhandenen
# Fehler derzeit toleriert werden." Accepted, but not free of errors.
TOLERATED_ERRORS = {
    "extension/04.05a-INVOICE_uncefact.xml": {"BR-CL-10", "BR-CL-21"},
    "extension/05.01a-INVOICE_ubl.xml": {"BR-CO-16"},
    "technical-cases/cvd/02.01a-cvd_INVOICE_ubl.xml": {"BR-CL-13"},
    "technical-cases/cvd/02.01a-cvd_INVOICE_uncefact.xml": {"BR-CL-13"},
}


def sample_files() -> list[str]:
    return sorted(p.relative_to(SAMPLES).as_posix() for p in SAMPLES.rglob("*.xml"))


def recorded_checksums() -> dict[str, str]:
    lines = (SAMPLES / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    return {name: digest for digest, name in (line.split("  ", 1) for line in lines if line)}


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True).returncode == 0


class SampleIntegrityTest(unittest.TestCase):
    def test_suite_is_complete(self) -> None:
        # 66 standard + 6 extension + 14 technical cases in release v2026-08-31.
        self.assertEqual(len(sample_files()), 86)
        self.assertTrue((SAMPLES / "LICENSE").is_file())

    def test_every_sample_is_listed_and_unchanged(self) -> None:
        recorded = recorded_checksums()
        self.assertEqual(sorted(recorded), sample_files())
        for name, digest in recorded.items():
            with self.subTest(name):
                self.assertEqual(hashlib.sha256((SAMPLES / name).read_bytes()).hexdigest(), digest)


@slow
@unittest.skipUnless(docker_available(), "Docker is not available")
class SampleValidationTest(unittest.TestCase):
    reports: dict[str, ET.Element]
    parsed: dict[str, Any]  # nocap.kosit.KositReport, imported in setUpClass only
    failed: dict[str, str]

    @classmethod
    def setUpClass(cls) -> None:
        # Imported here so the integrity part of this file stays stdlib only.
        sys.path.insert(0, str(ROOT / "backend"))
        from nocap.kosit import KositRun, run_kosit_many

        subprocess.run(
            ["docker", "build", "-q", "-t", IMAGE, str(VALIDATOR_DIR)], check=True, capture_output=True, timeout=600
        )
        # One container run for all files (JVM and config start-up dominate the cost per run), with
        # the app's own docker command (see test_broken.OneDockerCommandTest).
        runs = run_kosit_many(SAMPLES / name for name in sample_files())
        cls.reports, cls.parsed, cls.failed = {}, {}, {}
        for path, run in runs.items():
            name = path.relative_to(SAMPLES).as_posix()
            if isinstance(run, KositRun):
                cls.reports[name] = ET.fromstring(run.report_xml)
                cls.parsed[name] = run.report
            else:
                cls.failed[name] = str(run)

    def test_validator_accepts_whole_suite(self) -> None:
        # Every report must say accept. KoSIT's exit code for a batch only counts rejected files;
        # reading each report names the file that broke.
        self.assertEqual(self.failed, {})
        not_accepted = [n for n, r in self.reports.items() if r.find("rep:assessment/rep:accept", NS) is None]
        self.assertEqual(not_accepted, [])
        self.assertEqual(sorted(self.reports), sample_files())

    def test_every_sample_is_acceptable_with_only_known_tolerated_errors(self) -> None:
        for name, report in self.reports.items():
            with self.subTest(name):
                self.assertIsNotNone(report.find("rep:assessment/rep:accept", NS))
                errors = {
                    m.get("code") for m in report.iterfind(".//rep:message", NS) if m.get("level") in ("error", "fatal")
                }
                self.assertEqual(errors, TOLERATED_ERRORS.get(name, set()))

    def test_every_error_is_tolerated_by_its_scenario(self) -> None:
        # nocap.kosit marks `tolerated` per rule from KoSIT's scenario list (tolerated_rules.json). On an
        # accepted official file that must agree with KoSIT's own "Fehler derzeit toleriert": every error.
        self.assertEqual(sorted(self.parsed), sample_files())
        for name, report in self.parsed.items():
            with self.subTest(name):
                flags = {(f.rule_id, f.tolerated) for f in report.findings if f.severity == "error"}
                self.assertEqual(flags, {(rule, True) for rule in TOLERATED_ERRORS.get(name, set())})


if __name__ == "__main__":
    unittest.main()
