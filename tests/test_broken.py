"""Checks the broken test invoices in data/broken against cases.json.

1. Up to date (stdlib only): every file is exactly what generate.py builds from the official
   samples, and every file has a case.
2. Ground truth (needs Docker): the pinned KoSIT validator rejects every file with exactly the
   expected error-level rules. Warnings and information messages are not pinned. Each file also
   gets the result type tests/test_rule_map.py expects for it (format / VAT-relevant / other /
   unclassified).
3. One docker command (stdlib only): no Python file builds its own `docker run` for KoSIT except
   nocap/kosit.py and the listed exceptions.
"""

import importlib.util
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from functools import cache
from pathlib import Path

from ci import slow
from test_kosit import docker_available as docker_available

ROOT = Path(__file__).resolve().parents[1]
BROKEN = ROOT / "data" / "broken"
VALIDATOR_DIR = ROOT / "validator"
IMAGE = "nocap-validator:1.6.3-xr3.0.2-2026-08-31"
NS = {"rep": "http://www.xoev.de/de/validator/varl/1"}

_spec = importlib.util.spec_from_file_location("broken_generate", BROKEN / "generate.py")
assert _spec is not None and _spec.loader is not None, "data/broken/generate.py is missing"
generate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(generate)
CASES = generate.load_cases()
PDF_CASES = [case for case in CASES if case.get("pdf")]
BASE_CASES = [case for case in CASES if "base_edits" in case]


class BrokenFilesTest(unittest.TestCase):
    def test_at_least_ten_cases_with_unique_ids(self) -> None:
        ids = [case["id"] for case in CASES]
        self.assertGreaterEqual(len(ids), 10)
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_case_says_why_and_what_kosit_reports(self) -> None:
        for case in CASES:
            with self.subTest(case["id"]):
                self.assertTrue(case["why"].strip())
                self.assertEqual(case["expected"]["assessment"], "reject")
                self.assertIsInstance(case["expected"]["scenario_matched"], bool)
                self.assertEqual(case["expected"]["errors"], sorted(set(case["expected"]["errors"])))

    def test_files_match_generator(self) -> None:
        for case in CASES:
            for name, data in generate.outputs(case).items():
                with self.subTest(name):
                    self.assertEqual((BROKEN / name).read_bytes(), data)

    def test_no_file_without_a_case(self) -> None:
        on_disk = sorted(p.stem for p in BROKEN.glob("*.xml"))
        self.assertEqual(on_disk, sorted(case["id"] for case in CASES))
        pdfs = sorted(p.stem for p in BROKEN.glob("*.pdf"))
        self.assertEqual(pdfs, sorted(case["id"] for case in PDF_CASES))

    def test_pdf_is_the_same_bytes_for_the_same_xml(self) -> None:
        # No date or random /ID in it, so --check can compare bytes.
        self.assertEqual(generate.build_pdf(b"<x/>"), generate.build_pdf(b"<x/>"))
        self.assertNotEqual(generate.build_pdf(b"<x/>"), generate.build_pdf(b"<y/>"))

    def test_a_file_with_base_edits_is_still_one_mistake_from_its_valid_copy(self) -> None:
        # Only K (intra-community) needs them today; a new one has to be argued, see generate.py.
        self.assertEqual(
            sorted(case["id"] for case in BASE_CASES),
            [
                "cii-intra-community-without-buyer-vat-id",
                "ubl-intra-community-without-buyer-vat-id",
                "zugferd-en16931-intra-community-without-buyer-vat-id",
            ],
        )
        for case in BASE_CASES:
            with self.subTest(case["id"]):
                self.assertEqual(len(case["edits"]), 1)
                self.assertIn(f"{len(case['base_edits'])} edits", case["why"])
                self.assertNotEqual(generate.build_base(case), generate.build(case))

    def test_edit_that_matches_twice_is_refused(self) -> None:
        case = {
            "id": "ambiguous",
            "source": "xrechnung/standard/01.01a-INVOICE_ubl.xml",
            "edits": [{"find": "<cbc:ID>VAT</cbc:ID>", "replace": ""}],
        }
        with self.assertRaises(ValueError):
            generate.build(case)


# A Python argument list that starts a docker container ("docker" then "run"), across line breaks.
DOCKER_RUN = re.compile(r"""["']docker["'],\s*["']run["'],""")
# Python files that build their own `docker run`, and why. Checking a file with KoSIT stays in
# nocap.kosit alone; these do something else with Docker, or assert KoSIT's exit code, which
# run_kosit / run_kosit_many deliberately don't return (success is judged per report).
OWN_DOCKER_RUN = {
    "tests/test_validator.py": "Phase 0 command-line check, asserts exit code 0 / non-zero",
    "tests/test_kosit_runner.py": "starts the KoSIT runner (a service, not a check) to compare it with run_kosit",
    "tests/test_postgres.py": "starts a throwaway PostgreSQL, no KoSIT",
}


