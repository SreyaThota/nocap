"""The result builder (backend/nocap/result.py): real files in, the contract's CheckResult out.

1. With the API off, every result example in contracts/examples is exactly what check_file() +
   result_document() build from its real file (KoSIT's recorded report stands in for the
   validator), except that every explanation is `unavailable`. Each one validates against the schema.
2. Files decided before KoSIT never reach the validator, including all 28 official ZUGFeRD BASIC and
   EXTENDED PDFs (outcome not_covered, Proposal 7).
3. Explanations: only errors get one; a failing explainer gives `unavailable`, not a failed check;
   a ready explanation is shown as is; and no explanation changes the verdict.
3b. Sanity hints: built on the day of the check, never change the colour, never for a file that
   KoSIT was not asked about.
4. With Docker: every broken file through the real validator gives a valid CheckResult, and one
   official invoice runs end to end through the real validator (no stand-in).
"""

import json
import os
import sys
import unittest
from collections import Counter
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    from jsonschema import Draft202012Validator  # type: ignore[import-untyped]  # types-jsonschema not locked
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the dev dependencies (make venv): {exc}") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from test_broken import broken_reports, docker_available  # noqa: E402
from test_example_sources import REPORTS, checked_on  # noqa: E402
from test_example_sources import SOURCES as KOSIT_SOURCES  # noqa: E402
from test_openapi import EXAMPLES, load_spec, validator_for  # noqa: E402
from test_pre_kosit import SOURCES as PRE_KOSIT_SOURCES  # noqa: E402
from test_pre_kosit import ZUGFERD  # noqa: E402

from nocap.explanation import Explanation, ExplanationText  # noqa: E402
from nocap.formats import detect  # noqa: E402
from nocap.hints import PreviousCheck  # noqa: E402
from nocap.kosit import Finding, KositRun, parse_report  # noqa: E402
from nocap.result import ApiOff, Checked, Validate, check_file, result_document  # noqa: E402
from nocap.ubl import parse_ubl  # noqa: E402

UNAVAILABLE = Explanation.unavailable().model_dump(mode="json")
BROKEN = ROOT / "data" / "broken"
DAY = date(2026, 11, 29)
NOW = datetime(2026, 11, 29, 10, 21, 30, tzinfo=UTC)


def load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
    return data


def recorded(report_name: str) -> Validate:
    raw = (REPORTS / report_name).read_bytes()
    return lambda xml: KositRun(report=parse_report(raw), report_xml=raw, report_html=b"")


def never_called(xml: bytes) -> KositRun:
    raise AssertionError("KoSIT must not be asked for this file")


def document_like(example: dict[str, Any], checked: Checked) -> dict[str, Any]:
    """The builder's document with the example's id and timestamps (made up, there is no API yet)."""
    stamp = {k: datetime.fromisoformat(example[k]) for k in ("created_at", "completed_at", "delete_after")}
    return result_document(example["id"], checked=checked, **stamp)


def api_off(example: dict[str, Any]) -> dict[str, Any]:
    """The example as it must look with the API off: every explanation `unavailable`."""
    findings = [{**f, "explanation": f["explanation"] and UNAVAILABLE} for f in example["findings"]]
    return {**example, "findings": findings}


def present(path: Path, test: unittest.TestCase) -> bool:
    if path.exists():
        return True
    if os.environ.get("NOCAP_REQUIRE_SAMPLES") == "1":
        test.fail(f"{path.relative_to(ROOT)} missing (run data/samples/zugferd/fetch.py)")
    return False


class Ready:
    calls: list[str]

    def __init__(self) -> None:
        self.calls = []

    def explain(self, finding: Finding) -> Explanation:
        self.calls.append(finding.id)
        text = ExplanationText(what_is_wrong="w", why_it_matters="m", what_to_do="d")
        return Explanation(status="ready", who_should_fix_it="sender", de=text, en=text)


