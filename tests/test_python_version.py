"""Fails when the tests run on a Python the project does not support.

backend/pyproject.toml says which Python the project needs (`requires-python`); the lock file and
CI use exactly that version. A run on any other Python can be green and still prove nothing about
what ships, and for days nobody noticed the local test venv was 3.13. This test makes such a run
red, with a message that says what to do.

The specifier is read with a small parser for the operators below. Anything it can't read fails
too, so editing `requires-python` can never switch the check off by accident. Standard library only.
"""

import operator
import re
import sys
import tomllib
import unittest
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

OPERATORS: dict[str, Callable[[tuple[int, ...], tuple[int, ...]], bool]] = {
    ">=": operator.ge,
    "<=": operator.le,
    "==": operator.eq,
    "!=": operator.ne,
    ">": operator.gt,
    "<": operator.lt,
}
CLAUSE = re.compile(r"(>=|<=|==|!=|>|<)\s*(\d+(?:\.\d+){1,2})")


def required() -> str:
    with (ROOT / "backend" / "pyproject.toml").open("rb") as f:
        return str(tomllib.load(f)["project"]["requires-python"])


def allows(spec: str, version: tuple[int, ...]) -> bool:
    """True if `version` (major, minor, micro) meets every comma-separated clause of `spec`.

    Both versions are padded with zeros to the same length before comparing, as PEP 440 (and so
    pip) reads them: "3.12" means 3.12.0, so "<3.13" refuses 3.13.1 and "==3.12" refuses 3.12.15.
    """
    for clause in spec.split(","):
        match = CLAUSE.fullmatch(clause.strip())
        if match is None:
            raise ValueError(f"cannot read requires-python clause {clause!r} in {spec!r}")
        bound = tuple(int(part) for part in match[2].split("."))
        width = max(len(bound), len(version))
        padded = tuple(version) + (0,) * (width - len(version))
        if not OPERATORS[match[1]](padded, bound + (0,) * (width - len(bound))):
            return False
    return True


def wrong_python(version: tuple[int, ...], spec: str) -> str:
    running = ".".join(str(part) for part in version[:3])
    return (
        f"tests ran on Python {running}, the project needs {spec} (backend/pyproject.toml): "
        "make the venv again as in docs/FIRST_RUN.md, 'Set up once'"
    )


class ThisPythonTest(unittest.TestCase):
    def test_the_tests_run_on_the_python_the_project_requires(self) -> None:
        spec = required()
        version = tuple(sys.version_info[:3])
        self.assertTrue(allows(spec, version), wrong_python(version, spec))


class AllowsTest(unittest.TestCase):
    SPEC = ">=3.12,<3.13"

    def test_the_project_spec_is_the_one_checked_here(self) -> None:
        # If pyproject changes, the cases below should be looked at again.
        self.assertEqual(required(), self.SPEC)

    def test_every_3_12_is_allowed(self) -> None:
        for version in [(3, 12, 0), (3, 12, 15), (3, 12, 99)]:
            self.assertTrue(allows(self.SPEC, version), version)

    def test_other_versions_are_refused(self) -> None:
        for version in [(3, 11, 9), (3, 13, 0), (3, 13, 1), (3, 14, 0), (2, 7, 18)]:
            self.assertFalse(allows(self.SPEC, version), version)

    def test_each_operator(self) -> None:
        # A short bound means .0 (PEP 440), not "any 3.12": "==3.12" is 3.12.0 only.
        v = (3, 12, 15)
        self.assertFalse(allows("==3.12", v))
        self.assertTrue(allows("==3.12.15", v))
        self.assertFalse(allows("==3.12.14", v))
        self.assertTrue(allows("!=3.12", v))
        self.assertFalse(allows("!=3.12.15", v))
        self.assertTrue(allows("!=3.12.14", v))
        self.assertFalse(allows("<=3.12", v))
        self.assertTrue(allows("<=3.12.15", v))
        self.assertFalse(allows("<3.12.15", v))
        self.assertTrue(allows("<3.13", v))
        self.assertTrue(allows(">3.12", v))
        self.assertTrue(allows(">3.12.14", v))
        self.assertFalse(allows(">3.12.15", v))
        self.assertTrue(allows(">=3.12", (3, 12, 0)))
        self.assertTrue(allows("==3.12", (3, 12, 0)))

    def test_a_spec_it_cannot_read_fails_instead_of_passing(self) -> None:
        for spec in ["~=3.12", ">=3", "3.12", "", ">=3.12,", ">=3.12.*", ">= 3.12 or <3.11"]:
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                allows(spec, (3, 12, 15))

    def test_the_message_says_what_ran_what_is_needed_and_what_to_do(self) -> None:
        self.assertEqual(
            wrong_python((3, 13, 1), self.SPEC),
            "tests ran on Python 3.13.1, the project needs >=3.12,<3.13 (backend/pyproject.toml): "
            "make the venv again as in docs/FIRST_RUN.md, 'Set up once'",
        )

    def test_the_section_the_message_points_to_exists(self) -> None:
        first_run = (ROOT / "docs" / "FIRST_RUN.md").read_text(encoding="utf-8")
        self.assertIn("\n## Set up once", first_run)


if __name__ == "__main__":
    unittest.main()