class OneDockerCommandTest(unittest.TestCase):
    """The docker command for KoSIT is built in one place, nocap.kosit._docker_run, so flags can't drift."""

    def test_only_kosit_py_builds_the_docker_run_command(self) -> None:
        files = subprocess.run(
            ["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.split()
        found = {f: len(DOCKER_RUN.findall((ROOT / f).read_text(encoding="utf-8"))) for f in files}
        found = {f: n for f, n in found.items() if n}
        self.assertEqual(found, {"backend/nocap/kosit.py": 1} | dict.fromkeys(OWN_DOCKER_RUN, 1))

    def test_the_pattern_finds_a_docker_command(self) -> None:
        # Guards the test above: it would pass on any tree if the pattern matched nothing.
        self.assertEqual(len(DOCKER_RUN.findall('[\n    "docker",\n    "run",\n    "--rm",\n]')), 1)


def broken_reports() -> dict[str, bytes]:
    """KoSIT's report for every broken file, by case id. One container run per test process.

    Runs through nocap.kosit.run_kosit_many, so the docker command is the app's own (one command in
    the repo, see OneDockerCommandTest). Inside the container each file is /in/invoice-N.xml, not its
    case id; KoSIT prints that path only in the message for a file that is not well-formed XML
    (ubl-truncated). No caller compares these bytes to a recorded message: they read rule ids,
    verdicts and scenarios, or the masked prompt input, where the path is already masked.
    A file without a usable report is left out (test_every_file_has_a_report then fails).
    """
    return _kosit_batch()[0]


def base_reports() -> dict[str, bytes]:
    """KoSIT's report for the valid copy (generate.build_base) of every case with `base_edits`, by case id."""
    return _kosit_batch()[1]


@cache
def _kosit_batch() -> tuple[dict[str, bytes], dict[str, bytes]]:
    # The valid copies go into the same container run as the broken files, written to a temp dir
    # because data/broken holds broken files only.
    # Imported here so part 1 of this file stays stdlib only.
    sys.path.insert(0, str(ROOT / "backend"))
    from nocap.kosit import KositRun, run_kosit_many

    subprocess.run(
        ["docker", "build", "-q", "-t", IMAGE, str(VALIDATOR_DIR)], check=True, capture_output=True, timeout=600
    )
    with tempfile.TemporaryDirectory(prefix="nocap-base-") as tmp:
        bases = [Path(tmp, f"{case['id']}.xml") for case in BASE_CASES]
        for case, path in zip(BASE_CASES, bases, strict=True):
            path.write_bytes(generate.build_base(case))
        runs = run_kosit_many([*(BROKEN / f"{case['id']}.xml" for case in CASES), *bases])
    reports = {path: run.report_xml for path, run in runs.items() if isinstance(run, KositRun)}
    broken = {path.stem: raw for path, raw in reports.items() if path.parent == BROKEN}
    return broken, {path.stem: raw for path, raw in reports.items() if path in bases}


@unittest.skipUnless(docker_available(), "Docker is not available")
class BrokenValidationTest(unittest.TestCase):
    raw: dict[str, bytes]
    reports: dict[str, ET.Element]

    @classmethod
    def setUpClass(cls) -> None:
        cls.raw = broken_reports()
        cls.reports = {case_id: ET.fromstring(raw) for case_id, raw in cls.raw.items()}

    def test_every_file_has_a_report(self) -> None:
        self.assertEqual(sorted(self.reports), sorted(case["id"] for case in CASES))

    def test_every_file_is_rejected_with_the_expected_rules(self) -> None:
        for case in CASES:
            with self.subTest(case["id"]):
                report = self.reports[case["id"]]
                expected = case["expected"]
                self.assertIsNotNone(report.find("rep:assessment/rep:reject", NS))
                self.assertEqual(report.find("rep:scenarioMatched", NS) is not None, expected["scenario_matched"])
                errors = {
                    m.get("code") for m in report.iterfind(".//rep:message", NS) if m.get("level") in ("error", "fatal")
                }
                self.assertEqual(sorted(errors), expected["errors"])

    def test_no_error_is_tolerated(self) -> None:
        # nocap.kosit marks `tolerated` per rule from KoSIT's scenario list (tolerated_rules.json). No broken
        # file has an error its scenario lowers, so the flag is false everywhere, as it was per report.
        from nocap.kosit import parse_report

        for case_id, raw in self.raw.items():
            with self.subTest(case_id):
                self.assertEqual([f.rule_id for f in parse_report(raw).findings if f.tolerated], [])

    def test_the_valid_copy_before_the_mistake_is_accepted_without_any_message(self) -> None:
        # The proof that a base_edits file breaks only where its one `edits` entry says.
        reports = {case_id: ET.fromstring(raw) for case_id, raw in base_reports().items()}
        self.assertEqual(sorted(reports), sorted(case["id"] for case in BASE_CASES))
        for case_id, report in reports.items():
            with self.subTest(case_id):
                self.assertIsNotNone(report.find("rep:assessment/rep:accept", NS))
                self.assertIsNotNone(report.find("rep:scenarioMatched", NS))
                self.assertEqual([m.get("code") for m in report.iterfind(".//rep:message", NS)], [])

    def test_every_file_gets_the_expected_result_type(self) -> None:
        # Imported here so part 1 of this file stays stdlib only.
        sys.path.insert(0, str(ROOT / "backend"))
        sys.path.insert(0, str(ROOT / "tests"))
        from test_rule_map import EXPECTED_REASON, RULES

        from nocap.kosit import parse_report

        for case in CASES:
            with self.subTest(case["id"]):
                r = parse_report(self.raw[case["id"]])
                self.assertEqual(r.invalid_reason, EXPECTED_REASON[case["id"]])
                for f in r.findings:
                    if f.rule_id in RULES:
                        self.assertLessEqual(set(f.business_terms), set(RULES[f.rule_id]["rule_terms"]), f.rule_id)


class BrokenPdfTest(unittest.TestCase):
    """The broken ZUGFeRD PDFs (cases with "pdf": true) through NoCap's own PDF path.

    1. NoCap's reader (pypdf, nocap.formats.detect) finds the attached factur-x.xml, reads profile
       EN16931 from BT-24, and the XML it extracts is the committed <id>.xml byte for byte.
    2. With Docker: check_file on the PDF, with the app's own KoSIT call (run_kosit, one container
       per file as for an upload), gives exactly the case's expected error rules.
    """

    def test_there_are_broken_pdfs(self) -> None:
        self.assertEqual(len(PDF_CASES), 8)

    def test_the_readme_counts_the_pdfs_right(self) -> None:
        # P2-115 added a PDF and left "six" in the heading while the text said seven. The heading
        # carries no number now; the one number in the section text must be the real count.
        words = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
                 "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
                 "eighteen", "nineteen", "twenty"]  # fmt: skip
        readme = (BROKEN / "README.md").read_text(encoding="utf-8")
        headings = [line for line in readme.splitlines() if line.startswith("## ") and "PDF" in line]
        self.assertEqual(headings, ["## The ZUGFeRD PDFs"])
        counted = re.findall(r"so (\w+) cases also exist as a\s+PDF", readme)
        self.assertEqual(counted, [words[len(PDF_CASES)]])

    def test_the_extracted_xml_is_the_committed_xml(self) -> None:
        sys.path.insert(0, str(ROOT / "backend"))
        from nocap.formats import detect

        for case in PDF_CASES:
            with self.subTest(case["id"]):
                found = detect((BROKEN / f"{case['id']}.pdf").read_bytes())
                self.assertEqual((found.container, found.syntax, found.profile), ("pdf", "cii", "EN16931"))
                self.assertEqual(found.embedded_name, "factur-x.xml")
                self.assertIsNone(found.problem)
                self.assertEqual(found.xml, (BROKEN / f"{case['id']}.xml").read_bytes())

    @slow
    @unittest.skipUnless(docker_available(), "Docker is not available")
    def test_the_real_result_path_reports_the_expected_rules(self) -> None:
        sys.path.insert(0, str(ROOT / "backend"))
        from datetime import date

        from nocap.result import check_file

        broken_reports()  # builds the pinned image if needed (cached per process)
        for case in PDF_CASES:
            with self.subTest(case["id"]):
                name = f"{case['id']}.pdf"
                body = check_file(name, (BROKEN / name).read_bytes(), checked_on=date(2026, 12, 4)).body
                self.assertEqual((body["format"]["container"], body["format"]["profile"]), ("pdf", "EN16931"))
                self.assertEqual(body["validation"]["assessment"], "reject")
                errors = sorted({f["rule_id"] for f in body["findings"] if f["severity"] == "error"})
                self.assertEqual(errors, case["expected"]["errors"])


if __name__ == "__main__":
    unittest.main()
