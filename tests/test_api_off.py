"""The app works with the API off: every test file gives a complete, schema-valid result without a key.

Phase 2 is done only when this holds. No ANTHROPIC_API_KEY means nothing leaves NoCap, and the user
still gets the whole result: KoSIT's verdict, the headline, every finding with KoSIT's own message,
and for each error the explanation `unavailable` (the UI then shows kosit_message).

1. Offline: without a key, explainer_from_env gives ApiOff, and a whole check in a fresh Python
   process never imports the anthropic SDK.
2. With Docker and the ZUGFeRD files: every upload NoCap has test files for goes through check_file
   with the explainer from an empty environment: the 86 KoSIT XRechnung samples, all 116 PDFs of the
   pinned ZUGFeRD set (invoices, MINIMUM / BASIC-WL, FeRD's report and attachment PDFs) and every
   file in data/broken (XML, and the broken ZUGFeRD PDFs built from some of them). KoSIT's reports
   come from the same container runs tests/test_prompt_official.py and tests/test_broken.py use
   (one run each per process). Each result must validate against the contract's CheckResult and be
   complete; the totals are pinned so a change in what KoSIT or the detection says shows here.
3. End to end, exactly what a user runs: `python -m nocap.result FILE` as its own process, no key in
   its environment, real KoSIT in Docker, on one red invoice (business-rule errors) and one green.
   Exit 0, the whole result on stdout, the one API-off line on stderr and nothing else there.
4. Written explanations (nocap.written), real KoSIT: the same broken file twice. As shipped
   (`checked` empty), its error is `unavailable`, which is what every user sees today. With its box
   ticked the way Sreya would tick it (a copy of docs/EVAL_REVIEW.md, then nocap.review_sheet into
   a copy of references.json), the same error gets the written explanation, `source: reference`,
   and nothing else in the result changes.
5. Templates (P2-89, P2-93), real KoSIT: the 5 broken files with schema/XML errors. As shipped every
   error is `unavailable`; with the 6 template boxes ticked (same copies as in 4), each error gets its
   template filled in from KoSIT's real masked message, and nothing else in the result changes.
"""

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from unittest import mock

from ci import slow
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from test_broken import broken_reports, docker_available  # noqa: E402
from test_example_sources import SOURCES as KOSIT_SOURCES  # noqa: E402
from test_openapi import load_spec, validator_for  # noqa: E402
from test_prompt_official import XRECHNUNG, official_invoices, official_reports  # noqa: E402
from test_zugferd_samples import fetch  # noqa: E402

from nocap import review_sheet  # noqa: E402
from nocap.evaluation import REFERENCES, load_references  # noqa: E402
from nocap.explanation import Explanation  # noqa: E402
from nocap.kosit import KositRun, parse_report  # noqa: E402
from nocap.prompt import prompt_input  # noqa: E402
from nocap.result import (  # noqa: E402
    API_OFF,
    ApiOff,
    Checked,
    Explainer,
    check_file,
    explainer_from_env,
    main,
    result_document,
)
from nocap.written import TEMPLATES, Written, load_checked, load_templates  # noqa: E402

UNAVAILABLE = Explanation.unavailable().model_dump(mode="json")
BROKEN = ROOT / "data" / "broken"
DAY = date(2026, 12, 1)
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
ID = "e5f6a7b8-c9d0-4e1f-8a2b-3c4d5e6f7a04"


