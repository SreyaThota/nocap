"""Builds the broken test invoices in data/broken from official KoSIT samples.

Every case in cases.json takes one official sample from data/samples and applies small text
edits (find -> replace). Each `find` must occur exactly once, so an edit can never silently hit
the wrong element. A `"\\n"` in find/replace stands for the source file's own line ending
(the official samples use CRLF). Cases with `content` instead of `source` are synthetic files.

A case may also have `base_edits`, applied before `edits`, when no official sample is a valid
starting point for the mistake (VAT category K: no official XRechnung sample has it). The
`base_edits` must give a VALID invoice, so the file is still one mistake away from a valid one;
tests/test_broken.py checks that with KoSIT on `build_base(case)`, which is never committed.

A case with `"pdf": true` also gets a ZUGFeRD-style PDF, `<id>.pdf`: one page that says it is a
synthetic test file, with the case's XML attached byte for byte as `factur-x.xml`. That is the
part NoCap reads (PDF -> embedded XML -> KoSIT); it never reads the picture. The PDF is written
here by hand, not with pypdf, so its bytes don't change when pypdf is updated, and NoCap's own
pypdf reader is tested on a file pypdf did not write. It is not PDF/A-3 (no XMP metadata, no
embedded fonts, no /AF), so it is not a conforming ZUGFeRD file, only its invoice path is.

    python data/broken/generate.py          # (re)write data/broken/*.xml and *.pdf
    python data/broken/generate.py --check  # exit 1 if a committed file differs (used by tests)

Standard library only.
"""

import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SAMPLES = HERE.parent / "samples"

# What the PDF's one page says. ASCII without ( ) \ so it needs no escaping in a PDF string.
PAGE_TEXT = (
    "Synthetic test file for NoCap, not a real invoice.",
    "The invoice data is only in the attached factur-x.xml.",
    "Built by data/broken/generate.py from an official KoSIT sample, Apache-2.0.",
    "Not PDF/A-3: this PDF only carries the XML.",
)


def load_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))["cases"]
    return cases


def build(case: dict[str, Any]) -> bytes:
    if "content" in case:
        content: str = case["content"]
        return content.encode("utf-8")
    return apply_edits(case, build_base(case), case["edits"])


def build_base(case: dict[str, Any]) -> bytes:
    """The case's source sample after its `base_edits` (if any): the valid file the mistake is made in."""
    data: bytes = (SAMPLES / case["source"]).read_bytes()
    return apply_edits(case, data, case.get("base_edits", []))


def apply_edits(case: dict[str, Any], data: bytes, edits: list[dict[str, str]]) -> bytes:
    eol = "\r\n" if b"\r\n" in data else "\n"
    for edit in edits:
        find: bytes = edit["find"].replace("\n", eol).encode("utf-8")
        replace: bytes = edit["replace"].replace("\n", eol).encode("utf-8")
        count = data.count(find)
        if count != 1:
            raise ValueError(f"{case['id']}: expected 1 match for {edit['find']!r}, found {count}")
        data = data.replace(find, replace)
    return data


def build_pdf(xml: bytes) -> bytes:
    """A one-page PDF with `xml` attached as factur-x.xml. Same input, same bytes (no date, no /ID)."""
    lines = "".join(f"({line}) Tj T* " for line in PAGE_TEXT)
    page = f"BT /F1 11 Tf 14 TL 56 780 Td {lines}ET".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R /Names << /EmbeddedFiles 6 0 R >> >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842]"
        b" /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(page), page),
        b"<< /Names [(factur-x.xml) 7 0 R] >>",
        b"<< /Type /Filespec /F (factur-x.xml) /UF (factur-x.xml) /EF << /F 8 0 R >> >>",
        b"<< /Type /EmbeddedFile /Subtype /text#2Fxml /Length %d >>\nstream\n%s\nendstream" % (len(xml), xml),
    ]
    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def outputs(case: dict[str, Any]) -> dict[str, bytes]:
    """File name -> bytes for one case: its XML, and its PDF if the case has `"pdf": true`."""
    xml = build(case)
    files = {f"{case['id']}.xml": xml}
    if case.get("pdf"):
        files[f"{case['id']}.pdf"] = build_pdf(xml)
    return files


def main(argv: list[str]) -> int:
    check = "--check" in argv
    stale = []
    for case in load_cases():
        for name, data in outputs(case).items():
            path = HERE / name
            if check:
                if not path.exists() or path.read_bytes() != data:
                    stale.append(path.name)
            else:
                path.write_bytes(data)
    if stale:
        print("out of date, run python data/broken/generate.py:", ", ".join(stale))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
