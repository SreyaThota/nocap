"""The app works with the API off: every test file gives a complete, schema-valid result without a key.

Phase 2 is done only when this holds. No ANTHROPIC_API_KEY means nothing leaves NoCap, and the user
still gets the whole result: KoSIT's verdict, the headline, every finding with KoSIT's own message,
and for each error the explanation `unavailable` (the UI then shows kosit_message).

1. Offline: without a key, explainer_from_env gives ApiOff, and a whole check in a fresh Python
   process never imports the anthropic SDK.
2. With Docker and the ZUGFeRD files: every upload NoCap has test files for goes through check_file
   with the explainer from an empty environment: the 86 KoSIT XRechnung samples, all 116 PDFs of the
   pinned ZUGFeRD set (invoices, MINIMUM / BASIC-WL, FeRD's report and attachment PDFs) and every
   file in data/broken (XML, and the broken ZUGFeRD PDFs built from some of them). KoSIT's reports
   come from the same container runs tests/test_prompt_official.py and tests/test_broken.py use
   (one run each per process). Each result must validate against the contract's CheckResult and be
   complete; the totals are pinned so a change in what KoSIT or the detection says shows here.
3. End to end, exactly what a user runs: `python -m nocap.result FILE` as its own process, no key in
   its environment, real KoSIT in Docker, on one red invoice (business-rule errors) and one green.
   Exit 0, the whole result on stdout, the one API-off line on stderr and nothing else there.
"""

import hashlib
import json
import os
import subprocess
import sys
import unittest
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from test_broken import broken_reports, docker_available  # noqa: E402
from test_example_sources import SOURCES as KOSIT_SOURCES  # noqa: E402
from test_openapi import load_spec, validator_for  # noqa: E402
from test_prompt_official import XRECHNUNG, official_invoices, official_reports  # noqa: E402
from test_zugferd_samples import fetch  # noqa: E402

from nocap.explanation import Explanation  # noqa: E402
from nocap.kosit import KositRun, parse_report  # noqa: E402
from nocap.result import API_OFF, ApiOff, check_file, explainer_from_env, result_document  # noqa: E402

UNAVAILABLE = Explanation.unavailable().model_dump(mode="json")
BROKEN = ROOT / "data" / "broken"
DAY = date(2026, 12, 1)
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
ID = "e5f6a7b8-c9d0-4e1f-8a2b-3c4d5e6f7a04"


class NoKeyTest(unittest.TestCase):
    def test_no_key_means_api_off(self) -> None:
        for env in ({}, {"ANTHROPIC_API_KEY": ""}, {"ANTHROPIC_API_KEY": "  ", "NOCAP_MODEL": "claude-opus-5-5"}):
            with self.subTest(env=env):
                self.assertIsInstance(explainer_from_env(env), ApiOff)

    def test_a_check_without_a_key_never_loads_the_sdk(self) -> None:
        # A fresh process: other tests in this run may have imported anthropic already.
        script = (
            "import sys\n"
            "from datetime import date\n"
            "from nocap.kosit import KositRun, parse_report\n"
            "from nocap.result import check_file, explainer_from_env\n"
            "raw = open(sys.argv[2], 'rb').read()\n"
            "checked = check_file('f.xml', open(sys.argv[1], 'rb').read(), checked_on=date(2026, 12, 1),\n"
            "    validate=lambda xml: KositRun(parse_report(raw), raw, b''), explainer=explainer_from_env({}))\n"
            "assert checked.body['findings'], 'expected findings to explain'\n"
            "print('anthropic' in sys.modules)\n"
        )
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        env["PYTHONPATH"] = str(ROOT / "backend")
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                script,
                str(BROKEN / "cii-no-seller-vat-id.xml"),
                str(ROOT / "tests" / "fixtures" / "kosit-reports" / "cii-no-seller-vat-id-report.xml"),
            ],
            capture_output=True,
            text=True,
            env=env,
            timeout=120,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "False")


def uploads() -> list[tuple[str, Path]]:
    """(kind, path) for every file we check: XRechnung XML, ZUGFeRD PDF, broken XML and PDF."""
    files = [("xrechnung", p) for p in sorted(XRECHNUNG.rglob("*.xml"))]
    files += [("zugferd", p) for p in sorted(fetch.FILES.rglob("*.pdf"))]
    files += [("broken", p) for p in sorted([*BROKEN.glob("*.xml"), *BROKEN.glob("*.pdf")])]
    return files


def reports_by_xml() -> dict[str, bytes]:
    """sha256 of the XML KoSIT got → its report, from the shared container runs."""
    reports = official_reports()
    by_hash = {hashlib.sha256(xml).hexdigest(): reports[name] for name, (_, xml) in official_invoices().items()}
    for case_id, raw in broken_reports().items():
        by_hash[hashlib.sha256((BROKEN / f"{case_id}.xml").read_bytes()).hexdigest()] = raw
    return by_hash


