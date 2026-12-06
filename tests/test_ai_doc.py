"""docs/AI.md says only what the code does, and keeps saying it when the code changes.

1. Every relative link points at a file that exists. Every numbered box of the whiteboard diagram
   has one row in the key under it, with its code and a test, and every test named there
   (`SomeTest.test_name`) exists in its file.
2. Every code name the doc puts after a link to a Python module, like
   [`backend/nocap/prompt.py`](...) (`PromptInput`, `prompt_input`), exists in that module.
3. Every number and version the doc quotes equals the code's: versions, limits, model, counts.
4. The prompt-caching answer (section 8): the minimum pinned to the docs page, the prompt size
   and the break-even recomputed from the code and the price table.
5. The goal, clause by clause (section 10): one row per clause, in order, each naming at least one
   test (which exists, by 1.); the API-off row names the end-to-end test; and the doc says a model
   score is missing exactly as long as docs/EVAL.md has no measured model row.
"""

import ast
import importlib
import json
import re
import sys
import unittest
from decimal import ROUND_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from nocap import claude, costs, explanation, guards, prompt  # noqa: E402

DOC = ROOT / "docs" / "AI.md"
TEXT = DOC.read_text(encoding="utf-8")
LINK = re.compile(r"\]\(([^)#]+)\)")
NAMED = re.compile(r"\]\(\.\./backend/(nocap/\w+)\.py\)\s*\(((?:`\w+`(?:,\s*)?)+)\)")
# [`tests/test_x.py`](../tests/test_x.py) (`SomeTest.test_name`): the whiteboard key under the diagram.
PROVED_BY = re.compile(r"\]\(\.\./tests/(test_\w+)\.py\)\s*\(`(\w+)\.(\w+)`\)")


