"""The explanation eval (backend/nocap/evaluation.py, data/eval/references.json). No real API call.

1. The test set is real: every case's input is exactly what nocap.prompt builds from KoSIT's report
   for its source files (offline for the recorded reports; Docker for all broken files and the
   official samples with tolerated errors). No case is missing, none is invented.
2. The references are honest: each one passes the production guards and its own checks (the
   self-check is 49/49), stays within the input (no value from an invoice), carries the hand-check
   TODO, and every German text is marked for review.
3. The checks catch what they claim: a wrong who_should_fix_it, a missing subject word, a verdict, a
   missing language, no answer, a recording for an old prompt, answers for unknown cases.
4. Recording uses production's request and keeps the raw first answer, with tokens and cost; it
   needs a key and never runs without one. A crash loses no paid answer: after a crash at any case,
   --resume sends exactly the rest and the file equals an uninterrupted run; nothing is overwritten.
5. The preview is exactly what recording sends, needs no key, sends nothing, and the excerpt in
   docs/REQUEST_PREVIEW.md is what the code gives today.
6. The cost bound in docs/EVAL.md follows from the code's constants and really is above any
   recording the fake client can produce.
7. The summary after `record` comes from the logged calls only: outcomes, USD (an answer without a
   price is counted apart, not guessed), cache tokens, and "not seen" when every cache count is 0.
"""

import io
import json
import sys
import unittest
from collections.abc import Mapping, Sequence
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import date
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import anthropic  # noqa: E402
import httpx2  # noqa: E402
from anthropic.types import Message  # noqa: E402
from test_broken import broken_reports, docker_available  # noqa: E402
from test_claude import FakeMessages, message  # noqa: E402
from test_prompt import invoice_values  # noqa: E402
from test_samples import TOLERATED_ERRORS  # noqa: E402

from nocap import evaluation  # noqa: E402
from nocap.claude import DEFAULT_MODEL, MAX_RETRIES, MAX_TOKENS, request_body  # noqa: E402
from nocap.costs import FRAMING_TOKENS, PRICE_SOURCE, PRICES, PRICES_READ_ON, prompt_token_bound  # noqa: E402  # noqa: E402
from nocap.evaluation import (  # noqa: E402
    CHECKS,
    EXCERPT_CASES,
    REFERENCES,
    EvalError,
    SpendLimit,
    case_cost_bound,
    load_recording,
    load_references,
    main,
    preview,
    preview_excerpt,
    record,
    record_summary,
    recording_cost_bound,
    report,
    score,
    score_case,
    self_check,
)
from nocap.explanation import ExplanationDraft  # noqa: E402
from nocap.guards import GUARDS_VERSION  # noqa: E402
from nocap.kosit import KositRun, parse_report, run_kosit_many  # noqa: E402
from nocap.prompt import PROMPT_VERSION, PromptInput, prompt_input  # noqa: E402

CASES = load_references()
BY_ID = {case.id: case for case in CASES}
RAW = json.loads(REFERENCES.read_text(encoding="utf-8"))
REPORTS = ROOT / "tests" / "fixtures" / "kosit-reports"
SAMPLES = ROOT / "data" / "samples" / "xrechnung"
BROKEN = ROOT / "data" / "broken"
# Broken files whose error has no eval case: a case needs a reference Sreya can check. Each must give
# exactly this one error, so the list can't hide anything else (docs/EVAL.md "What the eval does not
# cover"). The two schema codes (P2-90) are explained by a template only (P2-93, nocap.written):
# tests/test_api_off.py pins KoSIT's real masked message for them as the template's example.
# Every business rule a broken file hits has a case (P2-91; BR-E-10 since P2-95, BR-AE-02 + BR-AE-04
# since P2-97, BR-O-02 since P2-101, BR-IC-02 since P2-104, BR-Z-05 since P2-108,
# BR-DEC-23 + UBL-DT-01 since P2-113).
NOT_IN_EVAL = {
    "ubl-no-payable-amount": "cvc-complex-type.2.4.b",
    "ubl-amount-without-currency": "cvc-complex-type.4",
}
# Broken files whose error is a rule that has a case, but not that case's input: KoSIT's CII rule
# text differs from the UBL one only in letter case (P2-98, BR-E-10: "VAT Breakdown" vs "VAT
# breakdown"). A written explanation needs the exact input, so this file gets none (nocap.written);
# a second case for the same rule id is a later decision, not made here.
OTHER_WORDING = {
    "cii-exempt-without-reason": "BR-E-10",
}


def inputs_from(sources: dict[str, bytes]) -> dict[PromptInput, set[str]]:
    """Every error's prompt input in these reports, with the source files it came from."""
    found: dict[PromptInput, set[str]] = {}
    for source, report_xml in sources.items():
        for finding in parse_report(report_xml).findings:
            if finding.severity == "error":
                found.setdefault(prompt_input(finding), set()).add(source)
    return found


def draft(case_id: str, **changes: object) -> ExplanationDraft:
    """The reference of a case, with some fields replaced (en.what_is_wrong → en__what_is_wrong)."""
    data = BY_ID[case_id].reference.model_dump()
    for key, value in changes.items():
        if "__" in key:
            lang, field = key.split("__")
            data[lang][field] = value
        else:
            data[key] = value
    return ExplanationDraft.model_validate(data)


def recording(responses: Mapping[str, object], prompt_version: str = PROMPT_VERSION) -> dict[str, object]:
    return {
        "model": "test-model",
        "prompt_version": prompt_version,
        "recorded_on": "2026-12-01",
        "responses": responses,
    }


