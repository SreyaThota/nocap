"""Runs the pinned KoSIT validator image on the fixtures and checks the real XML report.

Phase 0 done-when: an official file validates, a broken file is rejected with its rule id.
Needs Docker; skipped (not passed) when Docker is unavailable.
"""

import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from ci import slow

ROOT = Path(__file__).resolve().parents[1]
VALIDATOR_DIR = ROOT / "validator"
FIXTURES = VALIDATOR_DIR / "fixtures"
IMAGE = "nocap-validator:1.6.3-xr3.0.2-2026-08-31"
NS = {"rep": "http://www.xoev.de/de/validator/varl/1"}


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True).returncode == 0


def validate(fixture: str, out_dir: Path) -> tuple[int, ET.Element]:
    proc = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--read-only",
            "--tmpfs",
            "/tmp",
            "--tmpfs",
            "/jansi:exec,size=4m",
            "-v",
            f"{FIXTURES}:/in:ro",
            "-v",
            f"{out_dir}:/out",
            IMAGE,
            f"/in/{fixture}",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    report = out_dir / fixture.replace(".xml", "-report.xml")
    assert report.exists(), f"no report written. stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    return proc.returncode, ET.parse(report).getroot()


def error_codes(report: ET.Element) -> set[str]:
    # Every KoSIT message has a code; a missing one fails here (KeyError) instead of hiding as None.
    return {m.attrib["code"] for m in report.iterfind(".//rep:message", NS) if m.get("level") in ("error", "fatal")}


@slow
@unittest.skipUnless(docker_available(), "Docker is not available")
class KositValidatorTest(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory[str]
    out: Path

    @classmethod
    def setUpClass(cls) -> None:
        subprocess.run(
            ["docker", "build", "-q", "-t", IMAGE, str(VALIDATOR_DIR)], check=True, capture_output=True, timeout=600
        )
        cls._tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls._tmp.name)
        # The container runs as its own non-root user (uid 10001). A temp dir is 0700 and owned by
        # us, so on Linux KoSIT could not write its report (Docker Desktop ignores this, CI does not).
        cls.out.chmod(0o777)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_engine_and_config_versions_are_pinned(self) -> None:
        _, report = validate("01.01a-INVOICE_ubl.xml", self.out)
        self.assertEqual(report.findtext("rep:engine/rep:name", namespaces=NS), "KoSIT Validator 1.6.3")
        matched = report.find("rep:scenarioMatched", NS)
        assert matched is not None, "report names no matched scenario"
        scenario = ET.tostring(matched, encoding="unicode")
        self.assertIn("XRechnung", scenario)
        self.assertIn("3.0.2", scenario)

    def test_official_samples_are_acceptable(self) -> None:
        for fixture in ("01.01a-INVOICE_ubl.xml", "01.01a-INVOICE_uncefact.xml"):
            with self.subTest(fixture):
                code, report = validate(fixture, self.out)
                self.assertEqual(code, 0)
                self.assertIsNotNone(report.find("rep:assessment/rep:accept", NS))
                self.assertEqual(error_codes(report), set())

    def test_missing_buyer_reference_is_rejected_with_br_de_15(self) -> None:
        code, report = validate("broken-no-buyer-reference_ubl.xml", self.out)
        self.assertNotEqual(code, 0)
        self.assertIsNotNone(report.find("rep:assessment/rep:reject", NS))
        self.assertEqual(error_codes(report), {"BR-DE-15"})


if __name__ == "__main__":
    unittest.main()
