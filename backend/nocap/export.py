"""The accountant's exports of a finished check: CSV and PDF, from the stored result.

CSV: one row per finding with the contract's columns; a check without findings gets one row with
empty finding columns. Semicolons and a byte order mark, so German Excel opens it in columns with
umlauts. PDF: a short summary page written with pypdf, with KoSIT's own XML and HTML reports
attached byte for byte (docs/DECISIONS.md, 2026-12-10).
"""

from __future__ import annotations

import csv
import io
import textwrap
import unicodedata
from collections.abc import Mapping
from typing import Any

from pypdf import PdfWriter
from pypdf.generic import ContentStream, DictionaryObject, NameObject

CSV_COLUMNS = (
    "file",
    "invoice_number",
    "issue_date",
    "seller",
    "total_gross",
    "outcome",
    "rule_id",
    "severity",
    "category",
    "kosit_message",
    "what_to_do_de",
)
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def csv_export(result: Mapping[str, Any]) -> bytes:
    invoice = result["invoice"] or {}
    check = [
        _text(result["file"]["name"]),
        _text(invoice.get("number")),
        invoice.get("issue_date") or "",
        _text(invoice.get("seller_name")),
        invoice.get("total_gross") or "",  # NoCap's own decimal string, "-12.00" stays a number
        result["validation"]["outcome"],
    ]
    rows = [
        [
            *check,
            _text(finding["rule_id"]),
            finding["severity"],
            finding.get("category") or "",
            _text(finding["kosit_message"]),
            _text(_what_to_do(finding)),
        ]
        for finding in result["findings"]
    ] or [[*check, "", "", "", "", ""]]
    out = io.StringIO(newline="")
    writer = csv.writer(out, delimiter=";", lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    writer.writerows(rows)
    return out.getvalue().encode("utf-8-sig")


def _text(value: str | None) -> str:
    """A text cell a spreadsheet will not run as a formula (a file or seller name could start with =)."""
    text = value or ""
    return "'" + text if text.startswith(_FORMULA_STARTS) else text


def _what_to_do(finding: Mapping[str, Any]) -> str | None:
    explanation = finding.get("explanation") or {}
    german = explanation.get("de") or {}
    value: str | None = german.get("what_to_do")
    return value


# Labels of the PDF, German first: it is for a German accountant. (English, German) pairs.
_TITLE = ("NoCap check result", "NoCap Prüfergebnis")  # TODO(de-review)
_FILE = ("File", "Datei")  # TODO(de-review)
_CHECKED = ("Checked at (UTC)", "Geprüft am (UTC)")  # TODO(de-review)
_NUMBER = ("Invoice number", "Rechnungsnummer")  # TODO(de-review)
_DATE = ("Issue date", "Rechnungsdatum")  # TODO(de-review)
_SELLER = ("Seller", "Verkäufer")  # TODO(de-review)
_TOTAL = ("Total including VAT", "Bruttobetrag")  # TODO(de-review)
_VERDICT = ("KoSIT's assessment", "Bewertung der KoSIT")  # TODO(de-review)
_NOT_ASKED = ("not asked", "nicht geprüft")  # TODO(de-review)
_FINDINGS = ("Messages from the official validator", "Meldungen des offiziellen Prüftools")  # TODO(de-review)
_NONE = ("none", "keine")  # TODO(de-review)
_ATTACHED = (
    "KoSIT's reports are attached to this PDF.",
    "Die Berichte der KoSIT hängen an dieser PDF.",  # TODO(de-review)
)
_NOT_ADVICE = (
    "Checks against official rules. Not tax advice.",
    "Prüfung gegen offizielle Regeln. Keine Steuerberatung.",  # TODO(de-review)
)


def _both(label: tuple[str, str]) -> str:
    english, german = label
    return f"{german} / {english}"


def pdf_export(result: Mapping[str, Any], reports: Mapping[str, bytes]) -> bytes:
    """`reports` maps an attachment name to KoSIT's file; empty when KoSIT was not asked."""
    invoice = result["invoice"] or {}
    summary, validation = result["summary"], result["validation"]
    lines: list[tuple[str, int, bool]] = [(_both(_TITLE), 16, True), (_both(_NOT_ADVICE), 9, False), ("", 10, False)]
    for language in ("de", "en"):
        lines += [(summary[language]["headline"], 12, True), (summary[language]["detail"], 10, False)]
    lines.append(("", 10, False))
    total = " ".join(part for part in (invoice.get("total_gross"), invoice.get("currency")) if part)
    for label, value in (
        (_FILE, result["file"]["name"]),
        (_CHECKED, result["completed_at"].replace("T", " ").removesuffix("Z")),
        (_NUMBER, invoice.get("number")),
        (_DATE, invoice.get("issue_date")),
        (_SELLER, invoice.get("seller_name")),
        (_TOTAL, total),
        (_VERDICT, validation["assessment"] or _both(_NOT_ASKED)),
    ):
        lines.append((f"{_both(label)}: {value or '-'}", 10, False))
    lines += [("", 10, False), (_both(_FINDINGS), 11, True)]
    for finding in result["findings"]:
        lines.append((f"{finding['rule_id']} ({finding['severity']}): {finding['kosit_message']}", 10, False))
    if not result["findings"]:
        lines.append((_both(_NONE), 10, False))
    if reports:
        lines += [("", 10, False), (_both(_ATTACHED), 9, False)]
    writer = _write_pages(lines)
    for name, data in reports.items():
        writer.add_attachment(name, data)
    writer.add_metadata({"/Title": _both(_TITLE), "/Producer": "NoCap"})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


_WIDTH, _HEIGHT, _MARGIN = 595, 842, 50  # A4 in points
_CHARS_AT_10PT = 92  # characters of 10 pt Helvetica that fit between the margins


def _write_pages(lines: list[tuple[str, int, bool]]) -> PdfWriter:
    """Left-aligned text on as many A4 pages as needed, in the two standard Helvetica fonts."""
    pages: list[list[bytes]] = [[]]
    y = _HEIGHT - _MARGIN
    for text, size, bold in lines:
        for piece in textwrap.wrap(_printable(text), _CHARS_AT_10PT * 10 // size) or [""]:
            if y < _MARGIN:
                pages.append([])
                y = _HEIGHT - _MARGIN
            if piece:
                font = b"/F2" if bold else b"/F1"
                shown = _winansi(piece).hex().encode()
                pages[-1].append(b"BT %s %d Tf %d %d Td <%s> Tj ET" % (font, size, _MARGIN, y, shown))
            y -= size * 14 // 10
    writer = PdfWriter()
    for commands in pages:
        page = writer.add_blank_page(width=_WIDTH, height=_HEIGHT)
        fonts = DictionaryObject()
        for key, base in (("/F1", "/Helvetica"), ("/F2", "/Helvetica-Bold")):
            fonts[NameObject(key)] = DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject(base),
                    NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
                }
            )
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
        content = ContentStream(None, writer)
        content.set_data(b"\n".join(commands))
        page.replace_contents(content)
    return writer


def _printable(text: str) -> str:
    return "".join(c if c.isprintable() else " " for c in text)


def _winansi(text: str) -> bytes:
    """The bytes Helvetica's WinAnsi encoding can show; a letter it lacks loses its accent, or is "?"."""
    shown = bytearray()
    for char in text:
        try:
            shown += char.encode("cp1252")
        except UnicodeEncodeError:
            plain = "".join(c for c in unicodedata.normalize("NFKD", char) if not unicodedata.combining(c))
            shown += plain.encode("cp1252", "replace") or b"?"
    return bytes(shown)