class TestSetTest(unittest.TestCase):
    def test_one_case_per_distinct_input_with_unique_ids(self) -> None:
        self.assertEqual(len(CASES), 49)
        self.assertEqual(len(BY_ID), len(CASES))
        self.assertEqual(len({case.input for case in CASES}), len(CASES))
        self.assertEqual([c.id for c in CASES], sorted(c.id for c in CASES))

    def test_case_id_is_rule_id_and_tolerated_flag(self) -> None:
        for case in CASES:
            with self.subTest(case.id):
                suffix = "-tolerated" if case.input.tolerated else ""
                self.assertEqual(case.id, case.input.rule_id + suffix)

    def test_every_error_in_the_recorded_reports_is_a_case(self) -> None:
        recorded = {
            "ubl-no-buyer-reference": "ubl-no-buyer-reference-report.xml",
            "ubl-german-date-format": "ubl-german-date-format-report.xml",
            "cii-no-seller-vat-id": "cii-no-seller-vat-id-report.xml",
            "ubl-truncated": "ubl-truncated-report.xml",
            "extension/05.01a-INVOICE_ubl.xml": "05.01a-INVOICE_ubl-report.xml",
        }
        found = inputs_from({source: (REPORTS / name).read_bytes() for source, name in recorded.items()})
        self.assertEqual(len(found), 7)
        by_input = {case.input: case for case in CASES}
        for item, sources in found.items():
            with self.subTest(item.rule_id):
                self.assertIn(item, by_input, "KoSIT produces this input but no case has it")
                self.assertLessEqual(sources, set(by_input[item].sources))

    def test_sources_are_broken_files_or_samples_with_tolerated_errors(self) -> None:
        broken = {p.stem for p in BROKEN.glob("*.xml")} - set(NOT_IN_EVAL)
        for case in CASES:
            with self.subTest(case.id):
                allowed = set(TOLERATED_ERRORS) if case.input.tolerated else broken
                self.assertTrue(case.sources)
                self.assertLessEqual(set(case.sources), allowed)

    @unittest.skipUnless(docker_available(), "Docker is not available")
    def test_inputs_are_exactly_what_kosit_produces_now(self) -> None:
        sources = dict(broken_reports())
        left_out = {name: sources.pop(name) for name in NOT_IN_EVAL}
        for name, rule_id in NOT_IN_EVAL.items():
            with self.subTest(name):
                self.assertEqual([i.rule_id for i in inputs_from({name: left_out[name]})], [rule_id])
                self.assertNotIn(rule_id, {c.input.rule_id for c in CASES})
        for name, rule_id in OTHER_WORDING.items():
            with self.subTest(name):
                [item] = inputs_from({name: sources.pop(name)})
                [case] = [c for c in CASES if c.input.rule_id == rule_id]
                self.assertNotEqual(item, case.input)
                # Only the rule text differs, and only in letter case.
                self.assertEqual(replace(item, rule_texts=case.input.rule_texts), case.input)
                self.assertEqual([t.casefold() for t in item.rule_texts], [t.casefold() for t in case.input.rule_texts])
        # The official samples with tolerated errors (all well-formed) share one container.
        for path, run in run_kosit_many(SAMPLES / name for name in TOLERATED_ERRORS).items():
            assert isinstance(run, KositRun), run
            sources[path.relative_to(SAMPLES).as_posix()] = run.report_xml
        found = inputs_from(sources)
        self.assertEqual({c.input: set(c.sources) for c in CASES}, found)

    def test_files_not_in_the_eval_yet_are_real_broken_files(self) -> None:
        cases = json.loads((BROKEN / "cases.json").read_text(encoding="utf-8"))["cases"]
        expected = {c["id"]: c["expected"]["errors"] for c in cases}
        for name, rule_id in (NOT_IN_EVAL | OTHER_WORDING).items():
            with self.subTest(name):
                self.assertEqual(expected[name], [rule_id])


class ReferenceTest(unittest.TestCase):
    def test_self_check_passes_every_case(self) -> None:
        failed = {s.case_id: s.failed for s in self_check(CASES) if not s.passed}
        self.assertEqual(failed, {})

    def test_marked_as_not_yet_hand_checked(self) -> None:
        self.assertEqual(RAW["hand_checked_by"], "TODO(Sreya)")
        self.assertIn("TODO(de-review)", RAW["about"])

    # Free text in a broken file that is also an ordinary word every German explanation needs: the
    # payment means text (BT-82) of 01.21a CII, so of cii-reverse-charge-without-buyer-vat-id, is
    # "Rechnung" ("invoice"). Not invoice data; every other value still counts.
    ORDINARY_WORDS = {"Rechnung"}

    def test_no_invoice_value_in_any_reference(self) -> None:
        values = set().union(*(invoice_values(p) for p in BROKEN.glob("*.xml")))
        self.assertLessEqual(self.ORDINARY_WORDS, values)  # each exception really is in a file
        values -= self.ORDINARY_WORDS
        values |= {"DE 123456789", "04011000-12345-03", "26.08", "22.05", "336.99", "EURO", "04.04.2016"}
        for case in CASES:
            text = json.dumps(case.reference.model_dump(), ensure_ascii=False)
            with self.subTest(case.id):
                self.assertEqual([v for v in values if v in text], [])

    def test_every_must_mention_word_is_in_the_reference_what_is_wrong(self) -> None:
        # Each group lists accepted words; the reference itself uses one of them (checked by the
        # self-check). Here: no group is empty, and no word is so short it matches anything.
        for case in CASES:
            for lang in ("de", "en"):
                with self.subTest(case.id, lang=lang):
                    self.assertTrue(case.must_mention[lang])
                    for group in case.must_mention[lang]:
                        self.assertTrue(group)
                        self.assertTrue(all(len(word) >= 3 for word in group))

    def test_tolerated_cases_do_not_ask_for_a_corrected_invoice(self) -> None:
        # KoSIT recommends accepting these; the reference only asks the sender to fix future ones.
        for case in CASES:
            if case.input.tolerated:
                with self.subTest(case.id):
                    self.assertNotIn("corrected", case.reference.en.what_to_do)
                    self.assertNotIn("korrigierte", case.reference.de.what_to_do)


