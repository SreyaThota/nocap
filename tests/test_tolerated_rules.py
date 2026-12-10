"""Which error KoSIT tolerates, per scenario (backend/nocap/tolerated_rules.json, used by nocap/kosit.py).

1. Pinned (offline): the file says which image and configuration zip it was read from, the same as
   rule_texts.json. Every rule KoSIT tolerates in an official sample is in its scenario's list.
2. Per rule, not per report (offline, real 05.01a report): an error stays tolerated when the report is
   rejected for another reason; a rule the scenario does not lower is never tolerated, even if another
   scenario lowers it (BR-CO-16 on a standard XRechnung); an unknown scenario falls back to "every
   error in an accepted report". The verdict and the colour are KoSIT's in every case.
3. Generator (offline): only warning/information lines count, a scenario without any is kept.
4. Generated + real copies (needs Docker): the image gives exactly the committed file; a copy of each
   official sample with tolerated errors, BT-10 removed, is rejected with BR-DE-15 as its only
   untolerated error, so the headline is other_rule_error_only, not unclassified_rule_error.
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from ci import slow

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "validator"))
sys.path.insert(0, str(ROOT / "tests"))

from test_kosit import docker_available  # noqa: E402
from test_samples import SAMPLES, TOLERATED_ERRORS  # noqa: E402

from nocap.kosit import IMAGE, KositReport, KositRun, parse_report, run_kosit_many  # noqa: E402
from nocap.result import check_file  # noqa: E402

_spec = importlib.util.spec_from_file_location("tolerated_rules", ROOT / "validator" / "tolerated_rules.py")
assert _spec is not None and _spec.loader is not None, "validator/tolerated_rules.py is missing"
tolerated_rules = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tolerated_rules)

DATA_FILE = ROOT / "backend" / "nocap" / "tolerated_rules.json"
DATA = json.loads(DATA_FILE.read_text(encoding="utf-8"))
SCENARIOS = DATA["scenarios"]
RULE_TEXTS = json.loads((ROOT / "backend" / "nocap" / "rule_texts.json").read_text(encoding="utf-8"))
REPORTS = ROOT / "tests" / "fixtures" / "kosit-reports"

# The scenario KoSIT matched for each official sample with tolerated errors (read from its report).
SAMPLE_SCENARIOS = {
    "extension/04.05a-INVOICE_uncefact.xml": "EN16931 XRechnung Extension (CII)",
    "extension/05.01a-INVOICE_ubl.xml": "EN16931 XRechnung Extension (UBL Invoice)",
    "technical-cases/cvd/02.01a-cvd_INVOICE_ubl.xml": "EN16931 XRechnung CVD (UBL Invoice)",
    "technical-cases/cvd/02.01a-cvd_INVOICE_uncefact.xml": "EN16931 XRechnung CVD (CII)",
}
EXTENSION_UBL = "EN16931 XRechnung Extension (UBL Invoice)"
STANDARD_UBL = "EN16931 XRechnung (UBL Invoice)"


def official_05_01a(*, scenario: str = EXTENSION_UBL, reject: bool = False) -> KositReport:
    """KoSIT's real report for official 05.01a (accepted, BR-CO-16 error), with the scenario or verdict changed."""
    raw = (REPORTS / "05.01a-INVOICE_ubl-report.xml").read_text(encoding="utf-8")
    assert raw.count(f"<s:name>{EXTENSION_UBL}</s:name>") == 1
    assert raw.count("<rep:accept>") == 1 and raw.count("</rep:accept>") == 1
    raw = raw.replace(f"<s:name>{EXTENSION_UBL}</s:name>", f"<s:name>{scenario}</s:name>")
    if reject:
        raw = raw.replace("<rep:accept>", "<rep:reject>").replace("</rep:accept>", "</rep:reject>")
    return parse_report(raw.encode("utf-8"))


def errors(report: KositReport) -> dict[str, bool]:
    return {f.rule_id: f.tolerated for f in report.findings if f.severity == "error"}