class Broken:
    def explain(self, finding: Finding) -> Explanation:
        raise TimeoutError("model did not answer")


class ExamplesTest(unittest.TestCase):
    schema: Draft202012Validator

    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = validator_for(load_spec(), "/components/schemas/CheckResult")

    def test_kosit_examples_are_built_from_their_files(self) -> None:
        for name, (path, report_name) in KOSIT_SOURCES.items():
            with self.subTest(name):
                example = load(name)
                day = checked_on(example["created_at"])
                checked = check_file(path.name, path.read_bytes(), checked_on=day, validate=recorded(report_name))
                document = document_like(example, checked)
                self.schema.validate(document)
                self.assertEqual(document, api_off(example))
                self.assertIsNotNone(checked.kosit)

    def test_pre_kosit_examples_never_ask_kosit(self) -> None:
        built = 0
        for name, path in PRE_KOSIT_SOURCES.items():
            if not present(path, self):
                continue
            with self.subTest(name):
                example = load(name)
                checked = check_file(path.name, path.read_bytes(), checked_on=DAY, validate=never_called)
                document = document_like(example, checked)
                self.schema.validate(document)
                self.assertEqual(document, example)
                self.assertIsNone(checked.kosit)
                built += 1
        self.assertGreaterEqual(built, 2)  # the two fixtures in tests/fixtures/pre-kosit, always there

    def test_every_result_example_is_covered(self) -> None:
        self.assertEqual({p.name for p in EXAMPLES.glob("result-*.json")}, set(KOSIT_SOURCES) | set(PRE_KOSIT_SOURCES))


class ExplanationsTest(unittest.TestCase):
    PATH, REPORT = KOSIT_SOURCES["result-invalid-vat-relevant.json"]

    def checked(self, explainer: Any) -> Checked:
        return check_file(
            self.PATH.name, self.PATH.read_bytes(), checked_on=DAY, validate=recorded(self.REPORT), explainer=explainer
        )

    def check(self, explainer: Any) -> dict[str, Any]:
        return self.checked(explainer).body

    def test_api_off_is_the_default(self) -> None:
        self.assertEqual(self.check(None), self.check(ApiOff()))

    def test_only_errors_are_explained(self) -> None:
        ready = Ready()
        body = self.check(ready)
        errors = [f["id"] for f in body["findings"] if f["severity"] == "error"]
        self.assertEqual(ready.calls, errors)
        self.assertEqual(len(errors), 3)
        for f in body["findings"]:
            self.assertEqual(f["explanation"] is None, f["severity"] != "error")

    def test_failing_explainer_gives_unavailable_not_a_failed_check(self) -> None:
        body = self.check(Broken())
        self.assertEqual(body, self.check(ApiOff()))

    def test_ready_explanations_are_shown_and_never_change_the_verdict(self) -> None:
        off, ready = self.check(ApiOff()), self.check(Ready())
        self.assertEqual({f["explanation"]["status"] for f in ready["findings"] if f["explanation"]}, {"ready"})

        def strip(body: dict[str, Any]) -> dict[str, Any]:
            return {**body, "findings": [{**f, "explanation": None} for f in body["findings"]]}

        self.assertEqual(strip(ready), strip(off))
        example = load("result-invalid-vat-relevant.json")
        validator_for(load_spec(), "/components/schemas/CheckResult").validate(
            document_like(example, self.checked(Ready()))
        )


class TimestampTest(unittest.TestCase):
    def test_utc_with_z(self) -> None:
        berlin = timezone(timedelta(hours=1))
        moment = datetime(2026, 11, 29, 22, 30, 5, 123456, tzinfo=berlin)
        doc = result_document(
            "d4e5f6a7-b8c9-4d0e-9f1a-2b3c4d5e6f93", moment, moment, moment + timedelta(days=1), Checked({}, None)
        )
        self.assertEqual(doc["created_at"], "2026-11-29T21:30:05Z")
        self.assertEqual(doc["delete_after"], "2026-11-30T21:30:05Z")
        self.assertIsNone(doc["links"]["report_xml"])

    def test_naive_time_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            result_document(
                "x", datetime(2026, 1, 1), datetime(2026, 1, 1, tzinfo=UTC), datetime.now(UTC), Checked({}, None)
            )