class ScoreTest(unittest.TestCase):
    def test_good_answer_passes(self) -> None:
        self.assertEqual(score_case(BY_ID["BR-DE-15"], draft("BR-DE-15")).failed, ())

    def test_no_answer_fails_every_check(self) -> None:
        result = score_case(BY_ID["BR-DE-15"], None)
        self.assertEqual(result.failed, ("answered",))
        self.assertEqual([result.passed_check(name) for name in CHECKS], [False] * 4)

    def test_wrong_who_is_caught(self) -> None:
        result = score_case(BY_ID["BR-DE-15"], draft("BR-DE-15", who_should_fix_it="sender"))
        self.assertEqual(result.failed, ("who:sender",))
        self.assertTrue(result.passed_check("guards"))

    def test_missing_subject_is_caught_per_language(self) -> None:
        result = score_case(BY_ID["BR-DE-3"], draft("BR-DE-3", en__what_is_wrong="A field is missing (BT-37)."))
        self.assertEqual(result.failed, ("grounded:en:city",))

    def test_subject_must_be_in_what_is_wrong_not_elsewhere(self) -> None:
        text = "Ein Pflichtfeld fehlt in der Rechnung (BT-37)."
        result = score_case(BY_ID["BR-DE-3"], draft("BR-DE-3", de__what_is_wrong=text))
        self.assertEqual(result.failed, ("grounded:de:Ort",))

    def test_guard_failures_are_reported_with_their_reason(self) -> None:
        verdict = "The buyer reference (BT-10) is missing, so this is not a valid invoice."
        result = score_case(BY_ID["BR-DE-15"], draft("BR-DE-15", en__what_is_wrong=verdict))
        self.assertEqual(result.failed, ("guards:verdict:en",))
        english = BY_ID["BR-DE-15"].reference.en.model_dump()
        result = score_case(BY_ID["BR-DE-15"], draft("BR-DE-15", de=english))
        self.assertIn("guards:language:de", result.failed)
        self.assertIn("guards:fixed_sentence:de", result.failed)

    def test_case_without_answer_counts_as_not_answered(self) -> None:
        scores = score(CASES, {"BR-DE-15": draft("BR-DE-15")})
        self.assertEqual(sum(s.passed for s in scores), 1)
        self.assertEqual(sum(s.failed == ("answered",) for s in scores), 48)

    def test_report_counts_each_check(self) -> None:
        scores = [
            score_case(BY_ID["BR-DE-15"], draft("BR-DE-15")),
            score_case(BY_ID["BR-DE-15"], draft("BR-DE-15", who_should_fix_it="sender")),
            score_case(BY_ID["BR-DE-3"], None),
        ]
        calls: list[dict[str, int | str | None]] = [
            {"ms": 900, "cost_usd": "0.0012"},
            {"ms": 1100, "cost_usd": "0.0013"},
            {"ms": 50, "cost_usd": None},
        ]
        text = report("t", scores, calls)
        self.assertIn("| answered (a draft that fits the schema came back) | 2/3 |", text)
        self.assertIn("| who_should_fix_it = reference | 1/3 |", text)
        self.assertIn("| **all four** | **1/3** |", text)
        self.assertIn("Pass rate: 1/3 (33.3%)", text)
        self.assertIn("Requests: 3, tokens in/out 0/0, cache read/write 0/0", text)
        self.assertIn("Cost: 0.002500 USD (1 without a price)", text)
        self.assertIn("Latency: median 900 ms, max 1100 ms", text)
        self.assertIn("FAKE/RECORDED — NOT A REAL-MODEL SCORE", text)
        self.assertIn("- BR-DE-15: who:sender", text)
        self.assertIn("- BR-DE-3: answered", text)


class RecordingFileTest(unittest.TestCase):
    def load(self, data: dict[str, object]) -> evaluation.Recording:
        with TemporaryDirectory() as tmp:
            path = Path(tmp, "rec.json")
            path.write_text(json.dumps(data), encoding="utf-8")
            return load_recording(path, CASES)

    def test_off_schema_draft_counts_as_not_answered(self) -> None:
        bad = BY_ID["BR-DE-15"].reference.model_dump()
        bad["en"]["what_is_wrong"] = "x" * 401
        rec = self.load(recording({"BR-DE-15": {"draft": bad, "call": None}, "BR-DE-3": {"draft": None}}))
        self.assertEqual(rec.drafts, {"BR-DE-15": None, "BR-DE-3": None})

    def test_answers_for_unknown_cases_are_refused(self) -> None:
        with self.assertRaises(EvalError):
            self.load(recording({"BR-XX-1": {"draft": None}}))

    def test_cli_skips_a_recording_for_another_prompt_and_scores_a_current_one(self) -> None:
        good = {c.id: {"draft": c.reference.model_dump(), "call": None} for c in CASES}
        with TemporaryDirectory() as tmp:
            old, new = Path(tmp, "old.json"), Path(tmp, "new.json")
            old.write_text(json.dumps(recording({}, prompt_version="explain-v0")), encoding="utf-8")
            new.write_text(json.dumps(recording(good)), encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main([str(old), str(new)]), 0)
        self.assertIn("Skipped: recorded for explain-v0", out.getvalue())
        self.assertIn("| **all four** | **49/49** |", out.getvalue())

    def test_cli_without_arguments_runs_the_self_check(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main([]), 0)
        self.assertIn("References scored as answers (self-check)", out.getvalue())
        self.assertIn("| **all four** | **49/49** |", out.getvalue())