def without_buyer_reference(xml: bytes) -> bytes:
    """Remove BT-10 (UBL cbc:BuyerReference, CII ram:BuyerReference): KoSIT then rejects with BR-DE-15."""
    for prefix in (b"cbc", b"ram"):
        start = xml.find(b"<" + prefix + b":BuyerReference>")
        if start != -1:
            end_tag = b"</" + prefix + b":BuyerReference>"
            end = xml.index(end_tag, start) + len(end_tag)
            assert xml.count(end_tag) == 1
            return xml[:start] + xml[end:]
    raise AssertionError("no BuyerReference")


class PinTest(unittest.TestCase):
    def test_same_pin_as_the_rule_texts(self) -> None:
        self.assertEqual(DATA["validator"]["image"], IMAGE)
        self.assertEqual(DATA["validator"], {k: RULE_TEXTS["validator"][k] for k in DATA["validator"]})


class ContentTest(unittest.TestCase):
    def test_eleven_scenarios_only_lowered_levels_only_known_rules(self) -> None:
        self.assertEqual(len(SCENARIOS), 11)
        for name, rules in SCENARIOS.items():
            with self.subTest(name):
                self.assertEqual(list(rules), sorted(rules))
                self.assertTrue(set(rules.values()) <= {"warning", "information"}, rules)
                self.assertTrue(set(rules) <= set(RULE_TEXTS["rules"]), set(rules) - set(RULE_TEXTS["rules"]))

    def test_plain_en16931_scenarios_lower_nothing(self) -> None:
        # ZUGFeRD EN 16931 runs here: no error is ever tolerated there.
        for name in ("EN16931 (UBL Invoice)", "EN16931 (UBL CreditNote)", "EN16931 (CII)"):
            self.assertEqual(SCENARIOS[name], {})

    def test_every_error_tolerated_in_an_official_sample_is_lowered_by_its_scenario(self) -> None:
        self.assertEqual(sorted(SAMPLE_SCENARIOS), sorted(TOLERATED_ERRORS))
        for name, rules in TOLERATED_ERRORS.items():
            with self.subTest(name):
                self.assertTrue(rules <= set(SCENARIOS[SAMPLE_SCENARIOS[name]]))

    def test_br_co_16_is_lowered_by_the_extension_ubl_scenario_only(self) -> None:
        # Why a list of "rules tolerated in the samples" would be wrong: not scenario-aware.
        self.assertEqual([n for n, rules in SCENARIOS.items() if "BR-CO-16" in rules], [EXTENSION_UBL])


class PerRuleTest(unittest.TestCase):
    def test_accepted_official_report_is_unchanged(self) -> None:
        r = official_05_01a()
        self.assertEqual((r.assessment, r.outcome, r.invalid_reason), ("accept", "valid_with_notes", None))
        self.assertEqual(errors(r), {"BR-CO-16": True})
        self.assertEqual([f.tolerated for f in r.findings if f.severity != "error"], [False, False])

    def test_lowered_error_stays_tolerated_in_a_rejected_report(self) -> None:
        r = official_05_01a(reject=True)
        self.assertEqual((r.assessment, r.outcome), ("reject", "invalid"))
        self.assertEqual(errors(r), {"BR-CO-16": True})
        # A tolerated error never decides the headline; nothing else is wrong in this report.
        self.assertEqual(r.invalid_reason, "other_rule_error_only")

    def test_rule_the_scenario_does_not_lower_is_never_tolerated(self) -> None:
        r = official_05_01a(scenario=STANDARD_UBL, reject=True)
        self.assertEqual(errors(r), {"BR-CO-16": False})
        self.assertEqual(r.invalid_reason, "unclassified_rule_error")
        # Even in an accepted report: per rule, so the colour (KoSIT's) and the flag are independent.
        accepted = official_05_01a(scenario=STANDARD_UBL)
        self.assertEqual((accepted.outcome, errors(accepted)), ("valid_with_notes", {"BR-CO-16": False}))

    def test_unknown_scenario_falls_back_to_the_whole_report(self) -> None:
        self.assertEqual(errors(official_05_01a(scenario="Some other configuration")), {"BR-CO-16": True})
        self.assertEqual(errors(official_05_01a(scenario="Some other configuration", reject=True)), {"BR-CO-16": False})


