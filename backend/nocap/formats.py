"""Format detection: what was uploaded, and which XML goes to KoSIT.

An upload is either an XML file (XRechnung in UBL or CII syntax) or a PDF that should carry an
invoice XML inside it (ZUGFeRD / Factur-X, always CII). This module looks at the bytes, never at
the file name, and never decides validity: that stays KoSIT's job. It only answers:

- container: xml or pdf
- syntax: ubl, cii, or None when the XML is not an invoice syntax we know
- xml: the bytes to hand to KoSIT (for a PDF: the embedded invoice XML, unchanged)
- customization_id: BT-24 exactly as written in the XML
- profile: for CII, the ZUGFeRD / Factur-X profile its BT-24 names: inside a PDF, and also when the
  invoice XML was uploaded on its own (bare), since that XML is the invoice, not the picture around it

and, when something stops us before KoSIT, a `problem`:

- not_well_formed: the XML cannot be parsed. KoSIT still gets it and reports the parser error
  itself (step xml), so the user sees the official message.
- unsafe_xml: the XML declares entities or external references. Uploads are untrusted, so we refuse
  it instead of passing it on (entity-expansion and external-entity tricks).
- unreadable_pdf: starts like a PDF but pypdf cannot read it, or reading it would go past our limits
  (see MAX_EMBEDDED_XML). Either way we could not check the file.
- no_embedded_xml: a readable PDF with no invoice XML inside, i.e. an ordinary PDF invoice or not an
  invoice at all. Under SHARED_RULES we never read invoice data from the PDF picture.

`profile_allowed` is False for MINIMUM and BASIC-WL: they do not carry the data a valid e-invoice
needs (docs/PROBLEM.md, valid formats).

`profile_covered` is False for BASIC and EXTENDED: allowed profiles (L-09), but the official XRechnung
rule set NoCap runs has no scenario for them (KoSIT answers "no scenario matched" for all 28 FeRD
samples). Such a file is not sent either; its result is `not_covered`, neither red nor green
(contract Proposal 7), because KoSIT has nothing to say about it.

`pre_kosit_reason` (contract Proposal 3) says why KoSIT is not asked at all. It becomes the result's
`validation.invalid_reason`, with `assessment` null: KoSIT gave no verdict, so none is invented.
not_well_formed is not such a reason: that file still goes to KoSIT.
"""

from __future__ import annotations

import io
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Literal

from pypdf import Configuration, PdfReader, apply_configuration

from nocap import safexml

Container = Literal["xml", "pdf"]
Syntax = Literal["ubl", "cii"]
Profile = Literal["MINIMUM", "BASIC-WL", "BASIC", "EN16931", "EXTENDED"]
Problem = Literal["not_well_formed", "unsafe_xml", "unreadable_pdf", "no_embedded_xml"]
PreKositReason = Literal["no_embedded_xml", "profile_not_allowed", "unsafe_xml", "unreadable_pdf"]

UBL_ROOTS = {
    "{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice",
    "{urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2}CreditNote",
}
CII_ROOT = "{urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100}CrossIndustryInvoice"
NS = {
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
}

# BT-24 (GuidelineSpecifiedDocumentContextParameter/ID) per profile, ZUGFeRD 2.1+ / Factur-X 1.0.
# Only values seen in the pinned samples (tests/test_formats.py checks every one of them). An unknown
# value (e.g. a ZUGFeRD file with the XRechnung profile) gives profile None and the file still goes to
# KoSIT, which then decides.
PROFILE_BY_GUIDELINE: dict[str, Profile] = {
    "urn:factur-x.eu:1p0:minimum": "MINIMUM",
    "urn:factur-x.eu:1p0:basicwl": "BASIC-WL",
    "urn:cen.eu:en16931:2017#compliant#urn:factur-x.eu:1p0:basic": "BASIC",
    "urn:cen.eu:en16931:2017": "EN16931",
    "urn:cen.eu:en16931:2017#conformant#urn:factur-x.eu:1p0:extended": "EXTENDED",
}
NOT_ALLOWED: frozenset[Profile] = frozenset({"MINIMUM", "BASIC-WL"})
NOT_COVERED: frozenset[Profile] = frozenset({"BASIC", "EXTENDED"})