class RecordTest(unittest.TestCase):
    def test_uses_production_request_and_keeps_the_raw_first_answer(self) -> None:
        cases = [BY_ID["BR-DE-15"], BY_ID["BR-DE-3"], BY_ID["BR-CO-14"], BY_ID["BR-DE-7"]]
        rejected = draft("BR-DE-3", en__what_is_wrong="The seller's city (BT-37) is missing, so it is not compliant.")
        request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
        fake = FakeMessages(
            message(json.dumps(cases[0].reference.model_dump())),
            message(json.dumps(rejected.model_dump())),
            message("{", stop_reason="max_tokens"),
            anthropic.APIConnectionError(request=request),
        )
        data = record(fake.create, "claude-haiku-5-5", cases, today=date(2026, 12, 1))
        self.assertEqual(fake.requests, [request_body(c.input, "claude-haiku-5-5") for c in cases])
        self.assertEqual((data["prompt_version"], data["recorded_on"]), (PROMPT_VERSION, "2026-12-01"))
        self.assertEqual(data["mode"], "fake")
        self.assertEqual(data["provenance"], "fake_transport")
        self.assertFalse(data["real_model_score"])
        self.assertEqual(data["guards_version"], GUARDS_VERSION)
        self.assertEqual(data["case_count"], len(cases))
        self.assertEqual(data["evaluation"]["checks"]["answered"], {"passed": 2, "total": len(cases)})
        self.assertEqual(len(data["evaluation"]["case_results"]), len(cases))
        responses = data["responses"]
        outcomes = [responses[c.id]["call"]["outcome"] for c in cases]
        self.assertEqual(outcomes, ["ready", "rejected", "invalid_output", "api_error"])
        # A rejected draft is kept as it came: the eval scores it, production would have retried.
        self.assertEqual(responses["BR-DE-3"]["draft"], rejected.model_dump())
        self.assertEqual(responses["BR-DE-3"]["call"]["rejected"], ["verdict:en"])
        self.assertIsNone(responses["BR-CO-14"]["draft"])
        self.assertEqual(responses["BR-DE-7"]["call"]["error"], "APIConnectionError")
        self.assertIsNotNone(responses["BR-DE-15"]["call"]["cost_usd"])
        scores = score(
            cases, {k: v["draft"] and ExplanationDraft.model_validate(v["draft"]) for k, v in responses.items()}
        )
        self.assertEqual([s.passed for s in scores], [True, False, False, False])
        self.assertIn("FAKE/RECORDED — NOT A REAL-MODEL SCORE", record_summary(data, len(cases), len(cases)))

    def test_record_without_key_refuses_and_calls_nothing(self) -> None:
        with TemporaryDirectory() as tmp, mock.patch("anthropic.Anthropic") as client:
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(
                    main(["record", "--real", "--max-usd", "0.44", str(Path(tmp) / "out.json")], env={}), 2
                )
            self.assertIn("needs ANTHROPIC_API_KEY", err.getvalue())
            client.assert_not_called()
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_record_requires_real_opt_in_and_explicit_cap(self) -> None:
        with TemporaryDirectory() as tmp, mock.patch("anthropic.Anthropic") as client:
            out = str(Path(tmp) / "out.json")
            for argv, env, message in (
                (["record", "--max-usd", "0.44", out], {"ANTHROPIC_API_KEY": "test-key"}, "--real"),
                (["record", "--real", out], {"ANTHROPIC_API_KEY": "test-key"}, "--max-usd"),
                (["record", "--real", "--max-usd", "0.44", out], {}, "ANTHROPIC_API_KEY"),
            ):
                with self.subTest(argv=argv), redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(main(argv, env=env), 2)
                    self.assertIn(message, err.getvalue())
            client.assert_not_called()
            self.assertEqual(list(Path(tmp).iterdir()), [])


class PowerCut(Exception):
    """Not an API error: record does not catch it, like a crash or Ctrl+C."""


def answers(cases: list[evaluation.Case]) -> list[Message]:
    return [message(json.dumps(case.reference.model_dump())) for case in cases]