class GeneratorTest(unittest.TestCase):
    def config(self, tmp: str, body: str) -> Path:
        config = Path(tmp)
        (config / "scenarios.xml").write_text(
            f'<scenarios xmlns="{tolerated_rules.SCENARIOS}">{body}</scenarios>', encoding="utf-8"
        )
        return config

    def test_only_lowering_lines_count_and_empty_scenarios_stay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = self.config(
                tmp,
                "<scenario><name>A</name><createReport>"
                '<customLevel level="warning">R-2</customLevel>'
                '<customLevel level="error">R-3</customLevel>'
                '<customLevel level="information"> R-1 </customLevel>'
                "</createReport></scenario><scenario><name>B</name></scenario>",
            )
            self.assertEqual(tolerated_rules.extract(config), {"A": {"R-1": "information", "R-2": "warning"}, "B": {}})

    def test_unexpected_lines_fail(self) -> None:
        bodies = {
            "unknown level": '<scenario><name>A</name><customLevel level="fatal">R</customLevel></scenario>',
            "no rule": '<scenario><name>A</name><customLevel level="warning"/></scenario>',
            "rule twice": '<scenario><name>A</name><customLevel level="warning">R</customLevel>'
            '<customLevel level="error">R</customLevel></scenario>',
            "name twice": "<scenario><name>A</name></scenario><scenario><name>A</name></scenario>",
        }
        for case, body in bodies.items():
            with self.subTest(case), tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
                tolerated_rules.extract(self.config(tmp, body))


@slow
@unittest.skipUnless(docker_available(), "Docker is not available")
class FromImageTest(unittest.TestCase):
    runs: dict[str, KositRun]
    copies: dict[str, bytes]

    @classmethod
    def setUpClass(cls) -> None:
        subprocess.run(
            ["docker", "build", "-q", "-t", IMAGE, str(ROOT / "validator")],
            check=True,
            capture_output=True,
            timeout=600,
        )
        with tempfile.TemporaryDirectory(prefix="nocap-tolerated-") as tmp:
            copies = {Path(tmp, f"copy{i}.xml"): name for i, name in enumerate(sorted(TOLERATED_ERRORS))}
            for path, name in copies.items():
                path.write_bytes(without_buyer_reference((SAMPLES / name).read_bytes()))
            runs = run_kosit_many(copies)
            cls.copies = {name: path.read_bytes() for path, name in copies.items()}
        cls.runs = {}
        for path, run in runs.items():
            assert isinstance(run, KositRun), run
            cls.runs[copies[path]] = run

    def test_committed_file_is_what_the_pinned_image_gives(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            name = subprocess.run(
                ["docker", "create", IMAGE], check=True, capture_output=True, text=True
            ).stdout.strip()
            try:
                subprocess.run(["docker", "cp", f"{name}:/opt/kosit/config", tmp], check=True, capture_output=True)
            finally:
                subprocess.run(["docker", "rm", name], capture_output=True)
            fresh = tolerated_rules.dumps(tolerated_rules.build(Path(tmp) / "config"))
        self.assertEqual(fresh, DATA_FILE.read_text(encoding="utf-8"))

    def test_rejected_copy_keeps_the_inherited_errors_tolerated(self) -> None:
        self.assertEqual(sorted(self.runs), sorted(TOLERATED_ERRORS))
        for name, run in self.runs.items():
            with self.subTest(name):
                r = run.report
                self.assertEqual((r.scenario, r.assessment, r.outcome), (SAMPLE_SCENARIOS[name], "reject", "invalid"))
                expected = {rule: True for rule in TOLERATED_ERRORS[name]} | {"BR-DE-15": False}
                self.assertEqual(errors(r), expected)

    def test_headline_names_only_the_error_the_sender_can_fix(self) -> None:
        for name, run in self.runs.items():
            with self.subTest(name):

                def recorded(_xml: bytes, run: KositRun = run) -> KositRun:
                    return run

                body = check_file(
                    Path(name).name, self.copies[name], checked_on=date(2026, 12, 8), validate=recorded
                ).body
                self.assertEqual(body["validation"]["invalid_reason"], "other_rule_error_only")
                self.assertEqual(body["summary"]["code"], "other_rule_error_only")
                errors = [f["rule_id"] for f in body["findings"] if f["severity"] == "error" and not f["tolerated"]]
                self.assertEqual(errors, ["BR-DE-15"])


if __name__ == "__main__":
    unittest.main()
