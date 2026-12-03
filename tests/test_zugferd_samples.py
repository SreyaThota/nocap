"""Checks the pinned ZUGFeRD / Factur-X samples (data/samples/zugferd).

1. Manifest (stdlib, offline): every source is pinned (https, SHA-256, GitHub URLs to a commit),
   and both profiles NoCap must refuse (MINIMUM, BASIC-WL) are present.
2. fetch.py (stdlib, offline): a wrong checksum is rejected and leaves no file behind; an archive
   entry pointing outside the target folder is refused.
3. Downloaded files (after `python data/samples/zugferd/fetch.py`): every PDF really carries an
   embedded CII invoice with the profile the manifest promises. Skipped if the files are not there,
   unless NOCAP_REQUIRE_SAMPLES=1 (CI sets it, so a missing download fails instead of skipping).

Reading the embedded XML properly is P1-01's job. The PDF check here only scans the PDF's
compressed streams for the profile URN, which is enough to prove what each sample is.
"""

import contextlib
import importlib.util
import os
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
ZUGFERD = ROOT / "data" / "samples" / "zugferd"

_spec = importlib.util.spec_from_file_location("zugferd_fetch", ZUGFERD / "fetch.py")
assert _spec and _spec.loader
fetch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fetch)

# GuidelineSpecifiedDocumentContextParameter/ID per profile (ZUGFeRD 2.x / Factur-X 1.0).
PROFILE_URNS = {
    "MINIMUM": "urn:factur-x.eu:1p0:minimum",
    "BASIC-WL": "urn:factur-x.eu:1p0:basicwl",
    "BASIC": "urn:cen.eu:en16931:2017#compliant#urn:factur-x.eu:1p0:basic",
    "EN16931": "urn:cen.eu:en16931:2017",
    "EXTENDED": "urn:cen.eu:en16931:2017#conformant#urn:factur-x.eu:1p0:extended",
}
CII_NS = {
    "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
}
URN_PATTERN = re.compile(rb"urn:[A-Za-z0-9.:#_-]+")


def profile_urns_in_pdf(pdf: Path) -> set[str]:
    """Profile URNs inside the PDF's (usually Flate-compressed) streams that hold a CII invoice."""
    data = pdf.read_bytes()
    found = set()
    for match in re.finditer(rb"stream\r?\n", data):
        start = match.end()
        chunk = data[start : data.find(b"endstream", start)]
        with contextlib.suppress(zlib.error):  # not compressed: look at the raw bytes
            chunk = zlib.decompressobj().decompress(chunk)
        if b"CrossIndustryInvoice" in chunk:
            found |= {u.decode() for u in URN_PATTERN.findall(chunk)} & set(PROFILE_URNS.values())
    return found


def profile_urn_in_xml(xml: Path) -> str:
    element = ET.parse(xml).find(
        "rsm:ExchangedDocumentContext/ram:GuidelineSpecifiedDocumentContextParameter/ram:ID", CII_NS
    )
    assert element is not None and element.text is not None, f"no profile URN in {xml}"
    return element.text.strip()


class ManifestTest(unittest.TestCase):
    def setUp(self) -> None:
        self.sources = fetch.load_manifest()

    def test_every_source_is_pinned(self) -> None:
        self.assertEqual(len({s["id"] for s in self.sources}), len(self.sources))
        for s in self.sources:
            with self.subTest(s["id"]):
                self.assertIn(s["kind"], {"zip", "file"})
                self.assertTrue(s["url"].startswith("https://"))
                self.assertRegex(s["sha256"], r"^[0-9a-f]{64}$")
                self.assertNotIn("..", Path(s["dest"]).parts)
                self.assertFalse(Path(s["dest"]).is_absolute())
                if "github" in s["url"]:
                    # A branch name would let the bytes change under us; a commit cannot.
                    self.assertRegex(s["url"], r"/[0-9a-f]{40}/")

    def test_profiles_nocap_must_refuse_are_covered(self) -> None:
        profiles = {s["profile"] for s in self.sources if "profile" in s}
        for s in self.sources:
            profiles |= set(s.get("profile_by_folder", {}).values())
        self.assertLessEqual(profiles, set(PROFILE_URNS))
        self.assertLessEqual({"MINIMUM", "BASIC-WL", "EN16931"}, profiles)


class FetchSafetyTest(unittest.TestCase):
    def test_wrong_checksum_is_rejected_and_leaves_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            origin = Path(tmp) / "origin.pdf"
            origin.write_bytes(b"%PDF-1.7 not the pinned file")
            target = Path(tmp) / "out" / "sample.pdf"
            source = {"id": "t", "url": origin.as_uri(), "sha256": "0" * 64}
            with self.assertRaisesRegex(RuntimeError, "SHA-256 mismatch"):
                fetch.download(source, target)
            self.assertEqual(list(target.parent.iterdir()), [])

            source["sha256"] = fetch.sha256_of(origin)
            fetch.download(source, target)
            self.assertEqual(target.read_bytes(), origin.read_bytes())

    def test_archive_entry_outside_target_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "evil.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("../escaped.txt", "x")
            with (
                mock.patch.object(fetch, "FILES", Path(tmp) / "files"),
                self.assertRaisesRegex(RuntimeError, "outside target"),
            ):
                fetch.extract({"id": "t", "dest": "set", "sha256": "0" * 64}, archive)
            self.assertFalse((Path(tmp) / "files" / "escaped.txt").exists())
            self.assertFalse((Path(tmp) / "escaped.txt").exists())


class DownloadedSamplesTest(unittest.TestCase):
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

    def test_ferd_package_pdfs_match_their_folder_profile(self) -> None:
        for s in (s for s in self.sources if s["kind"] == "zip"):
            root = fetch.FILES / s["dest"]
            pdfs = sorted(root.rglob("*_fx.pdf"))
            counts = {folder: 0 for folder in s["profile_by_folder"]}
            for pdf in pdfs:
                folder = pdf.relative_to(root).parts[0]
                expected = PROFILE_URNS[s["profile_by_folder"][folder]]
                counts[folder] += 1
                with self.subTest(pdf.relative_to(root).as_posix()):
                    # FeRD ships the XML next to each PDF; both must declare the folder's profile.
                    self.assertEqual(profile_urn_in_xml(pdf.with_name(pdf.name[: -len("_fx.pdf")] + ".xml")), expected)
                    self.assertEqual(profile_urns_in_pdf(pdf), {expected})
            if s["id"] == "ferd-2.5.2":
                self.assertEqual(counts, {"BASIC": 3, "EN_16931": 25, "EXTENDED": 25})

    def test_single_files_declare_their_profile(self) -> None:
        for s in (s for s in self.sources if s["kind"] == "file"):
            with self.subTest(s["id"]):
                self.assertEqual(profile_urns_in_pdf(fetch.FILES / s["dest"]), {PROFILE_URNS[s["profile"]]})


if __name__ == "__main__":
    unittest.main()
