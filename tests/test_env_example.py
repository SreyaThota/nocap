"""Checks that .env.example lists every environment variable the backend reads.

Its header promises that, and a stranger setting NoCap up has only that file to go by. The
backend reads variables in one way only (`env.get("NAME", ...)` on a Mapping that defaults to
os.environ), so a text scan of backend/ finds them all.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
READ = re.compile(r"""env\.get\(\s*["']([A-Z][A-Z0-9_]*)["']""")
LISTED = re.compile(r"^([A-Z][A-Z0-9_]*)=", re.MULTILINE)


def read_by_backend() -> set[str]:
    names: set[str] = set()
    for path in (ROOT / "backend").rglob("*.py"):
        names |= set(READ.findall(path.read_text(encoding="utf-8")))
    return names


def listed_in_example() -> list[str]:
    return LISTED.findall((ROOT / ".env.example").read_text(encoding="utf-8"))


class EnvExampleTest(unittest.TestCase):
    def test_the_scan_finds_the_known_variables(self) -> None:
        # Guards the scan itself: if the regex broke, the next test would pass on an empty set.
        self.assertTrue(
            {"ANTHROPIC_API_KEY", "NOCAP_MODEL", "NOCAP_EXPLANATION_CACHE"}
            <= read_by_backend()
        )

    def test_every_variable_the_backend_reads_is_listed(self) -> None:
        missing = read_by_backend() - set(listed_in_example())
        self.assertEqual(missing, set(), f"add to .env.example: {sorted(missing)}")

    def test_no_variable_is_listed_twice(self) -> None:
        names = listed_in_example()
        self.assertEqual(len(names), len(set(names)))

    def test_no_value_looks_like_a_real_key(self) -> None:
        self.assertNotRegex(
            (ROOT / ".env.example").read_text(encoding="utf-8"), r"sk-ant-"
        )


if __name__ == "__main__":
    unittest.main()
