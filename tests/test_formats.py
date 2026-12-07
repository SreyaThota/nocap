"""Format detection (backend/nocap/formats.py) on real files.

- All 86 official KoSIT XRechnung samples: container xml, syntax from the file name (_ubl / _uncefact),
  BT-24 read from the XML.
- data/broken: the truncated file is not well-formed, the non-invoice XML has no known syntax, every
  other broken file is still detected (detection must not reject what KoSIT should judge).
- Pinned ZUGFeRD samples (downloaded by data/samples/zugferd/fetch.py): every invoice PDF yields its
  embedded XML byte for byte (FeRD ships the same XML next to the PDF) and the profile its folder
  promises; MINIMUM and BASIC-WL are flagged; FeRD's own validation-report PDFs and attachment PDFs
  carry no invoice XML. Skipped without the download unless NOCAP_REQUIRE_SAMPLES=1 (CI).
- Hostile input: entity expansion, external entities, a DTD, broken PDFs, and PDFs whose attachments
  inflate far beyond the 10 MB upload limit (compression bombs, decoy attachments).

Needs pypdf + defusedxml from backend/requirements-dev.lock; skips without them (tests/ci.py turns a
skip into a failure in CI).
"""

import importlib.util
import io
import os
import sys
import tracemalloc
import unittest
import zlib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

try:
    from pypdf import PdfWriter
    from pypdf.generic import NameObject

    from nocap.formats import MAX_EMBEDDED_XML, Detected, detect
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
                self.assertIsNone(d.profile)  # XRechnung's BT-24 names no ZUGFeRD profile, even in CII
                self.assertTrue(d.customization_id and d.customization_id.startswith(XRECHNUNG_3_0))
                syntaxes[expected] += 1
        self.assertGreater(min(syntaxes.values()), 0)


class BrokenFilesTest(unittest.TestCase):
    def test_broken_files(self) -> None:
        names = sorted(p.name for p in BROKEN.glob("*.xml"))
        self.assertEqual(len(names), 41)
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
    sources: list[dict[str, Any]]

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
        seen: dict[str | None, int] = {}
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

    def test_embedded_xml_uploaded_bare_keeps_its_profile(self) -> None:
        # The same XML without the PDF around it is the same invoice: same BT-24, same profile, so a bare
        # BASIC file is not_covered and a bare MINIMUM file is not an e-invoice, exactly like their PDFs.
        pdfs = [fetch.FILES / s["dest"] for s in self.sources if s["kind"] == "file"]
        for s in (s for s in self.sources if s["kind"] == "zip"):
            pdfs += sorted((fetch.FILES / s["dest"]).rglob("*_fx.pdf"))
        seen: dict[str | None, int] = {}
        for pdf in pdfs:
            with self.subTest(pdf.name):
                inside = detect(pdf.read_bytes())
                assert inside.xml is not None
                bare = detect(inside.xml)
                self.assertEqual((bare.container, bare.syntax, bare.problem), ("xml", "cii", None))
                self.assertEqual(bare.xml, inside.xml)
                self.assertEqual(
                    (bare.profile, bare.profile_allowed, bare.profile_covered, bare.pre_kosit_reason),
                    (inside.profile, inside.profile_allowed, inside.profile_covered, inside.pre_kosit_reason),
                )
                seen[bare.profile] = seen.get(bare.profile, 0) + 1
        self.assertEqual(seen, {"MINIMUM": 2, "BASIC-WL": 2, "BASIC": 3, "EN16931": 25, "EXTENDED": 25})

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

    def test_bare_cii_has_a_profile_and_bare_ubl_never(self) -> None:
        d = detect(MINIMAL_CII)
        self.assertEqual((d.container, d.syntax, d.profile), ("xml", "cii", "MINIMUM"))
        self.assertEqual(d.pre_kosit_reason, "profile_not_allowed")
        # A UBL file naming a Factur-X guideline is still no ZUGFeRD: KoSIT decides what it is.
        ubl = (XRECHNUNG / "standard" / "01.01a-INVOICE_ubl.xml").read_bytes()
        ubl = ubl.replace(XRECHNUNG_3_0.encode(), b"urn:factur-x.eu:1p0:minimum", 1)
        d = detect(ubl)
        self.assertEqual((d.syntax, d.customization_id, d.profile), ("ubl", "urn:factur-x.eu:1p0:minimum", None))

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