@mock.patch("nocap.evaluation.time.monotonic", return_value=0.0)  # same `ms` in every run
class ResumeTest(unittest.TestCase):
    MODEL = "claude-haiku-5-5"
    DAY = date(2026, 12, 2)
    KEY = {"ANTHROPIC_API_KEY": "test-key", "NOCAP_MODEL": MODEL}

    def uninterrupted(self) -> dict[str, Any]:
        return record(FakeMessages(*answers(CASES)).create, self.MODEL, CASES, today=self.DAY)

    def test_crash_after_n_then_resume_sends_only_the_rest(self, _clock: object) -> None:
        for n in (0, 1, 17, 31):
            with self.subTest(n=n):
                saved: list[dict[str, Any]] = []
                crashing = FakeMessages(*answers(CASES[:n]), PowerCut())
                with self.assertRaises(PowerCut):
                    record(crashing.create, self.MODEL, CASES, today=self.DAY, save=saved.append)
                self.assertEqual(len(saved), n)  # one save per answer, none for the request in flight
                partial = saved[-1] if saved else None
                rest = FakeMessages(*answers(CASES[n:]))
                final = record(rest.create, self.MODEL, CASES, today=date(2026, 12, 3), resume=partial)
                self.assertEqual(rest.requests, [request_body(c.input, self.MODEL) for c in CASES[n:]])
                if partial is None:  # nothing was saved: a fresh run on the later day
                    continue
                self.assertEqual(final, self.uninterrupted())  # date of the first run kept

    def test_resume_refuses_another_model_prompt_or_case(self, _clock: object) -> None:
        saved: list[dict[str, Any]] = []
        with self.assertRaises(PowerCut):
            record(FakeMessages(*answers(CASES[:2]), PowerCut()).create, self.MODEL, CASES, save=saved.append)
        partial = saved[-1]
        wrong = {
            "model": {**partial, "model": "claude-opus-5-5"},
            "prompt": {**partial, "prompt_version": "p0"},
            "case": {**partial, "responses": {**partial["responses"], "BR-XX-1": {"draft": None, "call": None}}},
        }
        for name, previous in wrong.items():
            with self.subTest(name):
                never = FakeMessages()
                with self.assertRaisesRegex(EvalError, "cannot resume"):
                    record(never.create, self.MODEL, CASES, resume=previous)
                self.assertEqual(never.requests, [])

    def test_cli_keeps_answers_on_disk_and_never_overwrites_them(self, _clock: object) -> None:
        n = 5
        with TemporaryDirectory() as tmp, mock.patch("anthropic.Anthropic") as client, redirect_stdout(io.StringIO()):
            out = Path(tmp) / "haiku.json"
            partial = Path(tmp) / "haiku.json.partial"
            first = FakeMessages(*answers(CASES[:n]), PowerCut())
            client.return_value.messages.create = first.create
            with mock.patch("nocap.evaluation.date") as today:
                today.today.return_value = self.DAY
                with self.assertRaises(PowerCut):
                    main(["record", "--real", "--max-usd", "100", str(out)], env=self.KEY)
            self.assertFalse(out.exists())  # never a half recording under a name scoring reads
            self.assertEqual(len(json.loads(partial.read_text(encoding="utf-8"))["responses"]), n)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["haiku.json.partial"])  # no .tmp left

            refusals = {
                "fresh start over a .partial": ["record", "--real", "--max-usd", "100", str(out)],
                "resume without a .partial": [
                    "record",
                    "--real",
                    "--resume",
                    "--max-usd",
                    "100",
                    str(Path(tmp) / "other.json"),
                ],
                "misspelt flag": [
                    "record",
                    "--res",
                    "--max-usd",
                    "100",
                    str(out),
                ],  # never read as --resume (nocap.cli)
            }
            for name, argv in refusals.items():
                with self.subTest(name), redirect_stderr(io.StringIO()):
                    self.assertEqual(main(argv, env=self.KEY), 2)
            with redirect_stderr(io.StringIO()) as err:
                self.assertEqual(
                    main(
                        ["record", "--real", "--resume", "--max-usd", "100", str(out)],
                        env={**self.KEY, "NOCAP_MODEL": "x"},
                    ),
                    1,
                )
            self.assertIn("cannot resume", err.getvalue())

            rest = FakeMessages(*answers(CASES[n:]))
            client.return_value.messages.create = rest.create
            self.assertEqual(main(["record", "--real", "--resume", "--max-usd", "100", str(out)], env=self.KEY), 0)
            self.assertEqual(len(rest.requests), len(CASES) - n)
            self.assertFalse(partial.exists())
            completed = json.loads(out.read_text(encoding="utf-8"))
            expected = self.uninterrupted()
            self.assertEqual(completed["responses"], expected["responses"])
            self.assertEqual(completed["evaluation"], expected["evaluation"])
            self.assertEqual((completed["mode"], completed["provenance"]), ("real", "anthropic_api"))

            client.return_value.messages.create = FakeMessages().create  # any request would fail
            for argv in (
                ["record", "--real", "--max-usd", "100", str(out)],
                ["record", "--real", "--resume", "--max-usd", "100", str(out)],
            ):
                with self.subTest(argv=argv), redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(main(argv, env=self.KEY), 2)
                    self.assertIn("never overwritten", err.getvalue())
            self.assertEqual(
                json.loads(out.read_text(encoding="utf-8"))["responses"], self.uninterrupted()["responses"]
            )


def logged_cost(data: Mapping[str, Any], cases: list[evaluation.Case], model: str) -> Decimal:
    """Written apart from record's own sum: the logged USD, and a call without one at its bound."""
    total = Decimal(0)
    for case in cases:
        answer = data["responses"].get(case.id)
        if answer is not None:
            usd = answer["call"]["cost_usd"]
            total += Decimal(usd) if usd is not None else case_cost_bound(case, model)
    return total


