"""Checks the broken test invoices in data/broken against cases.json.

1. Up to date (stdlib only): every file is exactly what generate.py builds from the official
   samples, and every file has a case.
2. Ground truth (needs Docker): the pinned KoSIT validator rejects every file with exactly the
   expected error-level rules. Warnings and information messages are not pinned.
"""

import importlib.util
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BROKEN = ROOT / "data" / "broken"
VALIDATOR_DIR = ROOT / "validator"
IMAGE = "nocap-validator:1.6.3-xr3.0.2-2026-08-31"
NS = {"rep": "http://www.xoev.de/de/validator/varl/1"}

_spec = importlib.util.spec_from_file_location("broken_generate", BROKEN / "generate.py")
generate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(generate)
CASES = generate.load_cases()


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True).returncode == 0


class BrokenFilesTest(unittest.TestCase):
    def test_at_least_ten_cases_with_unique_ids(self) -> None:
        ids = [case["id"] for case in CASES]
        self.assertGreaterEqual(len(ids), 10)
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_case_says_why_and_what_kosit_reports(self) -> None:
        for case in CASES:
            with self.subTest(case["id"]):
                self.assertTrue(case["why"].strip())
                self.assertEqual(case["expected"]["assessment"], "reject")
                self.assertIsInstance(case["expected"]["scenario_matched"], bool)
                self.assertEqual(case["expected"]["errors"], sorted(set(case["expected"]["errors"])))

    def test_files_match_generator(self) -> None:
        for case in CASES:
            with self.subTest(case["id"]):
                self.assertEqual((BROKEN / f"{case['id']}.xml").read_bytes(), generate.build(case))

    def test_no_file_without_a_case(self) -> None:
        on_disk = sorted(p.stem for p in BROKEN.glob("*.xml"))
        self.assertEqual(on_disk, sorted(case["id"] for case in CASES))

    def test_edit_that_matches_twice_is_refused(self) -> None:
        case = {
            "id": "ambiguous",
            "source": "xrechnung/standard/01.01a-INVOICE_ubl.xml",
            "edits": [{"find": "<cbc:ID>VAT</cbc:ID>", "replace": ""}],
        }
        with self.assertRaises(ValueError):
            generate.build(case)


@unittest.skipUnless(docker_available(), "Docker is not available")
class BrokenValidationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        subprocess.run(
            ["docker", "build", "-q", "-t", IMAGE, str(VALIDATOR_DIR)], check=True, capture_output=True, timeout=600
        )
        cls._tmp = tempfile.TemporaryDirectory()
        out = Path(cls._tmp.name)
        # The container runs as its own non-root user (uid 10001). A temp dir is 0700 and owned by
        # us, so on Linux KoSIT could not write its report (Docker Desktop ignores this, CI does not).
        out.chmod(0o777)
        # One container run for all files; exit code is non-zero by design (all are rejected).
        subprocess.run(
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
                f"{BROKEN}:/in:ro",
                "-v",
                f"{out}:/out",
                IMAGE,
                *(f"/in/{case['id']}.xml" for case in CASES),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=600,
        )
        cls.reports = {}
        for case in CASES:
            report = out / f"{case['id']}-report.xml"
            if report.exists():
                cls.reports[case["id"]] = ET.parse(report).getroot()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_every_file_has_a_report(self) -> None:
        self.assertEqual(sorted(self.reports), sorted(case["id"] for case in CASES))

    def test_every_file_is_rejected_with_the_expected_rules(self) -> None:
        for case in CASES:
            with self.subTest(case["id"]):
                report = self.reports[case["id"]]
                expected = case["expected"]
                self.assertIsNotNone(report.find("rep:assessment/rep:reject", NS))
                self.assertEqual(report.find("rep:scenarioMatched", NS) is not None, expected["scenario_matched"])
                errors = {
                    m.get("code") for m in report.iterfind(".//rep:message", NS) if m.get("level") in ("error", "fatal")
                }
                self.assertEqual(sorted(errors), expected["errors"])


if __name__ == "__main__":
    unittest.main()
