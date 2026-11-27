"""Format detection (backend/nocap/formats.py) on real files.

- All 86 official KoSIT XRechnung samples: container xml, syntax from the file name (_ubl / _uncefact),
  BT-24 read from the XML.
- data/broken: the truncated file is not well-formed, the non-invoice XML has no known syntax, every
  other broken file is still detected (detection must not reject what KoSIT should judge).
- Pinned ZUGFeRD samples (downloaded by data/samples/zugferd/fetch.py): every invoice PDF yields its
  embedded XML byte for byte (FeRD ships the same XML next to the PDF) and the profile its folder
  promises; MINIMUM and BASIC-WL are flagged; FeRD's own validation-report PDFs and attachment PDFs
  carry no invoice XML. Skipped without the download unless NOCAP_REQUIRE_SAMPLES=1 (CI).
- Hostile input: entity expansion, external entities, a DTD, broken PDFs.

Needs pypdf + defusedxml from backend/requirements-dev.lock; skips without them (tests/ci.py turns a
skip into a failure in CI).
"""

import importlib.util
import io
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

try:
    from pypdf import PdfWriter

    from nocap.formats import Detected, detect
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the locked dependencies (make venv): {exc}") from exc

XRECHNUNG = ROOT / "data" / "samples" / "xrechnung"
BROKEN = ROOT / "data" / "broken"
ZUGFERD = ROOT / "data" / "samples" / "zugferd"
XRECHNUNG_3_0 = "urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0"

_spec = importlib.util.spec_from_file_location("zugferd_fetch", ZUGFERD / "fetch.py")
assert _spec is not None and _spec.loader is not None
fetch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fetch)

MINIMAL_CII = (
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b'<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"'
    b' xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100">'
    b"<rsm:ExchangedDocumentContext><ram:GuidelineSpecifiedDocumentContextParameter>"
    b"<ram:ID>urn:factur-x.eu:1p0:minimum</ram:ID>"
    b"</ram:GuidelineSpecifiedDocumentContextParameter></rsm:ExchangedDocumentContext>"
    b"</rsm:CrossIndustryInvoice>"
)


def pdf_with(attachments: dict[str, bytes]) -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    for name, data in attachments.items():
        writer.add_attachment(name, data)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


class XRechnungSamplesTest(unittest.TestCase):
    def test_every_official_sample(self) -> None:
        files = sorted(p for p in XRECHNUNG.rglob("*.xml"))
        self.assertEqual(len(files), 86)
        syntaxes = {"ubl": 0, "cii": 0}
        for path in files:
            with self.subTest(path.relative_to(XRECHNUNG).as_posix()):
                d = detect(path.read_bytes())
                expected = "ubl" if path.stem.endswith("_ubl") else "cii"
                self.assertEqual((d.container, d.syntax, d.problem), ("xml", expected, None))
                self.assertEqual(d.xml, path.read_bytes())
                self.assertIsNone(d.profile)  # profile is a ZUGFeRD (PDF) notion
                self.assertTrue(d.customization_id and d.customization_id.startswith(XRECHNUNG_3_0))
                syntaxes[expected] += 1
        self.assertGreater(min(syntaxes.values()), 0)


class BrokenFilesTest(unittest.TestCase):
    def test_broken_files(self) -> None:
        names = sorted(p.name for p in BROKEN.glob("*.xml"))
        self.assertEqual(len(names), 18)
        for name in names:
            with self.subTest(name):
                d = detect((BROKEN / name).read_bytes())
                self.assertEqual(d.container, "xml")
                if name == "ubl-truncated.xml":
                    self.assertEqual((d.syntax, d.problem), (None, "not_well_formed"))
                    self.assertIsNotNone(d.xml, "KoSIT must still see it and report the parser error")
                elif name == "not-an-invoice.xml":
                    self.assertEqual((d.syntax, d.problem), (None, None))
                else:
                    self.assertEqual(d.problem, None)
                    self.assertEqual(d.syntax, "ubl" if name.startswith("ubl-") else "cii")


class ZugferdSamplesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        missing = fetch.problems()
        if missing:
            message = "run `python data/samples/zugferd/fetch.py` first: " + "; ".join(missing)
            if os.environ.get("NOCAP_REQUIRE_SAMPLES") == "1":
                raise AssertionError(message)
            raise unittest.SkipTest(message)
        cls.sources = fetch.load_manifest()

    def assert_invoice_pdf(self, d: Detected, profile: str) -> None:
        self.assertEqual((d.container, d.syntax, d.problem), ("pdf", "cii", None))
        self.assertEqual(d.embedded_name, "factur-x.xml")
        self.assertEqual(d.profile, profile)
        self.assertEqual(d.profile_allowed, profile not in {"MINIMUM", "BASIC-WL"})

    def test_ferd_invoices_give_their_xml_and_profile(self) -> None:
        seen = {}
        for s in (s for s in self.sources if s["kind"] == "zip"):
            root = fetch.FILES / s["dest"]
            for pdf in sorted(root.rglob("*_fx.pdf")):
                folder = pdf.relative_to(root).parts[0]
                with self.subTest(pdf.relative_to(root).as_posix()):
                    d = detect(pdf.read_bytes())
                    self.assert_invoice_pdf(d, s["profile_by_folder"][folder])
                    sibling = pdf.with_name(pdf.name.removesuffix("_fx.pdf") + ".xml")
                    self.assertEqual(d.xml, sibling.read_bytes())
                    seen[d.profile] = seen.get(d.profile, 0) + 1
        self.assertEqual(seen, {"BASIC": 3, "EN16931": 25, "EXTENDED": 25})

    def test_minimum_and_basic_wl_are_flagged(self) -> None:
        singles = [s for s in self.sources if s["kind"] == "file"]
        self.assertEqual({s["profile"] for s in singles}, {"MINIMUM", "BASIC-WL"})
        for s in singles:
            with self.subTest(s["id"]):
                d = detect((fetch.FILES / s["dest"]).read_bytes())
                self.assert_invoice_pdf(d, s["profile"])
                self.assertFalse(d.profile_allowed)

    def test_pdfs_without_an_invoice_inside(self) -> None:
        root = fetch.FILES / "ferd-2.5.2"
        reports = sorted(root.rglob("*_validation_report.pdf"))
        attachments = sorted(p for p in root.rglob("*.pdf") if "attachments" in p.parts)
        self.assertEqual((len(reports), len(attachments)), (53, 6))
        for pdf in reports + attachments:
            with self.subTest(pdf.relative_to(root).as_posix()):
                d = detect(pdf.read_bytes())
                self.assertEqual((d.container, d.problem, d.xml, d.syntax), ("pdf", "no_embedded_xml", None, None))


class SyntheticPdfTest(unittest.TestCase):
    def test_embedded_name_is_matched_case_insensitively(self) -> None:
        d = detect(pdf_with({"ZUGFeRD-invoice.xml": MINIMAL_CII}))
        self.assertEqual(
            (d.embedded_name, d.syntax, d.profile, d.profile_allowed), ("ZUGFeRD-invoice.xml", "cii", "MINIMUM", False)
        )

    def test_other_attachments_are_not_the_invoice(self) -> None:
        d = detect(pdf_with({"lieferschein.xml": MINIMAL_CII}))
        self.assertEqual(d.problem, "no_embedded_xml")

    def test_ubl_inside_a_pdf_has_no_zugferd_profile(self) -> None:
        ubl = (XRECHNUNG / "standard" / "01.01a-INVOICE_ubl.xml").read_bytes()
        d = detect(pdf_with({"factur-x.xml": ubl}))
        self.assertEqual((d.syntax, d.profile, d.problem), ("ubl", None, None))

    def test_broken_pdf(self) -> None:
        for name, data in {"header only": b"%PDF-1.7\n", "garbage": b"%PDF-1.4\n" + bytes(range(256)) * 4}.items():
            with self.subTest(name):
                d = detect(data)
                self.assertEqual(d.container, "pdf")
                self.assertIn(d.problem, {"unreadable_pdf", "no_embedded_xml"})
                self.assertIsNone(d.xml)

    def test_pdf_header_after_junk_is_still_a_pdf(self) -> None:
        d = detect(b"junk\n" + pdf_with({"factur-x.xml": MINIMAL_CII}))
        self.assertEqual(d.container, "pdf")


class HostileXmlTest(unittest.TestCase):
    CASES = {
        "entity expansion": (
            b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "xxxxxxxxxx"><!ENTITY y "&x;&x;&x;">]><a>&y;</a>'
        ),
        "external entity": b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY e SYSTEM "file:///etc/passwd">]><a>&e;</a>',
        "bare DTD": b'<?xml version="1.0"?><!DOCTYPE a SYSTEM "http://example.invalid/a.dtd"><a/>',
    }

    def test_hostile_xml_is_refused_and_not_passed_on(self) -> None:
        for name, data in self.CASES.items():
            with self.subTest(name):
                d = detect(data)
                self.assertEqual((d.container, d.problem, d.xml), ("xml", "unsafe_xml", None))

    def test_hostile_xml_inside_a_pdf_is_refused_too(self) -> None:
        d = detect(pdf_with({"factur-x.xml": self.CASES["external entity"]}))
        self.assertEqual((d.container, d.problem, d.xml), ("pdf", "unsafe_xml", None))


if __name__ == "__main__":
    unittest.main()
