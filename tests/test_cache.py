"""The explanation cache (backend/nocap/cache.py and its use in nocap.claude). No real API call.

1. The key: same prompt input + model + prompt version + guards version → same key; a change in any
   part of what the model is told (rule text, category, tolerated, masked message, model, prompt
   version) or in the guards that passed the answer (guards version) → a new key.
2. The explainer: the 2nd identical finding makes 0 API calls, in the same upload and across uploads
   (a new explainer on the same file). Only `ready` is stored: after `unavailable` the next upload
   asks again.
3. Failing politely: an unreadable or damaged cache, or one that can't be written, is a miss and the
   explanation still comes from the model.
4. Switching on: with a key, explainer_from_env gives Claude a cache at NOCAP_EXPLANATION_CACHE
   (default outside the repository); without a key there is no cache and no file.
"""

import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import anthropic  # noqa: E402
from test_claude import FINDING, GOOD, PATH, READY, REPORT_XML, FakeMessages, message, status_error  # noqa: E402
from test_guards import plain  # noqa: E402

from nocap.cache import DEFAULT_PATH, ExplanationCache, cache_key  # noqa: E402
from nocap.claude import ClaudeExplainer  # noqa: E402
from nocap.explanation import Explanation  # noqa: E402
from nocap.guards import GUARDS_VERSION  # noqa: E402
from nocap.kosit import KositRun, parse_report  # noqa: E402
from nocap.prompt import PROMPT_VERSION, prompt_input  # noqa: E402
from nocap.result import ApiOff, check_file, explainer_from_env  # noqa: E402
from nocap.written import ModelThenReference  # noqa: E402

ITEM = prompt_input(FINDING)