MB = 1024 * 1024
UPLOAD_LIMIT = 10 * MB  # contracts/openapi.yaml, POST /v1/checks


def deflated(size: int, fill: bytes = b" ", prefix: bytes = b"<a>", suffix: bytes = b"</a>") -> bytes:
    """zlib data that inflates to exactly `size` bytes, built in chunks so the test never holds it."""
    z = zlib.compressobj(9)
    parts = [z.compress(prefix)]
    left = size - len(prefix) - len(suffix)
    chunk = fill * MB
    while left > 0:
        parts.append(z.compress(chunk[: min(left, MB)]))
        left -= MB
    parts.append(z.compress(suffix) + z.flush())
    return b"".join(parts)


def pdf_with_deflated(attachments: dict[str, bytes]) -> bytes:
    """Like pdf_with, but each attachment is already FlateDecode data (pypdf's writer stores them raw)."""
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    for name, data in attachments.items():
        stream = writer.add_attachment(name, b"x")._embedded_file  # no public setter for encoded data
        stream._data = data
        stream[NameObject("/Filter")] = NameObject("/FlateDecode")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def detect_with_peak(data: bytes) -> tuple[Detected, float]:
    """detect() and the peak Python memory it allocated, in MB."""
    tracemalloc.start()
    try:
        d = detect(data)
        return d, tracemalloc.get_traced_memory()[1] / MB
    finally:
        tracemalloc.stop()


class HostilePdfTest(unittest.TestCase):
    """A small upload must not make the worker inflate gigabytes, or pass a huge "XML" on to KoSIT.

    Every PDF here is far below the 10 MB upload limit; the attachments inside inflate to much more.
    Measured on the pinned pypdf before this guard existed (P1-23): the 60 MB bomb went on to KoSIT
    as XML (peak 132 MB), and three 70 MB decoys next to a real invoice cost a 282 MB peak.
    """

    def test_compression_bomb_as_invoice_xml_is_refused(self) -> None:
        data = pdf_with_deflated({"factur-x.xml": deflated(60 * MB)})
        self.assertLess(len(data), UPLOAD_LIMIT // 100)
        d, peak = detect_with_peak(data)
        self.assertEqual((d.container, d.problem, d.xml), ("pdf", "unreadable_pdf", None))
        self.assertLess(peak, 3 * MAX_EMBEDDED_XML / MB)

    def test_decoy_attachments_are_never_inflated(self) -> None:
        decoys = {f"anhang-{i}.bin": deflated(70 * MB, fill=b"0", prefix=b"", suffix=b"") for i in range(3)}
        data = pdf_with_deflated({**decoys, "factur-x.xml": zlib.compress(MINIMAL_CII)})
        self.assertLess(len(data), UPLOAD_LIMIT // 10)
        d, peak = detect_with_peak(data)
        self.assertEqual((d.syntax, d.profile, d.problem, d.xml), ("cii", "MINIMUM", None, MINIMAL_CII))
        self.assertLess(peak, 5)

    def test_embedded_xml_up_to_the_upload_limit_is_passed_on(self) -> None:
        # The limit is the same one an XML upload has: KoSIT never gets more than 10 MB either way.
        self.assertEqual(MAX_EMBEDDED_XML, UPLOAD_LIMIT)
        at_limit = detect(pdf_with_deflated({"factur-x.xml": deflated(MAX_EMBEDDED_XML)}))
        self.assertEqual((at_limit.problem, len(at_limit.xml or b"")), (None, MAX_EMBEDDED_XML))
        over = detect(pdf_with_deflated({"factur-x.xml": deflated(MAX_EMBEDDED_XML + 1)}))
        self.assertEqual((over.problem, over.xml), ("unreadable_pdf", None))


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
