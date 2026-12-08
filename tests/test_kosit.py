"""KoSIT report → structured findings (backend/nocap/kosit.py).

Offline tests read real reports written by the pinned validator (tests/fixtures/kosit-reports,
see README there). The end-to-end test runs the validator image and needs Docker; it is skipped
(not passed) without it.
"""

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import cache
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from ci import in_ci, slow  # noqa: E402

from nocap.kosit import IMAGE, KositError, KositReport, KositRun, parse_report, run_kosit, run_kosit_many  # noqa: E402

REPORTS = ROOT / "tests" / "fixtures" / "kosit-reports"
BROKEN = ROOT / "data" / "broken"


def report(name: str) -> KositReport:
    return parse_report((REPORTS / f"{name}-report.xml").read_bytes())


@cache
def docker_available() -> bool:
    """Whether `docker info` answers. Asked once per test run: many test modules need it at
    import, and `docker info` alone takes 1 s to 20 s on Docker Desktop."""
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True).returncode == 0


class ParseReportTest(unittest.TestCase):
    def test_official_sample_with_tolerated_error_is_yellow_not_green(self) -> None:
        r = report("05.01a-INVOICE_ubl")
        self.assertEqual(r.engine, "KoSIT Validator 1.6.3")
        self.assertEqual(r.scenario, "EN16931 XRechnung Extension (UBL Invoice)")
        self.assertEqual((r.assessment, r.outcome, r.invalid_reason), ("accept", "valid_with_notes", None))
        self.assertEqual(r.counts, {"error": 1, "warning": 1, "information": 1})
        error, warning, info = r.findings
        self.assertEqual((error.rule_id, error.severity, error.tolerated), ("BR-CO-16", "error", True))
        self.assertEqual(error.business_terms, ["BT-115", "BT-112", "BT-113", "BT-114"])
        assert error.location.xpath is not None
        self.assertTrue(error.location.xpath.endswith("}LegalMonetaryTotal[1]"))
        self.assertEqual((warning.rule_id, warning.category, warning.tolerated), ("UBL-CR-470", None, False))
        self.assertEqual(info.rule_id, "BR-DE-TMP-32")
        # Message text is KoSIT's, only outer whitespace trimmed.
        self.assertTrue(info.kosit_message.startswith("[BR-DE-TMP-32] Eine Rechnung sollte"))

    def test_missing_buyer_reference_is_rejected_with_br_de_15_not_vat_relevant(self) -> None:
        r = report("ubl-no-buyer-reference")
        self.assertEqual((r.assessment, r.outcome), ("reject", "invalid"))
        errors = [f for f in r.findings if f.severity == "error"]
        self.assertEqual([f.rule_id for f in errors], ["BR-DE-15"])
        self.assertEqual(errors[0].business_terms, ["BT-10"])
        # The BMF's own example of a business-rule error that does not matter for VAT (L-13).
        self.assertEqual((errors[0].category, errors[0].category_source), ("other_business_rule", "L-13"))
        self.assertEqual(r.invalid_reason, "other_rule_error_only")

    def test_missing_seller_vat_id_is_vat_relevant(self) -> None:
        r = report("cii-no-seller-vat-id")
        errors = [(f.rule_id, f.category, f.category_source) for f in r.findings if f.severity == "error"]
        self.assertEqual(errors, [("BR-S-02", "vat_relevant", "L-19")] * 2 + [("BR-DE-16", "vat_relevant", "L-19")])
        self.assertEqual(r.invalid_reason, "vat_relevant_rule_error")

    def test_cii_findings_keep_every_kosit_message(self) -> None:
        r = report("cii-no-seller-vat-id")
        self.assertEqual(r.scenario, "EN16931 XRechnung (CII)")
        self.assertEqual([f.rule_id for f in r.findings if f.severity == "error"], ["BR-S-02", "BR-S-02", "BR-DE-16"])
        self.assertEqual([f.id for f in r.findings], ["f1", "f2", "f3", "f4"])

    def test_schema_error_is_a_format_error_with_line_number(self) -> None:
        r = report("ubl-german-date-format")
        self.assertEqual(r.invalid_reason, "format_error")
        first = r.findings[0]
        self.assertEqual(
            (first.step, first.rule_id, first.category, first.category_source),
            ("schema", "cvc-datatype-valid.1.2.1", "format", "L-12"),
        )
        self.assertEqual((first.location.line, first.location.xpath), (8, None))
        self.assertIn("'04.04.2016' is not a valid value for 'date'", first.kosit_message)

    def test_not_well_formed_xml_is_a_format_error_even_without_scenario(self) -> None:
        r = report("ubl-truncated")
        self.assertIsNone(r.scenario)
        self.assertEqual(r.invalid_reason, "format_error")
        self.assertEqual([(f.step, f.rule_id) for f in r.findings], [("xml", "generic-error")])

    def test_unknown_document_type_is_not_called_a_format_error(self) -> None:
        r = report("not-an-invoice")
        self.assertIsNone(r.scenario)
        self.assertEqual(r.findings, [])
        self.assertEqual((r.assessment, r.outcome, r.invalid_reason), ("reject", "invalid", "unknown_document_type"))

    def test_unknown_document_type_matches_its_contract_example(self) -> None:
        import json

        example = json.loads(
            (ROOT / "contracts" / "examples" / "result-unknown-document-type.json").read_text(encoding="utf-8")
        )["validation"]
        r = report("not-an-invoice")
        self.assertEqual(
            {
                "engine": r.engine,
                "configuration": r.configuration,
                "scenario": r.scenario,
                "assessment": r.assessment,
                "outcome": r.outcome,
                "invalid_reason": r.invalid_reason,
                "counts": r.counts,
            },
            example,
        )

    def test_outcome_and_reason_follow_the_contract_rules(self) -> None:
        from dataclasses import asdict

        from test_contract_examples import derive_invalid_reason, derive_outcome

        for path in sorted(REPORTS.glob("*-report.xml")):
            r = parse_report(path.read_bytes())
            with self.subTest(path.name):
                findings = [asdict(f) for f in r.findings]
                self.assertEqual(r.outcome, derive_outcome(r.assessment, findings))
                expected = derive_invalid_reason(findings, r.scenario) if r.outcome == "invalid" else None
                self.assertEqual(r.invalid_reason, expected)

    def test_garbage_is_an_engine_error_not_an_invalid_invoice(self) -> None:
        for data in (b"", b"<html/>", b"<rep:report xmlns:rep='http://www.xoev.de/de/validator/varl/1'/>"):
            with self.subTest(data), self.assertRaises(KositError):
                parse_report(data)