class Store(unittest.TestCase):
    """A fresh cache file in a temporary directory for every test."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name, "sub", "explanations.sqlite3")
        self.cache = ExplanationCache(self.path)

    def claude(self, *script: object) -> tuple[ClaudeExplainer, FakeMessages]:
        fake = FakeMessages(*script)  # type: ignore[arg-type]  # Message | Exception, as in test_claude
        return ClaudeExplainer(fake.create, model="test-model", cache=self.cache), fake


class KeyTest(unittest.TestCase):
    def test_same_input_same_key(self) -> None:
        self.assertEqual(cache_key(ITEM, "m"), cache_key(prompt_input(FINDING), "m"))
        self.assertEqual(cache_key(ITEM, "m"), cache_key(ITEM, "m", PROMPT_VERSION, GUARDS_VERSION))
        self.assertRegex(cache_key(ITEM, "m"), r"^[0-9a-f]{64}$")

    def test_everything_the_model_is_told_changes_the_key(self) -> None:
        base = cache_key(ITEM, "m")
        changed = {
            "model": cache_key(ITEM, "other-model"),
            "prompt_version": cache_key(ITEM, "m", "explain-v999"),
            "guards_version": cache_key(ITEM, "m", PROMPT_VERSION, "guards-v999"),
            "rule_id": cache_key(replace(ITEM, rule_id="BR-S-03"), "m"),
            "rule_text": cache_key(replace(ITEM, rule_texts=("[BR-S-02]-A new official wording.",)), "m"),
            "category": cache_key(replace(ITEM, category="unclassified"), "m"),
            "tolerated": cache_key(replace(ITEM, tolerated=not ITEM.tolerated), "m"),
            "business_terms": cache_key(replace(ITEM, business_terms=("BT-31",)), "m"),
            "step": cache_key(replace(ITEM, step="schema"), "m"),
            "kosit_message": cache_key(replace(ITEM, kosit_message="cvc-complex-type …"), "m"),
        }
        for part, key in changed.items():
            with self.subTest(part=part):
                self.assertNotEqual(key, base)
        self.assertEqual(len(set(changed.values())), len(changed))


class StoreTest(Store):
    def test_round_trip(self) -> None:
        self.assertIsNone(self.cache.get("k"))
        self.cache.put("k", ITEM, "m", READY)
        self.assertEqual(self.cache.get("k"), READY)
        self.assertEqual(ExplanationCache(self.path).get("k"), READY)  # on disk, not in memory

    def test_only_ready_is_stored(self) -> None:
        for explanation in (Explanation.unavailable(), Explanation.pending()):
            with self.subTest(status=explanation.status):
                self.cache.put("k", ITEM, "m", explanation)
                self.assertIsNone(self.cache.get("k"))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM explanations").fetchone(), (0,))

    def test_a_row_holds_no_more_than_the_key_ids_and_the_explanation(self) -> None:
        self.cache.put("k", ITEM, "m", READY)
        with closing(sqlite3.connect(self.path)) as db, db:
            row = db.execute("SELECT key, rule_id, prompt_version, model, explanation FROM explanations").fetchone()
        self.assertEqual(row[:4], ("k", ITEM.rule_id, PROMPT_VERSION, "m"))
        self.assertEqual(Explanation.model_validate_json(row[4]), READY)

    def test_damaged_row_is_a_miss_and_is_overwritten(self) -> None:
        self.cache.put("k", ITEM, "m", READY)
        for bad in (
            '{"status": "ready"}',
            "not json",
            '{"status":"unavailable","who_should_fix_it":null,"de":null,"en":null}',
        ):
            with self.subTest(bad=bad):
                with closing(sqlite3.connect(self.path)) as db, db:
                    db.execute("UPDATE explanations SET explanation = ?", (bad,))
                self.assertIsNone(self.cache.get("k"))
        self.cache.put("k", ITEM, "m", READY)
        self.assertEqual(self.cache.get("k"), READY)

    def test_unusable_file_is_a_miss_not_an_error(self) -> None:
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(b"this is not an SQLite database, it is just bytes" * 100)
        self.assertIsNone(self.cache.get("k"))
        self.cache.put("k", ITEM, "m", READY)  # nothing raised
        self.assertIsNone(self.cache.get("k"))

    def test_path_that_cannot_be_a_directory_is_a_miss(self) -> None:
        blocker = self.path.parent
        blocker.parent.mkdir(parents=True, exist_ok=True)
        blocker.write_text("a file where the cache directory should be")
        self.assertIsNone(self.cache.get("k"))
        self.cache.put("k", ITEM, "m", READY)  # nothing raised


class ExplainerTest(Store):
    def test_second_identical_finding_makes_no_api_call(self) -> None:
        claude, fake = self.claude(GOOD)  # one answer in the script: a 2nd call would fail the test
        self.assertEqual(claude.explain(FINDING), READY)
        self.assertEqual(claude.explain(FINDING), READY)
        self.assertEqual(len(fake.requests), 1)

    def test_next_upload_hits_the_file(self) -> None:
        self.claude(GOOD)[0].explain(FINDING)
        later, fake = self.claude()  # a new process later on: empty script, any call would fail
        self.assertEqual(later.explain(FINDING), READY)
        self.assertEqual(fake.requests, [])

    def test_unavailable_is_asked_again_next_time(self) -> None:
        first, _ = self.claude(status_error(anthropic.InternalServerError, 500))
        self.assertEqual(first.explain(FINDING), Explanation.unavailable())
        second, fake = self.claude(GOOD)
        self.assertEqual(second.explain(FINDING), READY)
        self.assertEqual(len(fake.requests), 1)

    def test_rejected_draft_is_not_cached(self) -> None:
        verdict = GOOD.model_copy(deep=True)
        bad = message(verdict.content[0].text.replace("Please ask", "The invoice is invalid. Please ask"))  # type: ignore[union-attr]  # GOOD's first block is text
        first, _ = self.claude(bad, bad)
        self.assertEqual(first.explain(FINDING), Explanation.unavailable())
        self.assertIsNone(self.cache.get(cache_key(ITEM, "test-model")))

    def test_other_model_is_a_miss(self) -> None:
        self.claude(GOOD)[0].explain(FINDING)
        fake = FakeMessages(GOOD)
        ClaudeExplainer(fake.create, model="another-model", cache=self.cache).explain(FINDING)
        self.assertEqual(len(fake.requests), 1)

    def test_new_guards_version_is_a_miss(self) -> None:
        self.claude(GOOD)[0].explain(FINDING)  # stored under the current guards
        with patch("nocap.cache.GUARDS_VERSION", "guards-v999"):
            stricter, fake = self.claude(GOOD)
            self.assertEqual(stricter.explain(FINDING), READY)
        self.assertEqual(len(fake.requests), 1, "an answer the new guards never checked was served")
        back, fake = self.claude()  # the old version's row is still there and still a hit
        self.assertEqual(back.explain(FINDING), READY)
        self.assertEqual(fake.requests, [])

    def test_broken_cache_still_explains(self) -> None:
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(b"not a database" * 100)
        claude, fake = self.claude(GOOD)
        self.assertEqual(claude.explain(FINDING), READY)
        self.assertEqual(len(fake.requests), 1)

    def test_one_upload_with_a_repeated_rule(self) -> None:
        # The official-file example rejects with BR-S-02 twice (two VAT breakdowns) and BR-DE-16.
        errors = [f for f in parse_report(REPORT_XML).findings if f.severity == "error"]
        self.assertEqual([f.rule_id for f in errors], ["BR-S-02", "BR-S-02", "BR-DE-16"])
        once = [plain(prompt_input(errors[0])), plain(prompt_input(errors[2]))]
        claude, fake = self.claude(*[message(d.model_dump_json()) for d in once])
        validate = lambda xml: KositRun(report=parse_report(REPORT_XML), report_xml=REPORT_XML, report_html=b"")  # noqa: E731
        body = check_file(
            PATH.name, PATH.read_bytes(), checked_on=date(2026, 11, 30), validate=validate, explainer=claude
        ).body
        explained = [f["explanation"] for f in body["findings"] if f["explanation"] is not None]
        expected = [once[0], once[0], once[1]]
        self.assertEqual(explained, [d.ready().model_dump(mode="json") for d in expected])
        self.assertEqual(len(fake.requests), 2)  # 3 errors, 2 distinct inputs → 2 calls


class SwitchTest(unittest.TestCase):
    def test_claude_gets_the_cache_from_env(self) -> None:
        on = {"ANTHROPIC_API_KEY": "sk-test-key", "NOCAP_USD_PER_EUR": "1.07"}
        cases = [
            ({}, DEFAULT_PATH),
            ({"NOCAP_EXPLANATION_CACHE": " "}, DEFAULT_PATH),
            ({"NOCAP_EXPLANATION_CACHE": "x/c.db"}, Path("x/c.db")),
        ]
        for extra, path in cases:
            with self.subTest(extra=extra):
                wrapped = explainer_from_env({**on, **extra})
                assert isinstance(wrapped, ModelThenReference)  # model first, then the written fallback
                claude = wrapped.model
                assert isinstance(claude, ClaudeExplainer)
                assert claude.cache is not None
                self.assertEqual(claude.cache.path, path)

    def test_default_is_outside_the_repository(self) -> None:
        self.assertFalse(DEFAULT_PATH.resolve().is_relative_to(ROOT.resolve()))

    def test_api_off_has_no_cache(self) -> None:
        self.assertIsInstance(explainer_from_env({"NOCAP_EXPLANATION_CACHE": "x/c.db"}), ApiOff)


if __name__ == "__main__":
    unittest.main()