class NoKeyTest(unittest.TestCase):
    def test_no_key_means_api_off(self) -> None:
        for env in ({}, {"ANTHROPIC_API_KEY": ""}, {"ANTHROPIC_API_KEY": "  ", "NOCAP_MODEL": "claude-opus-5-5"}):
            with self.subTest(env=env):
                self.assertIsInstance(explainer_from_env(env), ApiOff)

    def test_a_check_without_a_key_never_loads_the_sdk(self) -> None:
        # A fresh process: other tests in this run may have imported anthropic already.
        script = (
            "import sys\n"
            "from datetime import date\n"
            "from nocap.kosit import KositRun, parse_report\n"
            "from nocap.result import check_file, explainer_from_env\n"
            "raw = open(sys.argv[2], 'rb').read()\n"
            "checked = check_file('f.xml', open(sys.argv[1], 'rb').read(), checked_on=date(2026, 12, 1),\n"
            "    validate=lambda xml: KositRun(parse_report(raw), raw, b''), explainer=explainer_from_env({}))\n"
            "assert checked.body['findings'], 'expected findings to explain'\n"
            "print('anthropic' in sys.modules)\n"
        )
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        env["PYTHONPATH"] = str(ROOT / "backend")
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                script,
                str(BROKEN / "cii-no-seller-vat-id.xml"),
                str(ROOT / "tests" / "fixtures" / "kosit-reports" / "cii-no-seller-vat-id-report.xml"),
            ],
            capture_output=True,
            text=True,
            env=env,
            timeout=120,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "False")


def uploads() -> list[tuple[str, Path]]:
    """(kind, path) for every file we check: XRechnung XML, ZUGFeRD PDF, broken XML and PDF."""
    files = [("xrechnung", p) for p in sorted(XRECHNUNG.rglob("*.xml"))]
    files += [("zugferd", p) for p in sorted(fetch.FILES.rglob("*.pdf"))]
    files += [("broken", p) for p in sorted([*BROKEN.glob("*.xml"), *BROKEN.glob("*.pdf")])]
    return files


def reports_by_xml() -> dict[str, bytes]:
    """sha256 of the XML KoSIT got → its report, from the shared container runs."""
    reports = official_reports()
    by_hash = {hashlib.sha256(xml).hexdigest(): reports[name] for name, (_, xml) in official_invoices().items()}
    for case_id, raw in broken_reports().items():
        by_hash[hashlib.sha256((BROKEN / f"{case_id}.xml").read_bytes()).hexdigest()] = raw
    return by_hash


@slow
class EveryFileWithoutTheApiTest(unittest.TestCase):
    schema: Draft202012Validator
    reports: dict[str, bytes]
    documents: dict[str, tuple[str, dict[str, Any]]]

    @classmethod
    def setUpClass(cls) -> None:
        missing = fetch.problems()
        if missing or not docker_available():
            message = "needs Docker and `python data/samples/zugferd/fetch.py`: " + "; ".join(missing or ["no Docker"])
            if os.environ.get("NOCAP_REQUIRE_SAMPLES") == "1":
                raise AssertionError(message)
            raise unittest.SkipTest(message)
        cls.schema = validator_for(load_spec(), "/components/schemas/CheckResult")
        cls.reports = reports_by_xml()
        cls.documents = {}
        for kind, path in uploads():
            checked = check_file(
                path.name, path.read_bytes(), checked_on=DAY, validate=cls.recorded, explainer=explainer_from_env({})
            )
            cls.documents[str(path.relative_to(ROOT))] = (kind, result_document(ID, NOW, NOW, NOW, checked))

    @classmethod
    def recorded(cls, xml: bytes) -> KositRun:
        raw = cls.reports.get(hashlib.sha256(xml).hexdigest())
        if raw is None:
            raise AssertionError("no KoSIT report for this XML: it was not in the shared container runs")
        return KositRun(parse_report(raw), raw, b"")

    def test_every_result_is_complete(self) -> None:
        for name, (_, doc) in self.documents.items():
            with self.subTest(name):
                self.schema.validate(doc)
                validation, summary = doc["validation"], doc["summary"]
                expected = "profile_not_covered" if validation["outcome"] == "not_covered" else None
                self.assertEqual(summary["code"], expected or validation["invalid_reason"] or validation["outcome"])
                for lang in ("de", "en"):
                    self.assertTrue(summary[lang]["headline"].strip())
                asked = validation["assessment"] is not None
                self.assertEqual(doc["links"]["report_xml"] is not None, asked)
                severities = Counter(f["severity"] for f in doc["findings"])
                self.assertEqual(validation["counts"], {s: severities[s] for s in ("error", "warning", "information")})
                for f in doc["findings"]:
                    self.assertTrue(f["kosit_message"].strip(), f["id"])
                    self.assertEqual(f["explanation"], UNAVAILABLE if f["severity"] == "error" else None)

    def test_totals(self) -> None:
        kinds = Counter(kind for kind, _ in self.documents.values())
        self.assertEqual(kinds, {"xrechnung": 86, "zugferd": 116, "broken": 64})
        codes = Counter(doc["summary"]["code"] for _, doc in self.documents.values())
        errors = sum(f["severity"] == "error" for _, doc in self.documents.values() for f in doc["findings"])
        self.assertEqual(
            codes,
            {
                "valid": 100,
                "valid_with_notes": 11,
                "format_error": 5,
                "vat_relevant_rule_error": 13,
                "unclassified_rule_error": 43,
                "other_rule_error_only": 2,
                "unknown_document_type": 1,  # not-an-invoice.xml
                # 28 ZUGFeRD BASIC + EXTENDED: no XRechnung scenario for them, so KoSIT is not asked.
                "profile_not_covered": 28,
                # 53 FeRD validation-report PDFs + 6 attachment PDFs (plain PDFs, no invoice XML).
                "no_embedded_xml": 59,
                "profile_not_allowed": 4,
            },
        )
        self.assertEqual(errors, 89)  # every one of them `unavailable` (test above)


