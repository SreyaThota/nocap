"""Files that never reach KoSIT (contract Proposal 3): detection on real files ↔ contract examples.

For each of the four reasons decided before KoSIT runs, and for the two profiles KoSIT's rule set does
not cover (BASIC, EXTENDED: outcome not_covered, Proposal 7), the contract example describes one real
file (name, size, SHA-256), and `detect()` on that file gives exactly the example's `format` block and
`invalid_reason`. So the examples the frontend builds on are what the backend really produces.

Real files: a FeRD validation-report PDF (no invoice XML) and a pinned ZUGFeRD MINIMUM PDF, both
downloaded by data/samples/zugferd/fetch.py (skipped without the download unless
NOCAP_REQUIRE_SAMPLES=1, as in CI); synthetic only where no official sample exists
(tests/fixtures/pre-kosit, see README there).

Needs pypdf + defusedxml from backend/requirements-dev.lock.
"""

import hashlib
import json
import os
import sys
import unittest
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

try:
    from nocap.formats import detect
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the locked dependencies (make venv): {exc}") from exc

EXAMPLES = ROOT / "contracts" / "examples"
ZUGFERD = ROOT / "data" / "samples" / "zugferd" / "files"
FIXTURES = ROOT / "tests" / "fixtures" / "pre-kosit"

SOURCES = {
    "result-no-embedded-xml.json": ZUGFERD / "ferd-2.5.2/BASIC/B01_Einfach/BASIC_Einfach_fx_validation_report.pdf",
    "result-profile-not-allowed.json": ZUGFERD / "corpus/MINIMUM/zugferd_2p1_MINIMUM_Rechnung.pdf",
    "result-unsafe-xml.json": FIXTURES / "entity-01.01a_ubl.xml",
    "result-unreadable-pdf.json": FIXTURES / "truncated.pdf",
    "result-profile-not-covered-basic.json": ZUGFERD / "ferd-2.5.2/BASIC/B01_Einfach/BASIC_Einfach_fx.pdf",
    "result-profile-not-covered-extended.json": ZUGFERD
    / "ferd-2.5.2/EXTENDED/X19_Warenrechnung/X19_01_Warenrechnung_fx.pdf",
}


def load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
    return data


class PreKositExamplesTest(unittest.TestCase):
    def test_every_not_asked_example_has_a_source_file(self) -> None:
        not_asked = {p.name for p in EXAMPLES.glob("result-*.json") if load(p.name)["validation"]["assessment"] is None}
        self.assertEqual(not_asked, set(SOURCES))

    def test_example_describes_its_file_and_what_detection_says(self) -> None:
        for name, path in SOURCES.items():
            with self.subTest(name):
                if not path.exists():
                    if os.environ.get("NOCAP_REQUIRE_SAMPLES") == "1":
                        self.fail(f"{path.relative_to(ROOT)} missing (run data/samples/zugferd/fetch.py)")
                    self.skipTest("ZUGFeRD samples not downloaded (python data/samples/zugferd/fetch.py)")
                data = path.read_bytes()
                r = load(name)
                d = detect(data)
                self.assertEqual(
                    r["file"],
                    {
                        "name": path.name,
                        "size_bytes": len(data),
                        "sha256": hashlib.sha256(data).hexdigest(),
                        "media_type": "application/pdf" if d.container == "pdf" else "application/xml",
                    },
                )
                self.assertEqual(
                    r["format"],
                    {
                        "syntax": d.syntax,
                        "container": d.container,
                        "specification": None,
                        "profile": d.profile,
                        "customization_id": d.customization_id,
                    },
                )
                self.assertEqual(d.pre_kosit_reason, r["validation"]["invalid_reason"])
                self.assertEqual(d.profile_covered, r["validation"]["outcome"] != "not_covered")
                self.assertEqual(r["validation"]["invalid_reason"], d.pre_kosit_reason)


class PreKositReasonTest(unittest.TestCase):
    """What goes to KoSIT and what doesn't, on the committed and official files."""

    def test_official_xrechnung_samples_go_to_kosit(self) -> None:
        for path in sorted((ROOT / "data" / "samples" / "xrechnung").rglob("*.xml")):
            with self.subTest(path.name):
                self.assertIsNone(detect(path.read_bytes()).pre_kosit_reason)

    def test_broken_files_go_to_kosit_even_when_not_well_formed(self) -> None:
        # KoSIT's own parser message is the official answer for a truncated file (Proposal 2).
        for path in sorted((ROOT / "data" / "broken").glob("*.xml")):
            with self.subTest(path.name):
                self.assertIsNone(detect(path.read_bytes()).pre_kosit_reason)

    def test_synthetic_fixtures(self) -> None:
        self.assertEqual(detect((FIXTURES / "entity-01.01a_ubl.xml").read_bytes()).pre_kosit_reason, "unsafe_xml")
        self.assertEqual(detect((FIXTURES / "truncated.pdf").read_bytes()).pre_kosit_reason, "unreadable_pdf")

    def test_unsafe_file_is_otherwise_the_official_sample(self) -> None:
        # Refused for the DTD alone: remove it and the file is byte-for-byte 01.01a again.
        unsafe = (FIXTURES / "entity-01.01a_ubl.xml").read_bytes()
        restored = unsafe.replace(b'\n<!DOCTYPE ubl:Invoice [<!ENTITY seller "[Seller name]">]>', b"", 1).replace(
            b"&seller;", b"[Seller name]"
        )
        self.assertEqual(restored, (ROOT / "data/samples/xrechnung/standard/01.01a-INVOICE_ubl.xml").read_bytes())


@unittest.skipUnless(ZUGFERD.exists() or os.environ.get("NOCAP_REQUIRE_SAMPLES") == "1", "ZUGFeRD samples missing")
class PreKositZugferdTest(unittest.TestCase):
    def test_every_minimum_and_basic_wl_pdf_is_not_sent(self) -> None:
        pdfs = sorted((ZUGFERD / "corpus").rglob("*.pdf"))
        self.assertEqual(len(pdfs), 4)
        for path in pdfs:
            with self.subTest(path.name):
                self.assertEqual(detect(path.read_bytes()).pre_kosit_reason, "profile_not_allowed")

    def test_only_en16931_ferd_invoices_go_to_kosit(self) -> None:
        detected = {p: detect(p.read_bytes()) for p in sorted((ZUGFERD / "ferd-2.5.2").rglob("*.pdf"))}
        sent = [p for p, d in detected.items() if d.pre_kosit_reason is None and d.profile_covered]
        not_covered = [p for p, d in detected.items() if d.pre_kosit_reason is None and not d.profile_covered]
        reasons = {d.pre_kosit_reason for d in detected.values() if d.pre_kosit_reason is not None}
        self.assertEqual({detected[p].profile for p in sent}, {"EN16931"})
        self.assertEqual(len(sent), 25)
        # BASIC 3 + EXTENDED 25: allowed profiles, but KoSIT's XRechnung configuration has no scenario.
        self.assertEqual(Counter(detected[p].profile for p in not_covered), {"BASIC": 3, "EXTENDED": 25})
        self.assertEqual(reasons, {"no_embedded_xml"})  # the validation-report PDFs and attachments


if __name__ == "__main__":
    unittest.main()
