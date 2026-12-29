"""docs/SECURITY.md (section "AI layer") says only what the code and tests do, and keeps saying it.

1. Every relative link points at a file that exists.
2. Every name the doc puts after a link to a backend module, like
   [`backend/nocap/claude.py`](...) (`ATTEMPTS`, `MAX_RETRIES`), exists in that module.
3. Every test the doc cites as proof, like [`tests/test_cache.py`](...) (`test_only_ready_is_stored`),
   is a test method in that file. A renamed or deleted test fails here, not silently in the doc.
4. Every number the doc quotes equals the code's: the request ceiling, token limit, timeout, counts.
5. CI never gets an API key: the workflow names no secret and no ANTHROPIC_ variable.
"""

import importlib
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from nocap import claude  # noqa: E402

DOC = ROOT / "docs" / "SECURITY.md"
TEXT = DOC.read_text(encoding="utf-8")
FLAT = " ".join(TEXT.split())
LINK = re.compile(r"\]\(([^)#]+)\)")
NAMES = r"\(((?:`\w+`(?:,\s*)?)+)\)"
MODULE = re.compile(r"\]\(\.\./backend/(nocap/\w+)\.py\)\s*" + NAMES)
TEST = re.compile(r"\]\(\.\./(tests/test_\w+\.py)\)\s*" + NAMES)


class SecurityDocTest(unittest.TestCase):
    def test_every_relative_link_exists(self) -> None:
        links = [link for link in LINK.findall(TEXT) if "://" not in link]
        self.assertGreater(len(links), 30)
        for link in links:
            with self.subTest(link):
                self.assertTrue((DOC.parent / link).resolve().exists())

    def test_every_named_code_name_exists_in_its_module(self) -> None:
        found = MODULE.findall(FLAT)
        self.assertGreater(len(found), 8)
        for module_path, names in found:
            module = importlib.import_module(module_path.replace("/", "."))
            for name in re.findall(r"`(\w+)`", names):
                with self.subTest(module=module_path, name=name):
                    self.assertTrue(hasattr(module, name))

    def test_every_cited_test_exists(self) -> None:
        found = TEST.findall(FLAT)
        self.assertGreater(len(found), 15)
        for path, names in found:
            source = (ROOT / path).read_text(encoding="utf-8")
            for name in re.findall(r"`(\w+)`", names):
                with self.subTest(path=path, name=name):
                    self.assertRegex(source, rf"\n    def {name}\(self\)")

    def test_every_bare_test_name_exists(self) -> None:
        # Bullets like "... (`test_the_key_is_in_no_log_line_even_at_debug`)" with no link of their own.
        bare = set(re.findall(r"\(`(test_\w+)`\)", FLAT)) - {
            n for _, names in TEST.findall(FLAT) for n in re.findall(r"`(\w+)`", names)
        }
        self.assertTrue(bare)
        tests = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "tests").glob("test_*.py"))
        for name in bare:
            with self.subTest(name):
                self.assertRegex(tests, rf"\n    def {name}\(self\)")

    def test_quoted_values_match_the_code(self) -> None:
        ceiling = claude.ATTEMPTS * (claude.MAX_RETRIES + 1)
        quoted = [
            f"{claude.ATTEMPTS} answers (`ATTEMPTS`)",
            f"at most {claude.MAX_RETRIES} SDK retries (`MAX_RETRIES`)",
            f"so at most {ceiling} requests",
            f"at most {claude.MAX_TOKENS:,} output tokens (`MAX_TOKENS`)",
            f"a {claude.TIMEOUT_S:.0f}-second limit (`TIMEOUT_S`)",
            f"the ceiling of {ceiling} requests from row 5, each taking up to {claude.TIMEOUT_S:.0f} s",
            f"about {round(ceiling * claude.TIMEOUT_S / 60)} minutes",
            "143 official invoices (86 XRechnung + 57 ZUGFeRD)",
        ]
        for value in quoted:
            with self.subTest(value):
                self.assertIn(value, FLAT)
        official = (ROOT / "tests" / "test_prompt_official.py").read_text(encoding="utf-8")
        self.assertIn("self.assertEqual(len(self.invoices), 86 + 57)", official)

    def test_ci_never_gets_a_key(self) -> None:
        # No workflow sees the Claude key or an AWS key. Only the deploy and monitor workflows use
        # secrets, and only these: the server's address, the deploy SSH key and host key, GitHub's token.
        server = {"DEPLOY_HOST", "DEPLOY_SSH_KEY", "DEPLOY_KNOWN_HOSTS", "GITHUB_TOKEN"}
        allowed = {"deploy.yml": server, "monitor.yml": server}
        for workflow in (ROOT / ".github" / "workflows").glob("*.yml"):
            text = workflow.read_text(encoding="utf-8")
            with self.subTest(workflow.name):
                used = set(re.findall(r"secrets\.([A-Z_]+)", text))
                self.assertLessEqual(used, allowed.get(workflow.name, set()))
                self.assertNotIn("ANTHROPIC_", text)
                self.assertNotIn("AWS_", text)

    def test_the_disclaimer_stays(self) -> None:
        self.assertIn("It is not tax advice and not an archive", TEXT)


if __name__ == "__main__":
    unittest.main()
