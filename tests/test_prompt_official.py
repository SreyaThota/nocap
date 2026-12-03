"""Blind to the invoice, on every official sample: no value of an official invoice reaches the model.

tests/test_prompt.py proves this for the 26 broken files. This test does the same for the 143 official
invoices (86 KoSIT XRechnung + 57 XMLs embedded in the ZUGFeRD PDFs), which carry real-looking names,
addresses, IBANs, amounts and dates:

1. Every non-empty text node and attribute value of each invoice (and its file name) is collected.
2. Each file goes through the pinned KoSIT validator (recorded reports offline; all files with Docker).
3. For every finding, the PromptInput is built and its JSON (what user_message sends, minus the
   official rule texts, which are not from the invoice) must contain no invoice value as a whole word.

Stricter than the product on purpose: warnings and information are never sent, and MINIMUM / BASIC-WL
never reach KoSIT, but here every finding of every file is turned into an input as if it were an
error, so the masking sees every message KoSIT writes for an official file. The masked raw message
(the fallback when a rule has no official text) is checked too.

A few values are also words of the rule, the schema or the JSON itself ('DE' in BR-DE-TMP-32, 'true'
from `tolerated`). They are listed in SHARED_WORDS with the reason; a value not listed fails.
"""

import os
import re
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from test_broken import IMAGE, VALIDATOR_DIR, docker_available  # noqa: E402
from test_zugferd_samples import fetch  # noqa: E402

from nocap.formats import detect  # noqa: E402
from nocap.kosit import Finding, parse_report  # noqa: E402
from nocap.prompt import mask_message, prompt_input, user_message  # noqa: E402
from nocap.safexml import parse  # noqa: E402

XRECHNUNG = ROOT / "data" / "samples" / "xrechnung"
REPORTS = ROOT / "tests" / "fixtures" / "kosit-reports"

# Invoice values that also occur in what is sent for a reason that has nothing to do with the
# invoice. Each entry was found by this test, not guessed; the full run fails if one is never needed.
SHARED_WORDS = {
    "DE": "part of the rule id BR-DE-TMP-32 (German CIUS rule); in invoices it is a country code",
    "14": "BG-14 'Invoicing period', a business-group number in the rule message; in invoices a quantity or day",
    "true": "JSON value of `tolerated`; in invoices the ChargeIndicator",
    "false": "JSON value of `tolerated`; in invoices the ChargeIndicator",
}
# Only in the masked raw message (the fallback), never in what is sent today: the rule's own words.
FALLBACK_WORDS = {
    "VAT": "BT-112 'Invoice total amount with VAT' in BR-CO-16's message; in UBL invoices the tax scheme id",
    "916": "UNTDID 1001 code 916 (additional supporting document) in CII-SR-475/476; in invoices that TypeCode",
}


def invoice_values(xml: bytes, name: str) -> set[str]:
    """Every non-empty text node and attribute value, stripped, plus the file name (it may say whose)."""
    values = {name}
    for element in parse(xml).iter():
        texts = [element.text, element.tail, *element.attrib.values()]
        values |= {t.strip() for t in texts if t and t.strip()}
    return values


def found_in(values: set[str], text: str) -> set[str]:
    """Values that occur in text as a whole word ('19' in '2019' does not count, '19' in '19 %' does)."""
    return {v for v in values if re.search(rf"(?<!\w){re.escape(v)}(?!\w)", text)}


def as_error(finding: Finding) -> Finding:
    return replace(finding, severity="error", category=finding.category or "unclassified")


def sent_text(finding: Finding) -> str:
    """What the model would get for this finding, minus the official rule texts."""
    return user_message(replace(prompt_input(as_error(finding)), rule_texts=()))


def official_invoices() -> dict[str, tuple[str, bytes]]:
    """Short safe name → (file stem, invoice XML) for all 86 + 57 official invoices."""
    files = [(p.stem, p.read_bytes()) for p in sorted(XRECHNUNG.rglob("*.xml"))]
    for pdf in sorted(fetch.FILES.rglob("*.pdf")):
        xml = detect(pdf.read_bytes()).xml
        if xml is not None:
            files.append((pdf.stem, xml))
    # Some ZUGFeRD names have spaces and umlauts; the validator gets numbered names instead.
    return {f"official-{i:03d}": item for i, item in enumerate(files)}


@cache
def official_reports() -> dict[str, bytes]:
    """KoSIT's report for every official invoice, by short name. One container run for all."""
    invoices = official_invoices()
    subprocess.run(
        ["docker", "build", "-q", "-t", IMAGE, str(VALIDATOR_DIR)], check=True, capture_output=True, timeout=600
    )
    with tempfile.TemporaryDirectory() as tmp:
        in_dir, out = Path(tmp, "in"), Path(tmp, "out")
        in_dir.mkdir()
        out.mkdir()
        # The container runs as its own non-root user (uid 10001); see test_broken.broken_reports.
        out.chmod(0o777)
        for name, (_, xml) in invoices.items():
            (in_dir / f"{name}.xml").write_bytes(xml)
        # Exit code is non-zero by design: KoSIT rejects the ZUGFeRD profiles it has no scenario for.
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
                f"{in_dir}:/in:ro",
                "-v",
                f"{out}:/out",
                IMAGE,
                *(f"/in/{name}.xml" for name in invoices),
            ],
            capture_output=True,
            timeout=900,
        )
        return {
            name: (out / f"{name}-report.xml").read_bytes()
            for name in invoices
            if (out / f"{name}-report.xml").exists()
        }


