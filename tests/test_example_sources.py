"""Results KoSIT was asked about: each contract example ↔ one real file + KoSIT's real report.

For every `result-*.json` with a KoSIT verdict, the example names its source file (name, size,
SHA-256), and every block is what the backend really produces for it: `format` from detect(),
`invoice` from the parser + summary, `validation` and `findings` from parse_report() on the recorded
report in tests/fixtures/kosit-reports, `hints` from sanity_hints() on the day of the check. With
Docker, the recorded reports are checked against a fresh run of the pinned validator, so the
frontend's mocks can't drift from what KoSIT says.

Not checked here: ids, timestamps and links (made up, there is no API yet) and `explanation`, which
the AI layer fills in Phase 2 (until then the examples show each state once, see the contract).
Files that never reach KoSIT are in tests/test_pre_kosit.py.

Needs pydantic + defusedxml + pypdf from backend/requirements-dev.lock.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

from ci import slow

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from test_kosit import well_formed  # noqa: E402

try:
    from nocap.cii import parse_cii
    from nocap.formats import Detected, detect
    from nocap.hints import sanity_hints
    from nocap.kosit import KositError, KositRun, parse_report, run_kosit, run_kosit_many
    from nocap.summary import invoice_summary, specification
    from nocap.ubl import parse_ubl
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the locked dependencies (make venv): {exc}") from exc

EXAMPLES = ROOT / "contracts" / "examples"
REPORTS = ROOT / "tests" / "fixtures" / "kosit-reports"
SAMPLES = ROOT / "data" / "samples" / "xrechnung"
BROKEN = ROOT / "data" / "broken"
ZUGFERD = ROOT / "data" / "samples" / "zugferd" / "files"

# example → (source file, recorded KoSIT report of that file)
SOURCES = {
    "result-valid.json": (SAMPLES / "standard/01.01a-INVOICE_ubl.xml", "01.01a-INVOICE_ubl-report.xml"),
    "result-valid-with-notes.json": (SAMPLES / "extension/05.01a-INVOICE_ubl.xml", "05.01a-INVOICE_ubl-report.xml"),
    "result-valid-with-hints.json": (SAMPLES / "standard/01.07a-INVOICE_ubl.xml", "01.07a-INVOICE_ubl-report.xml"),
    "result-invalid.json": (BROKEN / "ubl-no-buyer-reference.xml", "ubl-no-buyer-reference-report.xml"),
    "result-invalid-vat-relevant.json": (BROKEN / "cii-no-seller-vat-id.xml", "cii-no-seller-vat-id-report.xml"),
    "result-invalid-format.json": (BROKEN / "ubl-german-date-format.xml", "ubl-german-date-format-report.xml"),
    "result-unknown-document-type.json": (BROKEN / "not-an-invoice.xml", "not-an-invoice-report.xml"),
}
# A MINIMUM/BASIC-WL PDF carries readable XML; its summary helps the user ask
# the sender for a real e-invoice. KoSIT is still not asked.
PROFILE_NOT_ALLOWED = ZUGFERD / "corpus/MINIMUM/zugferd_2p1_MINIMUM_Rechnung.pdf"


def load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
    return data


def summary(d: Detected) -> dict[str, Any] | None:
    if d.xml is None or d.syntax is None:
        return None
    return invoice_summary((parse_ubl if d.syntax == "ubl" else parse_cii)(d.xml))


def hints(d: Detected, created_at: str) -> list[dict[str, Any]]:
    if d.xml is None or d.syntax is None:
        return []
    invoice = (parse_ubl if d.syntax == "ubl" else parse_cii)(d.xml)
    return [h.model_dump(mode="json") for h in sanity_hints(invoice, checked_on=checked_on(created_at))]


def checked_on(created_at: str) -> date:
    """The Berlin date of the check. Example times are picked so it is also the UTC date.

    Berlin is UTC+1 or UTC+2, so between 02:00Z and 21:59Z both calendars show the same day. That
    keeps the test free of a time zone database (Windows Python has none without tzdata).
    """
    moment = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    assert 2 <= moment.hour <= 21, f"{created_at}: pick a time where the Berlin and UTC dates agree"
    return moment.date()


def file_block(path: Path, data: bytes, d: Detected) -> dict[str, Any]:
    return {
        "name": path.name,
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "media_type": "application/pdf" if d.container == "pdf" else "application/xml",
    }


def format_block(d: Detected) -> dict[str, Any]:
    return {
        "syntax": d.syntax,
        "container": d.container,
        "specification": specification(d.customization_id),
        "profile": d.profile,
        "customization_id": d.customization_id,
    }


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True).returncode == 0


class KositExamplesTest(unittest.TestCase):
    def test_every_kosit_example_has_a_source(self) -> None:
        asked = {p.name for p in EXAMPLES.glob("result-*.json") if load(p.name)["validation"]["assessment"] is not None}
        self.assertEqual(asked, set(SOURCES))

    def test_example_is_what_the_backend_produces_for_its_file(self) -> None:
        for name, (path, report_name) in SOURCES.items():
            with self.subTest(name):
                data = path.read_bytes()
                d = detect(data)
                self.assertIsNone(d.pre_kosit_reason)
                report = parse_report((REPORTS / report_name).read_bytes())
                r = load(name)
                self.assertEqual(r["file"], file_block(path, data, d))
                self.assertEqual(r["format"], format_block(d))
                self.assertEqual(r["invoice"], summary(d))
                self.assertEqual(
                    r["validation"],
                    {
                        "engine": report.engine,
                        "configuration": report.configuration,
                        "scenario": report.scenario,
                        "assessment": report.assessment,
                        "outcome": report.outcome,
                        "invalid_reason": report.invalid_reason,
                        "counts": report.counts,
                    },
                )
                findings = [{k: v for k, v in f.items() if k != "explanation"} for f in r["findings"]]
                self.assertEqual(findings, [asdict(f) for f in report.findings])
                self.assertEqual(r["hints"], hints(d, r["created_at"]))

    def test_examples_cover_each_kosit_result_type(self) -> None:
        reasons = {load(n)["validation"]["invalid_reason"] for n in SOURCES}
        self.assertEqual(
            reasons,
            {None, "other_rule_error_only", "vat_relevant_rule_error", "format_error", "unknown_document_type"},
        )

    def test_profile_not_allowed_carries_the_embedded_invoice(self) -> None:
        if not PROFILE_NOT_ALLOWED.exists():
            if os.environ.get("NOCAP_REQUIRE_SAMPLES") == "1":
                self.fail(f"{PROFILE_NOT_ALLOWED.relative_to(ROOT)} missing (run data/samples/zugferd/fetch.py)")
            self.skipTest("ZUGFeRD samples not downloaded (python data/samples/zugferd/fetch.py)")
        d = detect(PROFILE_NOT_ALLOWED.read_bytes())
        self.assertEqual(d.pre_kosit_reason, "profile_not_allowed")
        r = load("result-profile-not-allowed.json")
        self.assertIsNotNone(r["invoice"])
        self.assertEqual(r["invoice"], summary(d))
        self.assertEqual(r["format"], format_block(d))


@slow
@unittest.skipUnless(docker_available(), "Docker not running")
class RecordedReportsAreCurrentTest(unittest.TestCase):
    """The pinned validator, run today, says exactly what the recorded report says."""

    fresh: dict[Path, KositRun | KositError]

    @classmethod
    def setUpClass(cls) -> None:
        # Well-formed files share one container. KoSIT's message for XML that is not well-formed
        # names the file inside the container, and a batch names it differently from the recorded
        # report, so such a file (none today) gets a container of its own, as when it was recorded.
        paths = [path for path, _ in SOURCES.values()]
        cls.fresh = dict(run_kosit_many(p for p in paths if well_formed(p)))
        for path in paths:
            if not well_formed(path):
                cls.fresh[path] = run_kosit(path)

    def test_fresh_run_equals_recorded_report(self) -> None:
        for name, (path, report_name) in SOURCES.items():
            with self.subTest(name):
                run = self.fresh[path]
                assert isinstance(run, KositRun), run
                self.assertEqual(run.report, parse_report((REPORTS / report_name).read_bytes()))


if __name__ == "__main__":
    unittest.main()