class AiDocTest(unittest.TestCase):
    def test_every_relative_link_exists(self) -> None:
        links = [link for link in LINK.findall(TEXT) if "://" not in link]
        self.assertGreater(len(links), 20)
        for link in links:
            with self.subTest(link):
                self.assertTrue((DOC.parent / link).resolve().exists())

    def test_every_named_function_or_constant_exists_in_its_module(self) -> None:
        found = NAMED.findall(TEXT)
        self.assertGreater(len(found), 10)
        for module_path, names in found:
            module = importlib.import_module(module_path.replace("/", "."))
            for name in re.findall(r"`(\w+)`", names):
                with self.subTest(module=module_path, name=name):
                    self.assertTrue(hasattr(module, name))

    def test_every_test_the_doc_names_exists(self) -> None:
        found = PROVED_BY.findall(TEXT)
        self.assertGreaterEqual(len(found), 11)
        for test_file, class_name, method in found:
            tree = ast.parse((ROOT / "tests" / f"{test_file}.py").read_text(encoding="utf-8"))
            methods = {
                node.name: {item.name for item in node.body if isinstance(item, ast.FunctionDef)}
                for node in tree.body
                if isinstance(node, ast.ClassDef)
            }
            with self.subTest(f"{test_file}.{class_name}.{method}"):
                self.assertIn(method, methods.get(class_name, set()))

    def test_every_box_has_one_row_with_code_and_a_test(self) -> None:
        diagram = TEXT[TEXT.index("```mermaid") : TEXT.index("```\n", TEXT.index("```mermaid") + 10)]
        boxes = {int(n) for n in re.findall(r"[\[{](\d+) ", diagram)}
        rows = {int(n): row for n, row in re.findall(r"^\| (\d+) [^|]+\|(.*)$", TEXT, re.MULTILINE)}
        self.assertEqual(boxes, set(range(1, 12)))
        self.assertEqual(set(rows), boxes)
        for n, row in rows.items():
            with self.subTest(box=n):
                self.assertRegex(row, NAMED)
                self.assertRegex(row, PROVED_BY)

    def test_quoted_values_match_the_code(self) -> None:
        rules = json.loads((ROOT / "backend" / "nocap" / "rule_texts.json").read_text(encoding="utf-8"))["rules"]
        names = json.loads((ROOT / "backend" / "nocap" / "schema_names.json").read_text(encoding="utf-8"))
        retries = {1: "once", 2: "twice"}[claude.MAX_RETRIES]
        quoted = [
            f"`PROMPT_VERSION` (now `{prompt.PROMPT_VERSION}`)",
            f"`GUARDS_VERSION` (now `{guards.GUARDS_VERSION}`)",
            f"`MAX_TEXT` = {explanation.MAX_TEXT} characters",
            f"(`ATTEMPTS` = {claude.ATTEMPTS})",
            f"default `{claude.DEFAULT_MODEL}`), effort `{claude.EFFORT}`, {claude.TIMEOUT_S:.0f} s per",
            f"connection errors {retries} with backoff",
            f"({len(rules):,} rules)",
            f"({len(names['types']):,} types, {len(names['elements']):,} elements,"
            f" {len(names['attributes'])} attributes)",
            f'"{prompt.TOLERATED_STATEMENT[0]}"',
        ]
        flat = " ".join(TEXT.split())
        for value in quoted:
            with self.subTest(value):
                self.assertIn(value, flat)

    def test_leak_test_counts_match_the_tests(self) -> None:
        broken = sorted((ROOT / "data" / "broken").glob("*.xml"))
        official = (ROOT / "tests" / "test_prompt_official.py").read_text(encoding="utf-8")
        references = json.loads((ROOT / "data" / "eval" / "references.json").read_text(encoding="utf-8"))
        self.assertIn("self.assertEqual(len(self.invoices), 86 + 57)", official)
        flat = " ".join(TEXT.split())
        for value in [
            f"for the {len(broken)} broken files",
            "for the 143 official invoices (86 XRechnung + 57 ZUGFeRD)",
            f"({len(references['cases'])} reference explanations, none hand-checked yet",
        ]:
            with self.subTest(value):
                self.assertIn(value, flat)

    def test_prompt_caching_numbers_match_the_code(self) -> None:
        # Section 8: the minimum is pinned to the docs page on its date; every other number is
        # recomputed from the code and the price table, so a longer prompt or a new price fails here.
        self.assertEqual(costs.CACHE_SOURCE, "https://platform.claude.com/docs/en/build-with-claude/prompt-caching")
        self.assertEqual(costs.CACHE_READ_ON, "2026-12-02")
        self.assertEqual(costs.CACHE_MIN_TOKENS, {"claude-haiku-5-5": 512, "claude-opus-5-5": 512})
        self.assertEqual(set(costs.CACHE_MIN_TOKENS), set(costs.PRICES))

        body = claude.request_body(self._an_input()[0], claude.DEFAULT_MODEL)
        self.assertNotIn("tools", body)
        self.assertEqual(body["system"][-1]["cache_control"], {"type": "ephemeral"})
        self.assertEqual([block["text"] for block in body["system"]], [prompt.SYSTEM_PROMPT])

        size = len(prompt.SYSTEM_PROMPT.encode("utf-8"))
        words = len(prompt.SYSTEM_PROMPT.split())
        minimum = max(costs.CACHE_MIN_TOKENS.values())
        per_token = size // minimum
        # "under 512 tokens only if they averaged more than N bytes": true when size / (minimum - 1) > N.
        self.assertGreater(size / (minimum - 1), per_token)
        self.assertGreater(words, minimum)

        def first_tier(model: str) -> costs.Price:
            return costs.PRICES[model][0][1]

        def hits_pay_for(price: costs.Price) -> Decimal:
            return (price.input - price.cache_read) / (price.cache_write - price.input)

        def lone_miss(price: costs.Price) -> Decimal:
            return size * (price.cache_write - price.input) / costs.MTOK

        haiku, opus = first_tier("claude-haiku-5-5"), first_tier("claude-opus-5-5")
        for price in (haiku, opus):
            self.assertEqual(price.cache_write / price.input, Decimal("1.25"))
        self.assertEqual(haiku.cache_read / haiku.input, Decimal("0.1"))
        self.assertEqual(opus.cache_read / opus.input, Decimal("0.05"))
        quoted = [
            f"**{minimum} tokens** for both Haiku 5.5 and Opus 5.5",
            f'"Cache limitations", read on {costs.CACHE_READ_ON}',
            f"**{size:,} bytes, {words} words**",
            f"at most {size:,} tokens",
            f"under {minimum} tokens only if its tokens averaged more than {per_token} bytes",
            f"most of the {words} words",
            f"pays for {hits_pay_for(haiku):.1f} misses on Haiku 5.5 and {hits_pay_for(opus):.1f} on Opus 5.5",
            f"at most {lone_miss(haiku).quantize(Decimal('0.0001'), ROUND_UP)} USD on Haiku 5.5"
            f" and {lone_miss(opus).quantize(Decimal('0.0001'), ROUND_UP)} USD on Opus 5.5",
            f"A recording sends the {len(self._an_input())} eval cases",
        ]
        flat = " ".join(TEXT.split())
        for value in quoted:
            with self.subTest(value):
                self.assertIn(value, flat)

    @staticmethod
    def _an_input() -> list[prompt.PromptInput]:
        from nocap.evaluation import load_references

        return [case.input for case in load_references()]

    def test_says_no_real_call_yet(self) -> None:
        self.assertIn("No real API call has been made", TEXT)


class GoalEvidenceTest(unittest.TestCase):
    CLAUSES = ["Explanations in German", "... and in English", "Clear", "The app works with the API off"]

    def section(self) -> str:
        start = TEXT.index("## 10. ")
        return TEXT[start : TEXT.index("\n## ", start + 1)]

    def rows(self) -> list[list[str]]:
        lines = [line for line in self.section().splitlines() if line.startswith("| ")]
        return [[cell.strip() for cell in line.strip("|").split(" | ")] for line in lines[1:]]

    def test_one_row_per_clause_each_with_a_test(self) -> None:
        rows = self.rows()
        self.assertEqual([row[0] for row in rows], self.CLAUSES)
        for clause, proved, _ in rows:
            with self.subTest(clause):
                self.assertRegex(proved, PROVED_BY)

    def test_api_off_is_proved_by_the_real_entry_point(self) -> None:
        proved = self.rows()[-1][1]
        self.assertIn("(`RealEntryPointTest.test_python_m_nocap_result_without_a_key`)", proved)

    def test_says_a_model_score_is_missing_exactly_while_eval_md_has_none(self) -> None:
        eval_md = (ROOT / "docs" / "EVAL.md").read_text(encoding="utf-8")
        unmeasured = eval_md.count("TODO: not measured")
        self.assertIn(unmeasured, (0, 2), "EVAL.md: one model measured, the other not? Update section 10")
        self.assertEqual("are TODO" in self.section(), unmeasured == 2)


if __name__ == "__main__":
    unittest.main()