@unittest.skipUnless(docker_available(), "Docker is not available")
class RunKositTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        subprocess.run(
            ["docker", "build", "-q", "-t", IMAGE, str(ROOT / "validator")],
            check=True,
            capture_output=True,
            timeout=600,
        )

    def test_end_to_end_reject_keeps_original_reports(self) -> None:
        run = run_kosit(ROOT / "validator" / "fixtures" / "broken-no-buyer-reference_ubl.xml")
        self.assertEqual(run.report.assessment, "reject")
        self.assertEqual({f.rule_id for f in run.report.findings if f.severity == "error"}, {"BR-DE-15"})
        self.assertIn(b"<rep:report", run.report_xml)
        self.assertIn(b"<html", run.report_html)

    def test_end_to_end_accept(self) -> None:
        run = run_kosit(ROOT / "validator" / "fixtures" / "01.01a-INVOICE_uncefact.xml")
        self.assertEqual((run.report.assessment, run.report.outcome), ("accept", "valid"))
        self.assertEqual(run.report.counts["error"], 0)


class FakeDocker:
    """Stands in for `docker run`: records the command and writes the reports it is told to.

    `reports` maps an input name in the container (e.g. "invoice-1.xml") to the bytes KoSIT would
    write as its report; a name that is missing gets no report, like a validator that died.
    """

    def __init__(self, reports: dict[str, bytes], returncode: int = 0) -> None:
        self.reports = reports
        self.returncode = returncode
        self.commands: list[list[str]] = []

    def __call__(self, cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        self.commands.append(cmd)
        out = Path(next(v for v in cmd if v.endswith(":/out")).removesuffix(":/out"))
        for arg in cmd[cmd.index(IMAGE) + 1 :]:
            name = arg.removeprefix("/in/")
            if name in self.reports:
                (out / name.replace(".xml", "-report.xml")).write_bytes(self.reports[name])
        return subprocess.CompletedProcess(cmd, self.returncode, "", "boom")

    def files(self, cmd: list[str]) -> list[str]:
        return cmd[cmd.index(IMAGE) + 1 :]


class RunKositManyOfflineTest(unittest.TestCase):
    """run_kosit_many without Docker: success per report, one shared docker command."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.a, self.b, self.c = (self.dir / f"{n}.xml" for n in "abc")
        for path in (self.a, self.b, self.c):
            path.write_text("<x/>", encoding="utf-8")
        which = mock.patch("nocap.kosit.shutil.which", return_value="docker")
        which.start()
        self.addCleanup(which.stop)
        self.accept = (REPORTS / "01.01a-INVOICE_ubl-report.xml").read_bytes()
        self.reject = (REPORTS / "ubl-no-buyer-reference-report.xml").read_bytes()

    def run_many(self, fake: FakeDocker, paths: list[Path]) -> dict[Path, KositRun | KositError]:
        with mock.patch("nocap.kosit.subprocess.run", fake):
            return run_kosit_many(paths)

    def test_batch_exit_code_is_ignored_each_file_judged_by_its_report(self) -> None:
        fake = FakeDocker({"invoice-0.xml": self.accept, "invoice-1.xml": self.reject}, returncode=1)
        results = self.run_many(fake, [self.a, self.b])
        a, b = results[self.a], results[self.b]
        assert isinstance(a, KositRun) and isinstance(b, KositRun)
        self.assertEqual((a.report.assessment, b.report.assessment), ("accept", "reject"))
        self.assertEqual(len(fake.commands), 1)

    def test_missing_or_broken_report_is_an_error_for_that_file_only(self) -> None:
        fake = FakeDocker({"invoice-0.xml": self.accept, "invoice-2.xml": b"<not a report"})
        results = self.run_many(fake, [self.a, self.b, self.c])
        self.assertIsInstance(results[self.a], KositRun)
        self.assertIsInstance(results[self.b], KositError)
        self.assertIn("wrote no report", str(results[self.b]))
        self.assertIsInstance(results[self.c], KositError)
        self.assertIn("not well-formed", str(results[self.c]))

    def test_unreadable_input_is_an_error_for_that_file_only(self) -> None:
        missing = self.dir / "gone.xml"
        fake = FakeDocker({"invoice-1.xml": self.accept})
        results = self.run_many(fake, [missing, self.a])
        self.assertIsInstance(results[missing], KositError)
        self.assertIsInstance(results[self.a], KositRun)
        self.assertEqual(fake.files(fake.commands[0]), ["/in/invoice-1.xml"])

    def test_nothing_readable_starts_no_container(self) -> None:
        fake = FakeDocker({})
        results = self.run_many(fake, [self.dir / "gone.xml"])
        self.assertIsInstance(results[self.dir / "gone.xml"], KositError)
        self.assertEqual(fake.commands, [])

    def test_keeps_input_order_and_validates_a_repeated_file_once(self) -> None:
        fake = FakeDocker({"invoice-0.xml": self.reject, "invoice-1.xml": self.accept})
        results = self.run_many(fake, [self.b, self.a, self.b])
        self.assertEqual(list(results), [self.b, self.a])
        self.assertEqual(fake.files(fake.commands[0]), ["/in/invoice-0.xml", "/in/invoice-1.xml"])

    def test_same_docker_command_as_run_kosit(self) -> None:
        fake = FakeDocker({"invoice.xml": self.accept, "invoice-0.xml": self.accept})
        with mock.patch("nocap.kosit.subprocess.run", fake):
            run_kosit(self.a)
            run_kosit_many([self.a])
        single, many = fake.commands
        # Only the temp folders and the file names inside the container may differ.
        self.assertEqual(
            [v for v in single[: single.index(IMAGE) + 1] if ":/" not in v],
            [v for v in many[: many.index(IMAGE) + 1] if ":/" not in v],
        )
        self.assertEqual([v.split(":/", 1)[1] for v in single if ":/" in v], ["in:ro", "out"])
        self.assertEqual([v.split(":/", 1)[1] for v in many if ":/" in v], ["in:ro", "out"])

    def test_equality_ignores_the_batch_file_name_only_in_xml_step_findings(self) -> None:
        r = report("ubl-no-buyer-reference")
        f = r.findings[0]
        xml = replace(f, step="xml", kosit_message="reading /in/invoice-20.xml: SXXP0003")
        rule = replace(f, kosit_message="reading /in/invoice-20.xml")
        fixed, n = as_single_run(replace(r, findings=[xml, rule]))
        self.assertEqual(n, 1)
        self.assertEqual(fixed.findings[0].kosit_message, "reading /in/invoice.xml: SXXP0003")
        self.assertEqual(fixed.findings[1], rule)

    def test_no_docker_raises(self) -> None:
        with mock.patch("nocap.kosit.shutil.which", return_value=None), self.assertRaises(KositError):
            run_kosit_many([self.a])


# One single run is one container: ~6 s per file in CI, ~11 s locally (Docker Desktop), so every
# broken file would make this test ~10 min locally (P2-122). CI (every push and PR) still compares
# every file; a local run compares only these files, one per kind of difference the batch could
# make. File name -> why it is in the set.
COVERING_SET = {
    "ubl-truncated.xml": "not well-formed XML: the one allowed difference (the file name in the message)",
    "not-an-invoice.xml": "well-formed but no scenario matches: KoSIT stops before any rule",
    "ubl-no-buyer-reference.xml": "UBL schematron reject (BR-DE-15)",
    "cii-no-seller-vat-id.xml": "CII schematron reject (BR-DE-16, BR-S-02)",
    "ubl-line-with-two-notes.xml": "UBL syntax rule reject (UBL-SR-34)",
    "cii-seller-with-two-contacts.xml": "CII syntax rule reject (CII-SR-455)",
    "zugferd-en16931-unknown-payment-means-code.xml": "ZUGFeRD XML: scenario EN16931 (CII), not XRechnung (BR-CL-16)",
}


def files_to_compare(paths: list[Path], ci: bool) -> list[Path]:
    """Every file in CI, only the covering set locally."""
    return paths if ci else [p for p in paths if p.name in COVERING_SET]


class FilesToCompareTest(unittest.TestCase):
    def test_every_covering_file_exists_so_the_local_set_never_shrinks_silently(self) -> None:
        names = {p.name for p in BROKEN.glob("*.xml")}
        self.assertEqual(sorted(set(COVERING_SET) - names), [])

    def test_ci_compares_every_file_locally_only_the_covering_set(self) -> None:
        paths = sorted(BROKEN.glob("*.xml"))
        self.assertEqual(files_to_compare(paths, ci=True), paths)
        self.assertEqual(sorted(p.name for p in files_to_compare(paths, ci=False)), sorted(COVERING_SET))

    def test_covering_set_has_the_not_well_formed_file(self) -> None:
        self.assertEqual([n for n in COVERING_SET if not well_formed(BROKEN / n)], ["ubl-truncated.xml"])


@slow
@unittest.skipUnless(docker_available(), "Docker is not available")
class RunKositManyTest(unittest.TestCase):
    """The batch says exactly what one run per file says: every broken file in CI, the covering set locally."""

    def test_equal_to_run_kosit_for_every_broken_file(self) -> None:
        subprocess.run(
            ["docker", "build", "-q", "-t", IMAGE, str(ROOT / "validator")],
            check=True,
            capture_output=True,
            timeout=600,
        )
        every = sorted(BROKEN.glob("*.xml"))
        self.assertGreaterEqual(len(every), 10)
        ci = in_ci()
        paths = files_to_compare(every, ci)
        how = "CI compares all" if ci else "covering set, CI compares all"
        print(f"\n{len(paths)} of {len(every)} files compared ({how})", file=sys.stderr)
        many = run_kosit_many(paths)
        # The single runs are independent containers; a few at a time keeps this test short.
        with ThreadPoolExecutor(max_workers=4) as pool:
            single = dict(zip(paths, pool.map(run_kosit, paths), strict=True))
        normalised: list[str] = []
        for path in paths:
            with self.subTest(path.name):
                batch = many[path]
                assert isinstance(batch, KositRun), batch
                report, n = as_single_run(batch.report)
                normalised += [path.name] * n
                # Whole report: verdict, scenario, and every finding (rule id, severity, message, location).
                self.assertEqual(report, single[path].report)
        # The one allowed difference may only appear where it is expected: once per file that is
        # not well-formed XML (today 1, ubl-truncated.xml). A new difference can't hide behind it.
        not_well_formed = [p.name for p in paths if not well_formed(p)]
        self.assertEqual(normalised, not_well_formed)
        self.assertEqual(len(normalised), 1)


# KoSIT names the file inside the container in its message for XML that is not well-formed:
# `/in/invoice-<n>.xml` in a batch, `/in/invoice.xml` with run_kosit. docs/DECISIONS.md 2026-12-03:
# only that path, only in step-`xml` findings, may be treated as equal; everything else is compared
# byte for byte. This lives in the test on purpose; kosit.py reports what KoSIT says.
BATCH_INPUT = re.compile(r"/in/invoice-\d+\.xml")


def as_single_run(report: KositReport) -> tuple[KositReport, int]:
    """The batch report as run_kosit would word it, and how many findings that changed."""
    findings, changed = [], 0
    for f in report.findings:
        if f.step == "xml" and BATCH_INPUT.search(f.kosit_message):
            f = replace(f, kosit_message=BATCH_INPUT.sub("/in/invoice.xml", f.kosit_message))
            changed += 1
        findings.append(f)
    return replace(report, findings=findings), changed


def well_formed(path: Path) -> bool:
    try:
        ET.parse(path)  # our own test files, not user input
    except ET.ParseError:
        return False
    return True


if __name__ == "__main__":
    unittest.main()