# Names of the embedded invoice file: Factur-X / ZUGFeRD 2.1+, ZUGFeRD 2.0, ZUGFeRD XRechnung profile.
EMBEDDED_NAMES = ("factur-x.xml", "zugferd-invoice.xml", "xrechnung.xml")
# The PDF header may come after a little junk; readers look in the first 1024 bytes.
PDF_MAGIC_WINDOW = 1024
# A 10 MB upload can hide a stream that inflates to gigabytes (a "zip bomb"). The invoice XML we pass
# on may be no bigger than an XML upload may be (the API's 10 MB limit), so pypdf stops decompressing
# any single stream there. pypdf's own defaults are 75 MB per stream, 250 MB for all attachments.
MAX_EMBEDDED_XML = 10 * 1024 * 1024
_PDF_LIMITS = Configuration().with_overwrites(
    zlib_maximum_output_length=MAX_EMBEDDED_XML,
    lzw_maximum_output_length=MAX_EMBEDDED_XML,
    run_length_maximum_output_length=MAX_EMBEDDED_XML,
    brotli_maximum_output_length=MAX_EMBEDDED_XML,
    jbig2_maximum_output_length=MAX_EMBEDDED_XML,
    array_based_stream_maximum_output_length=MAX_EMBEDDED_XML,
    embedded_files_maximum_output_length=MAX_EMBEDDED_XML,
)


@dataclass(frozen=True)
class Detected:
    container: Container
    syntax: Syntax | None = None
    xml: bytes | None = None
    embedded_name: str | None = None
    customization_id: str | None = None
    profile: Profile | None = None
    problem: Problem | None = None

    @property
    def profile_allowed(self) -> bool:
        return self.profile not in NOT_ALLOWED

    @property
    def profile_covered(self) -> bool:
        return self.profile not in NOT_COVERED

    @property
    def pre_kosit_reason(self) -> PreKositReason | None:
        """Why this file is invalid before KoSIT runs, or None. None alone does not mean "sent":
        a BASIC or EXTENDED file is not sent either (`profile_covered`)."""
        if self.problem == "unsafe_xml" or self.problem == "unreadable_pdf" or self.problem == "no_embedded_xml":
            return self.problem
        if not self.profile_allowed:
            return "profile_not_allowed"
        return None


@dataclass(frozen=True)
class _XmlInfo:
    syntax: Syntax | None
    customization_id: str | None
    problem: Problem | None


def detect(data: bytes) -> Detected:
    if b"%PDF-" in data[:PDF_MAGIC_WINDOW]:
        return _detect_pdf(data)
    info = _inspect_xml(data)
    return Detected(
        container="xml",
        syntax=info.syntax,
        xml=None if info.problem == "unsafe_xml" else data,
        customization_id=info.customization_id,
        profile=_profile(info),
        problem=info.problem,
    )


def _detect_pdf(data: bytes) -> Detected:
    try:
        with apply_configuration(_PDF_LIMITS):
            found = _embedded_invoice(PdfReader(io.BytesIO(data)))
    except Exception:  # noqa: BLE001 - pypdf raises many exception types on broken or hostile input
        return Detected(container="pdf", problem="unreadable_pdf")
    if found is None:
        return Detected(container="pdf", problem="no_embedded_xml")
    name, xml = found

    info = _inspect_xml(xml)
    return Detected(
        container="pdf",
        syntax=info.syntax,
        xml=None if info.problem == "unsafe_xml" else xml,
        embedded_name=name,
        customization_id=info.customization_id,
        profile=_profile(info),
        problem=info.problem,
    )


def _embedded_invoice(reader: PdfReader) -> tuple[str, bytes] | None:
    """The invoice XML attachment, by name preference. Only that one file is ever decompressed:
    a PDF may carry any number of other attachments, and we never need their content."""
    by_name = {f.name.lower(): f for f in reader.attachment_list}
    for wanted in EMBEDDED_NAMES:
        if wanted in by_name:
            content = by_name[wanted].content
            if content:
                return by_name[wanted].name, content
    return None


def _inspect_xml(data: bytes) -> _XmlInfo:
    try:
        root = safexml.parse(data)
    except safexml.DefusedXmlException:
        return _XmlInfo(None, None, "unsafe_xml")
    except safexml.ParseError:
        return _XmlInfo(None, None, "not_well_formed")

    if root.tag in UBL_ROOTS:
        return _XmlInfo("ubl", _text(root.find("cbc:CustomizationID", NS)), None)
    if root.tag == CII_ROOT:
        path = "rsm:ExchangedDocumentContext/ram:GuidelineSpecifiedDocumentContextParameter/ram:ID"
        return _XmlInfo("cii", _text(root.find(path, NS)), None)
    return _XmlInfo(None, None, None)


def _profile(info: _XmlInfo) -> Profile | None:
    """ZUGFeRD / Factur-X is always CII, so a UBL file never has a profile, whatever its BT-24 says."""
    if info.syntax != "cii" or info.customization_id is None:
        return None
    return PROFILE_BY_GUIDELINE.get(info.customization_id)


def _text(element: ET.Element | None) -> str | None:
    if element is None or element.text is None:
        return None
    return element.text.strip() or None
