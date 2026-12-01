"""docs/AI.md says only what the code does, and keeps saying it when the code changes.

1. Every relative link points at a file that exists.
2. Every code name the doc puts after a link to a Python module, like
   [`backend/nocap/prompt.py`](...) (`PromptInput`, `prompt_input`), exists in that module.
3. Every number and version the doc quotes equals the code's: versions, limits, model, counts.
"""

import importlib
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from nocap import claude, explanation, guards, prompt  # noqa: E402

DOC = ROOT / "docs" / "AI.md"
TEXT = DOC.read_text(encoding="utf-8")
LINK = re.compile(r"\]\(([^)#]+)\)")
NAMED = re.compile(r"\]\(\.\./backend/(nocap/\w+)\.py\)\s*\(((?:`\w+`(?:,\s*)?)+)\)")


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
            f"({len(references['cases'])} hand-checked reference explanations",
        ]:
            with self.subTest(value):
                self.assertIn(value, flat)

    def test_says_no_real_call_yet(self) -> None:
        self.assertIn("No real API call has been made", TEXT)


if __name__ == "__main__":
    unittest.main()