class SpendLimitTest(unittest.TestCase):
    MODEL = "claude-haiku-5-5"
    KEY = {"ANTHROPIC_API_KEY": "test-key", "NOCAP_MODEL": MODEL}

    def script(self) -> list[Message | Exception]:
        """Real-looking answers, one API error (no usage, so no logged price) as the third."""
        request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
        script: list[Message | Exception] = [*answers(CASES)]
        script[2] = anthropic.APIConnectionError(request=request)
        return script

    def test_stops_before_the_limit_never_after(self) -> None:
        bounds = [case_cost_bound(case, self.MODEL) for case in CASES]
        limits = [
            Decimal("0.000001"),
            bounds[0],
            bounds[0] + bounds[1],
            bounds[0] * 3 + bounds[1] * 3,
            sum(bounds, Decimal(0)),
        ]
        for limit in limits:
            with self.subTest(limit=limit):
                fake = FakeMessages(*self.script())
                saved: list[dict[str, Any]] = []
                try:
                    data = record(fake.create, self.MODEL, CASES, save=saved.append, max_usd=limit)
                    stopped = None
                except SpendLimit as exc:
                    data = saved[-1] if saved else {"responses": {}}
                    stopped = exc
                n = len(data["responses"])
                self.assertEqual(len(fake.requests), n)  # nothing sent after the stop
                spent = logged_cost(data, CASES, self.MODEL)
                self.assertLessEqual(spent, limit)  # never after
                if stopped is None:
                    self.assertEqual(n, len(CASES))
                else:  # not too early either: the next request really could have passed the limit
                    self.assertGreater(spent + bounds[n], limit)
                    self.assertIn(f"stopped before {CASES[n].id}", str(stopped))
        # The whole bound always fits: a limit at P2-34's number never stops a recording.
        data = record(FakeMessages(*self.script()).create, self.MODEL, CASES, max_usd=sum(bounds, Decimal(0)))
        self.assertEqual(len(data["responses"]), len(CASES))

    def test_an_answer_without_a_price_counts_at_its_bound(self) -> None:
        bounds = [case_cost_bound(case, self.MODEL) for case in CASES[:4]]
        paid = record(FakeMessages(*answers(CASES[:2])).create, self.MODEL, CASES[:2])["responses"]
        two = sum(Decimal(paid[case.id]["call"]["cost_usd"]) for case in CASES[:2])
        # Room for the 4th request if the API error (3rd) counted as free, none if it counts at its bound.
        limit = two + max(bounds)
        self.assertLessEqual(two + bounds[3], limit)
        self.assertGreater(two + bounds[2] + bounds[3], limit)
        fake = FakeMessages(*self.script())
        with self.assertRaisesRegex(SpendLimit, f"stopped after {CASES[2].id}"):
            record(fake.create, self.MODEL, CASES, max_usd=limit)
        self.assertEqual(len(fake.requests), 3)

    def test_actual_accumulated_cost_stops_before_the_next_case(self) -> None:
        cases = CASES[:2]
        limit = case_cost_bound(cases[0], self.MODEL) + case_cost_bound(cases[1], self.MODEL)
        expensive = with_usage(
            answers(cases[:1])[0],
            input_tokens=100_000,
            output_tokens=MAX_TOKENS,
            cache_creation_input_tokens=10_000,
        )
        fake = FakeMessages(expensive, *answers(cases[1:]))
        saved: list[dict[str, Any]] = []
        with self.assertRaisesRegex(SpendLimit, "accumulated actual/estimated cost reached"):
            record(fake.create, self.MODEL, cases, save=saved.append, max_usd=limit)
        self.assertEqual(len(fake.requests), 1)
        self.assertEqual(len(saved[-1]["responses"]), 1)

    def test_resumed_answers_count_toward_the_limit(self) -> None:
        saved: list[dict[str, Any]] = []
        with self.assertRaises(PowerCut):
            record(FakeMessages(*answers(CASES[:4]), PowerCut()).create, self.MODEL, CASES, save=saved.append)
        partial = saved[-1]
        paid = logged_cost(partial, CASES, self.MODEL)
        self.assertGreater(paid, 0)
        never = FakeMessages()
        with self.assertRaisesRegex(SpendLimit, f"{paid:.4f} USD spent"):  # 4 answers, nothing sent
            record(never.create, self.MODEL, CASES, resume=partial, max_usd=paid)
        self.assertEqual(never.requests, [])
        rest = FakeMessages(*answers(CASES[4:]))
        data = record(rest.create, self.MODEL, CASES, resume=partial, max_usd=Decimal(100))
        self.assertEqual(len(rest.requests), len(CASES) - 4)
        self.assertEqual(len(data["responses"]), len(CASES))

    def test_cli_needs_a_positive_limit_with_a_key_and_says_how_to_go_on(self) -> None:
        with TemporaryDirectory() as tmp, mock.patch("anthropic.Anthropic") as client:
            out = Path(tmp) / "haiku.json"
            never = FakeMessages()
            client.return_value.messages.create = never.create
            for argv in (
                ["record", "--real", str(out)],
                ["record", "--real", "--max-usd", "0", str(out)],
                ["record", "--real", "--max-usd", "-1", str(out)],
                ["record", "--real", "--max-usd", "abc", str(out)],
                ["record", "--real", "--max-usd", "NaN", str(out)],
                ["record", "--real", "--max-usd", "inf", str(out)],
            ):
                with self.subTest(argv=argv), redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(main(argv, env=self.KEY), 2)
                    self.assertEqual(err.getvalue().count("\n"), 1, err.getvalue())
                    self.assertIn("--max-usd", err.getvalue())
            self.assertEqual(never.requests, [])
            self.assertEqual(list(Path(tmp).iterdir()), [])

            limit = case_cost_bound(CASES[0], self.MODEL) + case_cost_bound(CASES[1], self.MODEL)
            first = FakeMessages(*answers(CASES))
            client.return_value.messages.create = first.create
            with redirect_stderr(io.StringIO()) as err, redirect_stdout(io.StringIO()):
                self.assertEqual(main(["record", "--real", "--max-usd", str(limit), str(out)], env=self.KEY), 1)
            kept = json.loads((Path(tmp) / "haiku.json.partial").read_text(encoding="utf-8"))
            self.assertEqual(len(first.requests), len(kept["responses"]))
            self.assertIn("record --real --resume --max-usd N", err.getvalue())
            self.assertFalse(out.exists())

            rest = FakeMessages(*answers(CASES[len(first.requests) :]))
            client.return_value.messages.create = rest.create
            with redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main(["record", "--real", "--resume", "--max-usd", "100", str(out)], env=self.KEY), 1)
            self.assertIn("exceeds the original cap", err.getvalue())
            self.assertEqual(rest.requests, [])
            self.assertFalse(out.exists())


def with_usage(answer: Message, **usage: int) -> Message:
    """A fake answer with other token counts (test_claude.USAGE reads 900 tokens from the cache)."""
    return answer.model_copy(update={"usage": answer.usage.model_copy(update=usage)})