class HintsTest(unittest.TestCase):
    PATH, REPORT = KOSIT_SOURCES["result-valid-with-hints.json"]

    def check(self, day: date, previous: list[PreviousCheck] | None = None) -> dict[str, Any]:
        data = self.PATH.read_bytes()
        return check_file(
            self.PATH.name, data, checked_on=day, previous=previous or [], validate=recorded(self.REPORT)
        ).body

    def test_the_day_of_the_check_decides_and_the_colour_stays(self) -> None:
        # 01.07a: due 2016-08-14, KoSIT accepts with no findings.
        on_time = self.check(date(2016, 8, 14))
        late = self.check(date(2016, 8, 15))
        self.assertEqual(on_time["hints"], [])
        self.assertEqual([h["code"] for h in late["hints"]], ["payment_overdue"])
        self.assertEqual(on_time["validation"], late["validation"])
        self.assertEqual(late["validation"]["outcome"], "valid")

    def test_history_is_passed_through(self) -> None:
        invoice = parse_ubl(self.PATH.read_bytes())
        body = self.check(date(2016, 8, 1), previous=[PreviousCheck("earlier-check", invoice)])
        self.assertEqual(
            body["hints"],
            [
                {
                    "code": "possible_duplicate",
                    "business_terms": ["BT-1", "BG-4"],
                    "values": {"number": "R1234567", "previous_check_id": "earlier-check"},
                }
            ],
        )

    def test_no_hints_without_a_kosit_check(self) -> None:
        # The MINIMUM PDF has a readable invoice, but it is not an e-invoice: no hints for it.
        name = "result-profile-not-allowed.json"
        path = PRE_KOSIT_SOURCES[name]
        if not present(path, self):
            self.skipTest("ZUGFeRD samples not downloaded (python data/samples/zugferd/fetch.py)")
        body = check_file(path.name, path.read_bytes(), checked_on=date(2099, 1, 1), validate=never_called).body
        self.assertIsNotNone(body["invoice"])
        self.assertEqual(body["hints"], [])


# The MINIMUM and BASIC-WL PDFs downloaded by data/samples/zugferd/fetch.py (no FeRD folder for them).
BARE_NOT_ALLOWED = sorted((ZUGFERD / "corpus").rglob("*.pdf"))


