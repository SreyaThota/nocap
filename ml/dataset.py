"""Builds the Phase H dataset index: every public file NoCap has, its label, and its origin group.

    ml/.venv/Scripts/python ml/dataset.py        # writes ml/data/index.csv and ml/data/generated/

Labels come from WHERE a file comes from (the publisher's folder, the sample's file name, the
broken-file recipe), never from nocap.formats: the rules are one of the things being measured, so
they must not also write the answer key.

Origin group: files made from the same template share a group (the KoSIT UBL and CII twins of one
case, a FeRD sample with its validation report and its PDF copy without XML, a broken file with the
sample it was made from). The split keeps a whole group on one side, so a near-copy of a test file
is never in training.

Sources (details and licences: ml/DATASHEET.md):
- data/samples/xrechnung: KoSIT XRechnung samples, committed, licence in that folder.
- data/samples/zugferd/files: FeRD ZUGFeRD 2.5.2 samples and a small corpus, downloaded by
  data/samples/zugferd/fetch.py, NOT committed (FeRD gives no licence to redistribute).
- data/broken: NoCap's frozen broken files (committed, derived from the KoSIT samples).
- ml/data/generated: PDF copies of FeRD invoices with the embedded XML removed (the only class with
  no public example otherwise). Made here, git-ignored, never committed, for the same licence reason.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sys
from pathlib import Path

from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parents[1]
XR = ROOT / "data" / "samples" / "xrechnung"
FERD = ROOT / "data" / "samples" / "zugferd" / "files"
BROKEN = ROOT / "data" / "broken"
OUT = ROOT / "ml" / "data"
GENERATED = OUT / "generated"
TEST_SHARE = 0.3

PROFILES = {
    "MINIMUM": "zugferd-minimum",
    "BASIC-WL": "zugferd-basic-wl",
    "BASIC": "zugferd-basic",
    "EN_16931": "zugferd-en16931",
    "EXTENDED": "zugferd-extended",
}
CLASSES = (
    "xrechnung-ubl",
    "xrechnung-cii",
    "zugferd-minimum",
    "zugferd-basic-wl",
    "zugferd-basic",
    "zugferd-en16931",
    "zugferd-extended",
    "pdf-invoice-without-xml",
    "not-an-invoice",
)


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def kosit_group(name: str) -> str:
    """01.01a-INVOICE_ubl.xml and 01.01a-INVOICE_uncefact.xml come from one case: group 01.01a."""
    match = re.match(r"(\d\d\.\d\d[a-z]?)", name)
    return f"kosit:{match.group(1)}" if match else f"kosit:{name}"


def xrechnung_rows() -> list[dict[str, str]]:
    rows = []
    for path in sorted(XR.rglob("*.xml")):
        if path.name.endswith("_ubl.xml"):
            label = "xrechnung-ubl"
        elif path.name.endswith("_uncefact.xml"):
            label = "xrechnung-cii"
        else:
            continue
        rows.append(row(path, label, kosit_group(path.name), "kosit-sample"))
    return rows


def broken_rows() -> list[dict[str, str]]:
    cases = json.loads((BROKEN / "cases.json").read_text(encoding="utf-8"))["cases"]
    rows = []
    for case in cases:
        files = [p for p in (BROKEN / f"{case['id']}.xml", BROKEN / f"{case['id']}.pdf") if p.exists()]
        if case["id"].startswith("zugferd-"):  # the bare XML next to the PDF is the PDF's own invoice
            files = [p for p in files if p.suffix == ".pdf"]
        for path in files:
            source = case.get("source", "")
            group = kosit_group(Path(source).name) if source.startswith("xrechnung/") else f"broken:{case['id']}"
            if case["id"] == "not-an-invoice":
                label = "not-an-invoice"
            elif path.suffix == ".pdf":
                label = "zugferd-en16931"  # every broken PDF is a ZUGFeRD EN 16931 file (data/broken/README.md)
            elif case["id"].startswith("ubl-"):
                label = "xrechnung-ubl"
            elif case["id"].startswith("cii-"):
                label = "xrechnung-cii"
            else:
                raise SystemExit(f"no label rule for broken case {case['id']}")
            rows.append(row(path, label, group, "nocap-broken"))
    return rows


def ferd_group(path: Path) -> str:
    parts = path.relative_to(FERD).parts
    if parts[0] == "ferd-2.5.2":
        return f"ferd:{parts[2]}"  # the sample's folder, e.g. B01_Einfach
    stem = re.sub(r"^zugferd_2p1_[A-Z-]+_", "", path.stem)
    return f"corpus:{stem}"  # MINIMUM_Rechnung and BASIC-WL_Rechnung are different invoices


def ferd_rows() -> list[dict[str, str]]:
    rows = []
    for path in sorted(FERD.rglob("*.pdf")):
        if "_downloads" in path.parts:
            continue
        profile_folder = path.relative_to(FERD).parts[1]
        group = ferd_group(path)
        if path.name.endswith("_validation_report.pdf") or "attachments" in path.parts:
            rows.append(row(path, "not-an-invoice", group, "ferd-other-pdf"))
        else:
            rows.append(row(path, PROFILES[profile_folder], group, "ferd-sample"))
    return rows


def strip_xml(source: Path, target: Path) -> bool:
    """The same PDF pages with no embedded files: what a PDF invoice without XML looks like."""
    reader = PdfReader(source)
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    buffer = io.BytesIO()
    writer.write(buffer)
    data = buffer.getvalue()
    if PdfReader(io.BytesIO(data)).attachments:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return True


def generated_rows(ferd: list[dict[str, str]]) -> list[dict[str, str]]:
    rows = []
    for source in ferd:
        if not source["label"].startswith("zugferd-"):
            continue
        path = ROOT / source["path"]
        target = GENERATED / (path.stem + "_no-xml.pdf")
        if target.exists() or strip_xml(path, target):
            rows.append(row(target, "pdf-invoice-without-xml", source["group"], "generated-from-ferd"))
    return rows


def row(path: Path, label: str, group: str, source: str) -> dict[str, str]:
    assert label in CLASSES, label
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return {"path": rel(path), "label": label, "group": group, "source": source, "sha256": digest}


def build() -> list[dict[str, str]]:
    if not FERD.exists():
        raise SystemExit("FeRD samples missing: run python data/samples/zugferd/fetch.py first")
    ferd = ferd_rows()
    rows = xrechnung_rows() + broken_rows() + ferd + generated_rows(ferd)
    seen: dict[str, str] = {}
    unique = []
    for r in rows:  # the same bytes twice would be in both halves of any split: keep one
        if r["sha256"] in seen:
            continue
        seen[r["sha256"]] = r["path"]
        unique.append(r)
    return unique


def split(rows: list[dict[str, str]]) -> tuple[list[int], list[int]]:
    """Whole origin groups go to test, chosen by a hash of the group name: the same split on every
    run and every machine, about TEST_SHARE of all groups. Not stratified by class, so a class with
    one or two groups can end up with no test file (it did: MINIMUM, BASIC-WL, BASIC)."""
    groups: dict[str, list[int]] = {}
    for i, r in enumerate(rows):
        groups.setdefault(r["group"], []).append(i)
    test: list[int] = []
    for name, members in groups.items():
        if int(hashlib.sha256(name.encode()).hexdigest(), 16) % 1000 < TEST_SHARE * 1000:
            test += members
    train = [i for i in range(len(rows)) if i not in set(test)]
    return train, test


def main() -> int:
    rows = build()
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "index.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["path", "label", "group", "source", "sha256"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    counts = {c: sum(r["label"] == c for r in rows) for c in CLASSES}
    groups = len({r["group"] for r in rows})
    print(json.dumps({"files": len(rows), "groups": groups, "per_class": counts}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