@mock.patch("nocap.evaluation.time.monotonic", return_value=0.0)
class RecordSummaryTest(unittest.TestCase):
    MODEL = "claude-haiku-5-5"
    KEY = {"ANTHROPIC_API_KEY": "test-key", "NOCAP_MODEL": MODEL}

    def lines(self, script: Sequence[Message | Exception]) -> list[str]:
        cases = CASES[: len(script)]
        data = record(FakeMessages(*script).create, self.MODEL, cases)
        return record_summary(data, len(CASES), len(cases)).splitlines()

    def test_counts_outcomes_cost_and_cache_from_the_logged_calls(self, _clock: object) -> None:
        cases = CASES[:5]
        request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
        rejected = draft(cases[1].id, en__what_is_wrong="It is not compliant.")
        script: list[Message | Exception] = [
            *answers(cases[:1]),
            message(json.dumps(rejected.model_dump())),
            anthropic.APIConnectionError(request=request),
            message("", stop_reason="refusal"),
            with_usage(
                answers(cases[4:5])[0],
                cache_read_input_tokens=0,
                cache_creation_input_tokens=1200,
            ),
        ]
        data = record(FakeMessages(*script).create, self.MODEL, cases)
        calls = [data["responses"][c.id]["call"] for c in cases]
        priced = [Decimal(c["cost_usd"]) for c in calls if c["cost_usd"] is not None]
        self.assertEqual(len(priced), 4)  # the API error has no usage, so no price
        self.assertEqual(
            record_summary(data, len(CASES), 3).splitlines(),
            [
                "mode: FAKE/RECORDED — NOT A REAL-MODEL SCORE (fake; fake_transport)",
                f"run metadata: model {self.MODEL}; prompt {PROMPT_VERSION}; guards {GUARDS_VERSION};"
                f" date {data['recorded_on']}; cases 5/5",
                f"5 of {len(CASES)} cases recorded with {self.MODEL} (3 requested in this run)",
                "outcomes: ready 2, rejected by a guard 1, invalid output 0, refused 1, API error 1",
                f"cost: {sum(priced):.6f} USD logged, 1 answer without a price (not counted)",
                "tokens in/out: 1,000/2,800",
                "cache tokens: 1,200 written, 2,700 read",  # 3 answers read 900 each, the last wrote
                "prompt cache: seen (read on 3 of 5 answers)",
                "latency median/max: 0/0 ms",
                "all-check pass rate: 2/5 (40.0%)",
            ],
        )

    def test_zero_cache_tokens_on_every_answer_is_not_seen(self, _clock: object) -> None:
        script = [with_usage(a, cache_read_input_tokens=0) for a in answers(CASES[:3])]
        lines = self.lines(script)
        self.assertIn("cache tokens: 0 written, 0 read", lines)
        self.assertEqual(
            next(line for line in lines if line.startswith("prompt cache:")),
            "prompt cache: not seen (0 cache tokens on all 3 answers that report tokens; docs/AI.md section 8)",
        )
        self.assertNotIn("without a price", lines[2])

    def test_written_but_never_read_is_seen_and_says_so(self, _clock: object) -> None:
        script = [with_usage(a, cache_read_input_tokens=0, cache_creation_input_tokens=800) for a in answers(CASES[:2])]
        self.assertEqual(
            next(line for line in self.lines(script) if line.startswith("prompt cache:")),
            "prompt cache: seen (written on 2 of 2 answers, never read)",
        )

    def test_only_api_errors_is_not_seen_and_costs_nothing_logged(self, _clock: object) -> None:
        request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
        lines = self.lines([anthropic.APIConnectionError(request=request)] * 2)
        self.assertEqual(
            next(line for line in lines if line.startswith("outcomes:")),
            "outcomes: ready 0, rejected by a guard 0, invalid output 0, refused 0, API error 2",
        )
        self.assertEqual(
            next(line for line in lines if line.startswith("cost:")),
            "cost: 0.000000 USD logged, 2 answers without a price (not counted)",
        )
        self.assertIn("prompt cache: not seen (no answer reported tokens)", lines)

    def test_cli_prints_it_after_a_run_a_resume_and_a_spend_stop(self, _clock: object) -> None:
        limit = case_cost_bound(CASES[0], self.MODEL) + case_cost_bound(CASES[1], self.MODEL)
        with TemporaryDirectory() as tmp, mock.patch("anthropic.Anthropic") as client:
            out = Path(tmp) / "haiku.json"
            first = FakeMessages(*answers(CASES))
            client.return_value.messages.create = first.create
            with (
                redirect_stderr(io.StringIO()),
                redirect_stdout(io.StringIO()) as stdout,
            ):
                self.assertEqual(main(["record", "--real", "--max-usd", str(limit), str(out)], env=self.KEY), 1)
            n = len(first.requests)
            self.assertGreater(n, 0)
            stopped = stdout.getvalue().splitlines()
            self.assertEqual(
                stopped[2],
                f"{n} of {len(CASES)} cases recorded with {self.MODEL} ({n} requested in this run)",
            )
            self.assertEqual(stopped[0], "mode: REAL API RUN")
            self.assertIn(f"model {self.MODEL}; prompt {PROMPT_VERSION}; guards {GUARDS_VERSION}", stopped[1])
            self.assertIn(f"prompt cache: seen (read on {n} of {n} answers)", stopped)

            rest = FakeMessages(*answers(CASES[n:]))
            client.return_value.messages.create = rest.create
            with redirect_stderr(io.StringIO()) as err, redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main(
                        ["record", "--real", "--resume", "--max-usd", "100", str(out)],
                        env=self.KEY,
                    ),
                    1,
                )
            self.assertIn("exceeds the original cap", err.getvalue())
            self.assertEqual(rest.requests, [])
            self.assertFalse(out.exists())