class NotCoveredTest(unittest.TestCase):
    """Proposal 7: every official BASIC and EXTENDED PDF is decided before KoSIT, as not_covered."""

    def test_all_28_basic_and_extended_samples(self) -> None:
        ferd = ZUGFERD / "ferd-2.5.2"
        if not present(ferd, self):
            self.skipTest("ZUGFeRD samples not downloaded (python data/samples/zugferd/fetch.py)")
        schema = validator_for(load_spec(), "/components/schemas/CheckResult")
        profiles: Counter[str] = Counter()
        for path in sorted(ferd.rglob("*.pdf")):
            data = path.read_bytes()
            profile = detect(data).profile
            if profile not in ("BASIC", "EXTENDED"):
                continue
            with self.subTest(path.name):
                # 2099: a due-date hint would fire if hints were built; they must not be.
                checked = check_file(path.name, data, checked_on=date(2099, 1, 1), validate=never_called)
                self.assertIsNone(checked.kosit)
                document = result_document("5e1f7a2c-3b4d-4e6f-8a9b-0c1d2e3f4a51", NOW, NOW, NOW, checked)
                schema.validate(document)
                v = document["validation"]
                self.assertEqual((v["assessment"], v["outcome"], v["invalid_reason"]), (None, "not_covered", None))
                self.assertEqual(document["summary"]["code"], "profile_not_covered")
                self.assertEqual((document["findings"], document["hints"]), ([], []))
                self.assertIsNotNone(document["invoice"])  # the XML is read, never the picture
                profiles[profile] += 1
        self.assertEqual(profiles, {"BASIC": 3, "EXTENDED": 25})

    def test_the_same_xml_uploaded_bare(self) -> None:
        # Proposal 7 (b): the embedded XML on its own is decided the same way as its PDF, never sent to
        # KoSIT (which would answer "no scenario matched", i.e. red unknown_document_type).
        ferd = ZUGFERD / "ferd-2.5.2"
        if not present(ferd, self) or not present(ZUGFERD / "corpus", self):
            self.skipTest("ZUGFeRD samples not downloaded (python data/samples/zugferd/fetch.py)")
        schema = validator_for(load_spec(), "/components/schemas/CheckResult")
        seen: Counter[tuple[str | None, str]] = Counter()
        for path in sorted(ferd.rglob("*_fx.pdf")) + BARE_NOT_ALLOWED:
            xml = detect(path.read_bytes()).xml
            assert xml is not None
            profile = detect(xml).profile
            if profile not in ("MINIMUM", "BASIC-WL", "BASIC", "EXTENDED"):
                continue
            with self.subTest(path.name):
                checked = check_file("factur-x.xml", xml, checked_on=date(2099, 1, 1), validate=never_called)
                self.assertIsNone(checked.kosit)
                document = result_document("5e1f7a2c-3b4d-4e6f-8a9b-0c1d2e3f4a51", NOW, NOW, NOW, checked)
                schema.validate(document)
                self.assertEqual(document["format"]["container"], "xml")
                self.assertEqual(document["format"]["profile"], profile)
                self.assertIsNotNone(document["invoice"])
                self.assertEqual((document["findings"], document["hints"]), ([], []))
                seen[(document["validation"]["invalid_reason"], document["summary"]["code"])] += 1
        self.assertEqual(
            seen,
            {
                (None, "profile_not_covered"): 28,
                ("profile_not_allowed", "profile_not_allowed"): 4,  # 2 MINIMUM + 2 BASIC-WL
            },
        )


@unittest.skipUnless(docker_available(), "Docker is not available")
class RealValidatorTest(unittest.TestCase):
    ID = "d4e5f6a7-b8c9-4d0e-9f1a-2b3c4d5e6f93"
    NOW = datetime(2026, 11, 29, 21, 0, tzinfo=UTC)
    schema: Draft202012Validator

    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = validator_for(load_spec(), "/components/schemas/CheckResult")

    def test_every_broken_file(self) -> None:
        for case_id, raw in broken_reports().items():
            with self.subTest(case_id):
                path = BROKEN / f"{case_id}.xml"
                validate = lambda xml, raw=raw: KositRun(parse_report(raw), raw, b"")  # noqa: E731
                document = result_document(
                    self.ID,
                    self.NOW,
                    self.NOW,
                    self.NOW,
                    check_file(path.name, path.read_bytes(), checked_on=DAY, validate=validate),
                )
                self.schema.validate(document)
                self.assertEqual(document["validation"]["outcome"], "invalid")
                for f in document["findings"]:
                    self.assertEqual(f["explanation"], UNAVAILABLE if f["severity"] == "error" else None)

    def test_end_to_end_with_the_real_validator(self) -> None:
        path, _ = KOSIT_SOURCES["result-valid.json"]
        example = load("result-valid.json")
        day = checked_on(example["created_at"])
        checked = check_file(path.name, path.read_bytes(), checked_on=day)  # default validate: Docker + pinned image
        self.assertEqual(document_like(example, checked), api_off(example))
        self.assertTrue(checked.kosit and checked.kosit.report_html)


if __name__ == "__main__":
    unittest.main()