@slow
class RealEntryPointTest(unittest.TestCase):
    """The Phase 2 done-when "the app works with the API off", run the way a user runs it."""

    def run_check(self, path: Path) -> tuple[dict[str, Any], str]:
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        proc = subprocess.run(
            [sys.executable, "-m", "nocap.result", str(path), "--day", DAY.isoformat()],
            cwd=ROOT / "backend",
            capture_output=True,
            env=env,
            timeout=300,
        )
        stderr = proc.stderr.decode("utf-8", "replace")
        self.assertEqual(proc.returncode, 0, stderr)
        return json.loads(proc.stdout.decode("utf-8")), stderr

    def test_python_m_nocap_result_without_a_key(self) -> None:
        if not docker_available():
            message = "needs Docker: the real entry point runs KoSIT in its container"
            if os.environ.get("NOCAP_REQUIRE_SAMPLES") == "1":
                raise AssertionError(message)
            self.skipTest(message)
        schema = validator_for(load_spec(), "/components/schemas/CheckResult")
        cases = {
            "result-invalid-vat-relevant.json": ("invalid", "vat_relevant_rule_error"),
            "result-valid.json": ("valid", None),
        }
        for example, (outcome, reason) in cases.items():
            path, report = KOSIT_SOURCES[example]
            with self.subTest(path.name):
                body, stderr = self.run_check(path)
                self.assertNotIn("Traceback", stderr)
                self.assertEqual(stderr.splitlines(), [API_OFF])
                validation = body["validation"]
                self.assertEqual((validation["outcome"], validation["invalid_reason"]), (outcome, reason))
                severities = Counter(f["severity"] for f in body["findings"])
                self.assertEqual(validation["counts"], {s: severities[s] for s in ("error", "warning", "information")})
                self.assertEqual(severities["error"] > 0, outcome == "invalid")
                for f in body["findings"]:
                    self.assertTrue(f["kosit_message"].strip(), f["id"])
                    self.assertEqual(f["explanation"], UNAVAILABLE if f["severity"] == "error" else None)
                # The live KoSIT run says what the recorded report every other test uses says.
                raw = (ROOT / "tests" / "fixtures" / "kosit-reports" / report).read_bytes()

                def from_recording(xml: bytes, raw: bytes = raw) -> KositRun:
                    return KositRun(parse_report(raw), raw, b"")

                recorded = check_file(
                    path.name,
                    path.read_bytes(),
                    checked_on=DAY,
                    validate=from_recording,
                    explainer=explainer_from_env({}),
                )
                self.assertEqual(body, json.loads(json.dumps(recorded.body)))
                schema.validate(result_document(ID, NOW, NOW, NOW, recorded))