class PreviewTest(unittest.TestCase):
    def test_preview_is_exactly_what_record_sends_for_every_case(self) -> None:
        request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
        fake = FakeMessages(*[anthropic.APIConnectionError(request=request) for _ in CASES])
        record(fake.create, "claude-opus-5-5", CASES)
        shown = preview(CASES, "claude-opus-5-5")
        self.assertEqual(len(shown["requests"]), 49)
        self.assertEqual(list(shown["requests"].values()), fake.requests)
        self.assertEqual(list(shown["requests"]), [case.id for case in CASES])
        self.assertEqual(shown["prompt_version"], PROMPT_VERSION)

    def test_committed_excerpt_is_what_the_code_gives(self) -> None:
        committed = (ROOT / "docs" / "REQUEST_PREVIEW.md").read_text(encoding="utf-8")
        self.assertEqual(committed, preview_excerpt(CASES, DEFAULT_MODEL))

    def test_excerpt_shows_each_chosen_case_word_for_word(self) -> None:
        text = preview_excerpt(CASES, DEFAULT_MODEL)
        for case_id in EXCERPT_CASES:
            (message,) = request_body(BY_ID[case_id].input, DEFAULT_MODEL)["messages"]
            self.assertIn(message["content"], text)
        self.assertIn("'…' is not a valid value for 'date'.", text)  # the masked schema message

    def test_excerpt_refuses_when_requests_differ_outside_the_user_message(self) -> None:
        def varies(item: PromptInput, model: str) -> dict[str, object]:
            return {**request_body(item, model), "max_tokens": len(item.rule_id)}

        with mock.patch("nocap.claude.request_body", varies), self.assertRaisesRegex(EvalError, "outside the user"):
            preview_excerpt(CASES, DEFAULT_MODEL)

    def test_cli_needs_no_key_and_sends_nothing(self) -> None:
        with TemporaryDirectory() as tmp, mock.patch("anthropic.Anthropic") as client, redirect_stdout(io.StringIO()):
            out, doc = Path(tmp) / "preview.json", Path(tmp) / "excerpt.md"
            self.assertEqual(main(["preview", str(out)], env={}), 0)
            self.assertEqual(main(["preview", "--excerpt", str(doc)], env={"NOCAP_MODEL": "claude-opus-5-5"}), 0)
            data = json.loads(out.read_text(encoding="utf-8"))
            excerpt = doc.read_text(encoding="utf-8")
        client.assert_not_called()
        self.assertEqual(data, preview(CASES, DEFAULT_MODEL))
        self.assertIn('"model": "claude-opus-5-5"', excerpt)

    def test_estimate_is_machine_readable_and_never_uses_network(self) -> None:
        with mock.patch("anthropic.Anthropic") as client, redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(main(["estimate", "--json"], env={}), 0)
        client.assert_not_called()
        data = json.loads(stdout.getvalue())
        self.assertEqual(data["mode"], "estimate")
        self.assertEqual(data["provenance"], "offline_upper_bound")
        self.assertFalse(data["network"])
        self.assertFalse(data["real_model_score"])
        self.assertEqual(data["case_count"], len(CASES))
        self.assertEqual(Decimal(data["cost_upper_bound_usd"]), recording_cost_bound(CASES, DEFAULT_MODEL))

    def test_cli_usage_errors(self) -> None:
        for argv in (["preview"], ["preview", "--excerpt"], ["preview", "--json", "out.json"], ["preview", "a", "b"]):
            with self.subTest(argv=argv), redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main(argv, env={}), 2)
                self.assertEqual(err.getvalue().count("\n"), 1)  # one plain line, not a usage dump
                self.assertIn("python -m nocap.evaluation preview: ", err.getvalue())


def cents_up(usd: Decimal) -> Decimal:
    return usd.quantize(Decimal("0.01"), rounding=ROUND_CEILING)


class CostBoundTest(unittest.TestCase):
    def test_eval_doc_quotes_the_bound_the_code_gives(self) -> None:
        flat = " ".join((ROOT / "docs" / "EVAL.md").read_text(encoding="utf-8").split())
        haiku = cents_up(recording_cost_bound(CASES, "claude-haiku-5-5"))
        opus = cents_up(recording_cost_bound(CASES, "claude-opus-5-5"))
        bounds = [prompt_token_bound(request_body(c.input, "claude-haiku-5-5")) for c in CASES]
        for quoted in (
            f"Haiku 5.5 on all {len(CASES)} cases costs at most **{haiku} USD**",
            f"Opus 5.5 at most **{opus} USD**",
            f"both together at most **{haiku + opus} USD**",
            f"that is {min(bounds):,} to {max(bounds):,} per request",
            f"plus {FRAMING_TOKENS:,} for framing",
            f"the full {MAX_TOKENS:,} output tokens",
            f"all {1 + MAX_RETRIES} requests the SDK may make (1 + {MAX_RETRIES} retries), so"
            f" {len(CASES) * (1 + MAX_RETRIES)} per model",
            f"the pinned table of {PRICES_READ_ON}",
        ):
            with self.subTest(quoted):
                self.assertIn(quoted, flat)
        self.assertTrue(PRICE_SOURCE.startswith("https://"))

    def test_a_cache_write_is_the_dearest_input_price(self) -> None:
        # The bound prices every prompt token as a cache write; that is only an upper bound if no
        # other input price is higher.
        for model, tiers in PRICES.items():
            for _, price in tiers:
                with self.subTest(model):
                    self.assertGreaterEqual(price.cache_write, max(price.input, price.cache_read))

    def test_bound_recomputed_by_hand(self) -> None:
        # Written differently from recording_cost_bound on purpose: bytes of the bodies record really
        # sends (a fake client), the cheapest-tier lookup by hand, no CallRecord, no cost_usd.
        request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
        for model, tiers in PRICES.items():
            fake = FakeMessages(*[anthropic.APIConnectionError(request=request) for _ in CASES])
            record(fake.create, model, CASES)
            usd = Decimal(0)
            for body in fake.requests:
                prompt = len(json.dumps(body, ensure_ascii=False).encode("utf-8")) + FRAMING_TOKENS
                price = next(p for limit, p in tiers if limit is None or prompt <= limit)
                usd += (prompt * price.cache_write + MAX_TOKENS * price.output) / 1_000_000
            with self.subTest(model):
                self.assertEqual(recording_cost_bound(CASES, model), usd * (1 + MAX_RETRIES))

    def test_the_bound_grows_with_the_prompt(self) -> None:
        extra = ("x" * 4000,)
        longer = [replace(c, input=replace(c.input, rule_texts=c.input.rule_texts + extra)) for c in CASES]
        model = "claude-haiku-5-5"
        self.assertGreater(recording_cost_bound(longer, model), recording_cost_bound(CASES, model))

    def test_an_unpriced_model_gets_no_bound(self) -> None:
        with self.assertRaisesRegex(EvalError, "no price"):
            recording_cost_bound(CASES, "claude-unknown-1")


if __name__ == "__main__":
    unittest.main()