class Leaks:
    """Collects, per finding, the invoice values found in what is sent and in the fallback."""

    def __init__(self, test: unittest.TestCase) -> None:
        self.test = test
        self.findings = 0
        self.values = 0
        self.shared: set[str] = set()
        self.fallback: set[str] = set()

    def check(self, stem: str, xml: bytes, report_xml: bytes) -> None:
        values = invoice_values(xml, stem)
        self.values += len(values)
        for finding in parse_report(report_xml).findings:
            self.findings += 1
            sent = found_in(values, sent_text(finding))
            fallback = found_in(values, mask_message(finding.kosit_message))
            with self.test.subTest(f"{stem} {finding.rule_id}"):
                self.test.assertEqual(sorted(sent - SHARED_WORDS.keys()), [], "invoice value sent")
                self.test.assertEqual(sorted(fallback - SHARED_WORDS.keys() - FALLBACK_WORDS.keys()), [], "fallback")
            self.shared |= sent
            self.fallback |= fallback


class RecordedOfficialReportsTest(unittest.TestCase):
    """Offline: the three official samples whose KoSIT reports are recorded in tests/fixtures."""

    def test_no_value_in_any_finding(self) -> None:
        leaks = Leaks(self)
        for report in sorted(REPORTS.glob("*-report.xml")):
            stem = report.name.removesuffix("-report.xml")
            matches = list(XRECHNUNG.rglob(f"{stem}.xml"))
            if matches:
                leaks.check(stem, matches[0].read_bytes(), report.read_bytes())
        # 01.01a: 1 information; 01.07a: none; 05.01a: tolerated error, warning, information.
        self.assertEqual(leaks.findings, 4)

    def test_the_check_would_see_a_leak(self) -> None:
        # Guards the test above: a value that is sent unmasked is found, as a word, not inside one.
        xml = (XRECHNUNG / "standard" / "01.01a-INVOICE_ubl.xml").read_bytes()
        values = invoice_values(xml, "01.01a-INVOICE_ubl")
        self.assertIn("[Seller name]", values)
        self.assertIn("01.01a-INVOICE_ubl", values)
        self.assertIn("XPP", values)  # only in an attribute: unitCode="XPP"
        self.assertIn("[Seller name]", found_in(values, 'Seller is "[Seller name]".'))
        self.assertEqual(found_in({"19"}, "2019"), set())
        self.assertEqual(found_in({"19"}, "19 %"), {"19"})
        report = (REPORTS / "05.01a-INVOICE_ubl-report.xml").read_bytes()
        finding = replace(parse_report(report).findings[0], rule_id="UNKNOWN-1", kosit_message="Seller '[Seller name]'")
        self.assertNotIn("[Seller name]", sent_text(finding))
        self.assertIn("[Seller name]", finding.kosit_message)


@unittest.skipUnless(docker_available(), "Docker is not available")
class EveryOfficialInvoiceTest(unittest.TestCase):
    """All 143 official invoices through the pinned validator now (needs Docker and the ZUGFeRD files)."""

    invoices: dict[str, tuple[str, bytes]]
    reports: dict[str, bytes]

    @classmethod
    def setUpClass(cls) -> None:
        missing = fetch.problems()
        if missing:
            message = "run `python data/samples/zugferd/fetch.py` first: " + "; ".join(missing)
            if os.environ.get("NOCAP_REQUIRE_SAMPLES") == "1":
                raise AssertionError(message)
            raise unittest.SkipTest(message)
        cls.invoices = official_invoices()
        cls.reports = official_reports()

    def test_every_file_has_a_report(self) -> None:
        self.assertEqual(len(self.invoices), 86 + 57)
        self.assertEqual(sorted(self.reports), sorted(self.invoices))

    def test_no_value_of_any_official_invoice_is_sent(self) -> None:
        leaks = Leaks(self)
        for name, (stem, xml) in self.invoices.items():
            leaks.check(stem, xml, self.reports[name])
        # Pinned like tests/test_samples.py: a new validator image that writes other messages shows here.
        self.assertEqual(leaks.findings, 53)
        self.assertGreater(leaks.values, 10_000)
        # Every listed shared word is still needed; a stale entry would hide a future leak.
        self.assertEqual(leaks.shared, SHARED_WORDS.keys())
        self.assertEqual(leaks.fallback - SHARED_WORDS.keys(), FALLBACK_WORDS.keys())


if __name__ == "__main__":
    unittest.main()