@slow
class WrittenExplanationTest(unittest.TestCase):
    """API off, real KoSIT, one broken file: `unavailable` as shipped, the written explanation once ticked.

    The shipped run is the user's own command as its own process. The ticked run calls the same
    nocap.result.main in-process, because the only way to tick is to change references.json, and a
    test must not change the committed file: here explainer_from_env reads a ticked copy instead.
    """

    FILE = BROKEN / "ubl-no-seller-city.xml"  # one error, BR-DE-3 (also the red file in docs/DEMO.md)
    RULE = "BR-DE-3"

    def setUp(self) -> None:
        if not docker_available():
            message = "needs Docker: both runs ask the real KoSIT in its container"
            if os.environ.get("NOCAP_REQUIRE_SAMPLES") == "1":
                raise AssertionError(message)
            self.skipTest(message)

    def error(self, body: dict[str, Any]) -> dict[str, Any]:
        errors: list[dict[str, Any]] = [f for f in body["findings"] if f["severity"] == "error"]
        self.assertEqual([f["rule_id"] for f in errors], [self.RULE])
        return errors[0]

    def ticked_copy(self, folder: Path) -> Path:
        """references.json as nocap.review_sheet writes it after Sreya ticks only the BR-DE-3 box."""
        sheet, references = folder / "EVAL_REVIEW.md", folder / "references.json"
        shutil.copyfile(REFERENCES, references)
        text = (ROOT / "docs" / "EVAL_REVIEW.md").read_text(encoding="utf-8")
        box = f"## {self.RULE}\n\n{review_sheet.BOX}\n"
        self.assertEqual(text.count(box), 1, "the BR-DE-3 box is not unticked in docs/EVAL_REVIEW.md")
        sheet.write_text(text.replace(box, box.replace(review_sheet.BOX, review_sheet.TICKED)), "utf-8", newline="\n")
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(review_sheet.main([str(sheet)], references=references), 0)
        self.assertIn(f"checked = {self.RULE}", printed.getvalue())
        return references

    def test_unavailable_as_shipped_written_explanation_once_ticked(self) -> None:
        committed = {p: p.read_bytes() for p in (REFERENCES, ROOT / "docs" / "EVAL_REVIEW.md")}
        # As shipped: nothing is ticked, so every user sees KoSIT's message for this error.
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        proc = subprocess.run(
            [sys.executable, "-m", "nocap.result", str(self.FILE), "--day", DAY.isoformat()],
            cwd=ROOT / "backend",
            capture_output=True,
            env=env,
            timeout=300,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        self.assertEqual(proc.stderr.decode("utf-8").splitlines(), [API_OFF])
        shipped = json.loads(proc.stdout.decode("utf-8"))
        self.assertEqual(self.error(shipped)["explanation"], UNAVAILABLE)

        # Ticked: the same check, with explainer_from_env reading the ticked copy.
        with tempfile.TemporaryDirectory() as tmp:
            references = self.ticked_copy(Path(tmp))
            reference = next(c for c in load_references(references) if c.id == self.RULE).reference
            from_copy = Written.from_file(references)
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(Written, "from_file", lambda: from_copy):
                code = main([str(self.FILE), "--day", DAY.isoformat()], {}, out=out, err=err)
        self.assertEqual(code, 0, err.getvalue())
        self.assertEqual(err.getvalue().splitlines(), [API_OFF])
        ticked = json.loads(out.getvalue())
        explanation = self.error(ticked)["explanation"]
        self.assertEqual(explanation, reference.ready(source="reference").model_dump(mode="json"))
        self.assertEqual((explanation["status"], explanation["source"]), ("ready", "reference"))
        # The result with a written explanation is valid against the contract (KoSIT was asked).
        raw = (ROOT / "tests" / "fixtures" / "kosit-reports" / "ubl-no-seller-city-report.xml").read_bytes()
        asked = KositRun(parse_report(raw), raw, b"")
        validator_for(load_spec(), "/components/schemas/CheckResult").validate(
            result_document(ID, NOW, NOW, NOW, Checked(ticked, asked))
        )
        # Only that explanation differs: KoSIT's verdict, the summary and every message stay the same.
        self.error(ticked)["explanation"] = UNAVAILABLE
        self.assertEqual(ticked, shipped)
        self.assertEqual({p: p.read_bytes() for p in committed}, committed)


class TemplateExplanationTest(unittest.TestCase):
    """API off, real KoSIT: the 5 broken files whose errors are schema/XML codes, before and after
    the 6 template boxes are ticked. KoSIT's reports come from the shared broken-file run."""

    FILES = {
        "ubl-no-invoice-number": ["cvc-complex-type.2.4.a"],
        "ubl-german-date-format": ["cvc-datatype-valid.1.2.1", "cvc-complex-type.2.2"],  # KoSIT's order
        "ubl-truncated": ["generic-error"],
        "ubl-no-payable-amount": ["cvc-complex-type.2.4.b"],
        "ubl-amount-without-currency": ["cvc-complex-type.4"],
    }

    reports: dict[str, bytes]

    @classmethod
    def setUpClass(cls) -> None:
        if not docker_available():
            message = "needs Docker: the reports come from the real KoSIT in its container"
            if os.environ.get("NOCAP_REQUIRE_SAMPLES") == "1":
                raise AssertionError(message)
            raise unittest.SkipTest(message)
        cls.reports = broken_reports()

    def check(self, name: str, explainer: Explainer) -> dict[str, Any]:
        raw = self.reports[name]
        checked = check_file(
            f"{name}.xml",
            (BROKEN / f"{name}.xml").read_bytes(),
            checked_on=DAY,
            validate=lambda _: KositRun(parse_report(raw), raw, b""),
            explainer=explainer,
        )
        return result_document(ID, NOW, NOW, NOW, checked)

    def ticked_copy(self, folder: Path) -> Path:
        """references.json as nocap.review_sheet writes it after Sreya ticks only the 6 template boxes."""
        sheet, references = folder / "EVAL_REVIEW.md", folder / "references.json"
        shutil.copyfile(REFERENCES, references)
        text = (ROOT / "docs" / "EVAL_REVIEW.md").read_text(encoding="utf-8")
        for template in load_templates():
            box = f"## {template.id}\n\n{review_sheet.BOX}\n"
            self.assertEqual(text.count(box), 1, f"the {template.id} box is not unticked in docs/EVAL_REVIEW.md")
            text = text.replace(box, box.replace(review_sheet.BOX, review_sheet.TICKED))
        sheet.write_text(text, "utf-8", newline="\n")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(review_sheet.main([str(sheet)], references=references), 0)
        return references

    def test_unavailable_as_shipped_filled_template_once_ticked(self) -> None:
        committed = {p: p.read_bytes() for p in (REFERENCES, TEMPLATES, ROOT / "docs" / "EVAL_REVIEW.md")}
        templates = {t.rule_id: t for t in load_templates()}
        schema = validator_for(load_spec(), "/components/schemas/CheckResult")
        with tempfile.TemporaryDirectory() as tmp:
            references = self.ticked_copy(Path(tmp))
            self.assertEqual(load_checked(references), {t.id for t in templates.values()})
            ticked_explainer = ApiOff(Written.from_file(references))
            for name, rules in self.FILES.items():
                with self.subTest(name):
                    with redirect_stderr(io.StringIO()):
                        shipped = self.check(name, explainer_from_env({}))
                    ticked = self.check(name, ticked_explainer)
                    errors = [f for f in ticked["findings"] if f["severity"] == "error"]
                    self.assertEqual([f["rule_id"] for f in errors], rules)
                    self.assertEqual(ticked["summary"]["code"], "format_error")
                    schema.validate(ticked)
                    for f in errors:
                        template = templates[f["rule_id"]]
                        finding = next(x for x in parse_report(self.reports[name]).findings if x.id == f["id"])
                        # KoSIT's real message today, masked, is the template's example message.
                        self.assertEqual(prompt_input(finding).kosit_message, template.example_message)
                        expected = template.filled(template.example_message)
                        assert expected is not None
                        self.assertEqual(f["explanation"], expected.ready(source="reference").model_dump(mode="json"))
                        f["explanation"] = UNAVAILABLE
                    # As shipped every error is `unavailable`; apart from that the results are equal.
                    self.assertEqual(ticked, shipped)
        self.assertEqual({p: p.read_bytes() for p in committed}, committed)


if __name__ == "__main__":
    unittest.main()