class EveryFileWithoutTheApiTest(unittest.TestCase):
    schema: Draft202012Validator
    reports: dict[str, bytes]
    documents: dict[str, tuple[str, dict[str, Any]]]

    @classmethod
    def setUpClass(cls) -> None:
        missing = fetch.problems()
        if missing or not docker_available():
            message = "needs Docker and `python data/samples/zugferd/fetch.py`: " + "; ".join(missing or ["no Docker"])
            if os.environ.get("NOCAP_REQUIRE_SAMPLES") == "1":
                raise AssertionError(message)
            raise unittest.SkipTest(message)
        cls.schema = validator_for(load_spec(), "/components/schemas/CheckResult")
        cls.reports = reports_by_xml()
        cls.documents = {}
        for kind, path in uploads():
            checked = check_file(
                path.name, path.read_bytes(), checked_on=DAY, validate=cls.recorded, explainer=explainer_from_env({})
            )
            cls.documents[str(path.relative_to(ROOT))] = (kind, result_document(ID, NOW, NOW, NOW, checked))

    @classmethod
    def recorded(cls, xml: bytes) -> KositRun:
        raw = cls.reports.get(hashlib.sha256(xml).hexdigest())
        if raw is None:
            raise AssertionError("no KoSIT report for this XML: it was not in the shared container runs")
        return KositRun(parse_report(raw), raw, b"")

    def test_every_result_is_complete(self) -> None:
        for name, (_, doc) in self.documents.items():
            with self.subTest(name):
                self.schema.validate(doc)
                validation, summary = doc["validation"], doc["summary"]
                expected = "profile_not_covered" if validation["outcome"] == "not_covered" else None
                self.assertEqual(summary["code"], expected or validation["invalid_reason"] or validation["outcome"])
                for lang in ("de", "en"):
                    self.assertTrue(summary[lang]["headline"].strip())
                asked = validation["assessment"] is not None
                self.assertEqual(doc["links"]["report_xml"] is not None, asked)
                severities = Counter(f["severity"] for f in doc["findings"])
                self.assertEqual(validation["counts"], {s: severities[s] for s in ("error", "warning", "information")})
                for f in doc["findings"]:
                    self.assertTrue(f["kosit_message"].strip(), f["id"])
                    self.assertEqual(f["explanation"], UNAVAILABLE if f["severity"] == "error" else None)

    def test_totals(self) -> None:
        kinds = Counter(kind for kind, _ in self.documents.values())
        self.assertEqual(kinds, {"xrechnung": 86, "zugferd": 116, "broken": 35})
        codes = Counter(doc["summary"]["code"] for _, doc in self.documents.values())
        errors = sum(f["severity"] == "error" for _, doc in self.documents.values() for f in doc["findings"])
        self.assertEqual(
            codes,
            {
                "valid": 100,
                "valid_with_notes": 11,
                "format_error": 3,
                "vat_relevant_rule_error": 13,
                "unclassified_rule_error": 16,
                "other_rule_error_only": 2,
                "unknown_document_type": 1,  # not-an-invoice.xml
                # 28 ZUGFeRD BASIC + EXTENDED: no XRechnung scenario for them, so KoSIT is not asked.
                "profile_not_covered": 28,
                # 53 FeRD validation-report PDFs + 6 attachment PDFs (plain PDFs, no invoice XML).
                "no_embedded_xml": 59,
                "profile_not_allowed": 4,
            },
        )
        self.assertEqual(errors, 52)  # every one of them `unavailable` (test above)


class RealEntryPointTest(unittest.TestCase):
    """The Phase 2 done-when "the app works with the API off", run the way a user runs it."""

    def run_check(self, path: Path) -> tuple[dict[str, Any], str]:
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        proc = subprocess.run(
            [sys.executable, "-m", "nocap.result", str(path), "--day", DAY.isoformat()],
            cwd=ROOT / "backend",
            capture_output=True,
            env=env,
            timeout=300,
        )
        stderr = proc.stderr.decode("utf-8", "replace")
        self.assertEqual(proc.returncode, 0, stderr)
        return json.loads(proc.stdout.decode("utf-8")), stderr

    def test_python_m_nocap_result_without_a_key(self) -> None:
        if not docker_available():
            message = "needs Docker: the real entry point runs KoSIT in its container"
            if os.environ.get("NOCAP_REQUIRE_SAMPLES") == "1":
                raise AssertionError(message)
            self.skipTest(message)
        schema = validator_for(load_spec(), "/components/schemas/CheckResult")
        cases = {
            "result-invalid-vat-relevant.json": ("invalid", "vat_relevant_rule_error"),
            "result-valid.json": ("valid", None),
        }
        for example, (outcome, reason) in cases.items():
            path, report = KOSIT_SOURCES[example]
            with self.subTest(path.name):
                body, stderr = self.run_check(path)
                self.assertNotIn("Traceback", stderr)
                self.assertEqual(stderr.splitlines(), [API_OFF])
                validation = body["validation"]
                self.assertEqual((validation["outcome"], validation["invalid_reason"]), (outcome, reason))
                severities = Counter(f["severity"] for f in body["findings"])
                self.assertEqual(validation["counts"], {s: severities[s] for s in ("error", "warning", "information")})
                self.assertEqual(severities["error"] > 0, outcome == "invalid")
                for f in body["findings"]:
                    self.assertTrue(f["kosit_message"].strip(), f["id"])
                    self.assertEqual(f["explanation"], UNAVAILABLE if f["severity"] == "error" else None)
                # The live KoSIT run says what the recorded report every other test uses says.
                raw = (ROOT / "tests" / "fixtures" / "kosit-reports" / report).read_bytes()

                def from_recording(xml: bytes, raw: bytes = raw) -> KositRun:
                    return KositRun(parse_report(raw), raw, b"")

                recorded = check_file(
                    path.name,
                    path.read_bytes(),
                    checked_on=DAY,
                    validate=from_recording,
                    explainer=explainer_from_env({}),
                )
                self.assertEqual(body, json.loads(json.dumps(recorded.body)))
                schema.validate(result_document(ID, NOW, NOW, NOW, recorded))


if __name__ == "__main__":
    unittest.main()
