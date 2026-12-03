"""mypy stays strict, checks every Python file, and every ignore says why.

The `types` job in .github/workflows/ci.yml runs plain `mypy` in backend/, so what it checks is
whatever backend/pyproject.toml says. These tests make that config hard to weaken by accident:
- `strict = true` stays on (it also turns on warn_unused_ignores, so a stale ignore fails mypy);
- every committed .py file is in `files`, so a new script or test module can't escape the check;
- the only exceptions are the test modules in NOT_YET_TYPED, one `exclude` line each. That list may only
  shrink: delete a name here and in backend/pyproject.toml once its module is clean. A new test module is
  born typed. Adding a name back needs this file changed, with the reason in the commit;
- no checked test imports a not-yet-typed one (mypy would follow the import and report its errors);
- every `# type: ignore` names its error code and has a reason (same line, or a comment line above it
  or above a block of ignored lines), like the `--ignore-vuln` rule in the audit job.

Needs PyYAML (backend/requirements-dev.lock); skipped (not passed) without it. CI fails on any skip
(tests/ci.py).
"""

import io
import re
import subprocess
import tokenize
import tomllib
import unittest
from pathlib import Path, PurePosixPath
from typing import Any

try:
    import yaml  # type: ignore[import-untyped]  # no hints in PyYAML; types-PyYAML not locked
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the locked dependencies (make venv): {exc}") from exc

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
# Test modules mypy does not check yet (P2-64 started tests/ with 212 strict errors; 124 are left in these).
NOT_YET_TYPED = [
    "test_api_off",
    "test_cii",
    "test_evaluation",
    "test_explanation",
    "test_formats",
    "test_headline",
    "test_hints",
    "test_problem_doc",
    "test_prompt_official",
    "test_rule_texts",
    "test_samples",
    "test_validator",
    "test_zugferd_samples",
]
# An exclude entry is the regex '^\.\./tests/test_x\.py$' (one file), matched here as literal text.
EXCLUDE_ONE_TEST = re.compile(re.escape(r"^\.\./tests/") + r"(?P<module>test_\w+)" + re.escape(r"\.py$"))
IGNORE = re.compile(r"#\s*type:\s*ignore(?P<code>\[[\w,\s-]+\])?(?P<rest>.*)$")


def mypy_config() -> dict[str, Any]:
    with (BACKEND / "pyproject.toml").open("rb") as f:
        config: dict[str, Any] = tomllib.load(f)["tool"]["mypy"]
    return config


def checked_paths() -> list[PurePosixPath]:
    """The `files` entries as repo-relative paths (mypy runs in backend/)."""
    return [PurePosixPath((BACKEND / entry).resolve().relative_to(ROOT).as_posix()) for entry in mypy_config()["files"]]


def excluded_modules() -> list[str]:
    """Test module names in `exclude`; fails on any pattern that is not exactly one tests/ file."""
    modules = []
    for pattern in mypy_config().get("exclude", []):
        found = EXCLUDE_ONE_TEST.fullmatch(pattern)
        assert found, rf"exclude may only name one test module, like '^\.\./tests/test_x\.py$': {pattern}"
        modules.append(found["module"])
    return modules


def committed_python_files() -> list[PurePosixPath]:
    listed = subprocess.run(["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True, check=True)
    return [PurePosixPath(line) for line in listed.stdout.splitlines()]


def checked_python_files() -> list[PurePosixPath]:
    not_yet = {f"tests/{module}.py" for module in NOT_YET_TYPED}
    return [path for path in committed_python_files() if str(path) not in not_yet]


def imported_test_modules(source: str) -> set[str]:
    """Names of tests/ modules this source imports (also inside functions)."""
    names = set(re.findall(r"^\s*(?:from|import) (test_\w+|ci)\b", source, re.MULTILINE))
    return {name for name in names if (ROOT / "tests" / f"{name}.py").exists()}


def ignores_without_reason(source: str) -> list[int]:
    """Line numbers of `# type: ignore` without an error code, or without a reason next to or above it."""
    lines = source.splitlines()
    # Real comments only: an ignore written inside a string or docstring is text, not an ignore.
    comments = {
        token.start[0]: token.string
        for token in tokenize.generate_tokens(io.StringIO(source).readline)
        if token.type == tokenize.COMMENT
    }
    ignores = {number: found for number, text in comments.items() if (found := IGNORE.search(text))}
    bad = []
    for number, found in sorted(ignores.items()):
        reason_after = re.match(r"\s*#\s*\S", found["rest"])
        above = number - 1  # one comment line may cover a block of ignored lines
        while above in ignores:
            above -= 1
        reason_above = above >= 1 and lines[above - 1].lstrip().startswith("#")
        if not found["code"] or not (reason_after or reason_above):
            bad.append(number)
    return bad


class TypesConfigTest(unittest.TestCase):
    def test_mypy_is_strict_on_the_project_python(self) -> None:
        config = mypy_config()
        self.assertIs(config["strict"], True)
        self.assertEqual(config["python_version"], "3.12")
        for weakening in ["ignore_errors", "allow_untyped_defs", "ignore_missing_imports", "disable_error_code"]:
            self.assertNotIn(weakening, config)
            for override in config.get("overrides", []):
                self.assertNotIn(weakening, override)

    def test_ci_runs_mypy_with_the_config_and_nothing_else(self) -> None:
        workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
        job = workflow["jobs"]["types"]
        self.assertNotIn("continue-on-error", job)
        step = next(step for step in job["steps"] if "mypy" in step.get("run", ""))
        self.assertEqual(step["working-directory"], "backend")
        self.assertEqual(step["run"].strip(), "../.venv/bin/mypy")

    def test_every_python_file_is_checked(self) -> None:
        checked = checked_paths()
        for path in checked:
            self.assertTrue((ROOT / path).exists(), f"mypy `files` entry does not exist: {path}")
        missing = [
            str(path) for path in committed_python_files() if not any(path == c or c in path.parents for c in checked)
        ]
        self.assertEqual(missing, [], "add these to [tool.mypy] files in backend/pyproject.toml")

    def test_only_the_not_yet_typed_test_modules_are_excluded(self) -> None:
        self.assertEqual(excluded_modules(), NOT_YET_TYPED, "exclude and NOT_YET_TYPED must list the same modules")
        self.assertEqual(NOT_YET_TYPED, sorted(set(NOT_YET_TYPED)))
        for module in NOT_YET_TYPED:
            self.assertTrue((ROOT / "tests" / f"{module}.py").exists(), f"{module} is gone: delete its line")

    def test_no_checked_test_imports_a_not_yet_typed_one(self) -> None:
        bad = {}
        for path in checked_python_files():
            if path.parts[0] == "tests":
                imported = imported_test_modules((ROOT / path).read_text("utf-8")) & set(NOT_YET_TYPED)
                if imported:
                    bad[str(path)] = sorted(imported)
        self.assertEqual(bad, {}, "type these modules first (or move the shared helper into a typed one)")

    def test_every_type_ignore_has_a_code_and_a_reason(self) -> None:
        bad = {}
        for path in checked_python_files():
            if lines := ignores_without_reason((ROOT / path).read_text("utf-8")):
                bad[str(path)] = lines
        self.assertEqual(bad, {})

    def test_the_exclude_check_accepts_one_test_file_only(self) -> None:
        one = EXCLUDE_ONE_TEST.fullmatch(r"^\.\./tests/test_cii\.py$")
        assert one is not None
        self.assertEqual(one["module"], "test_cii")
        for pattern in [r"^\.\./tests/", r"^\.\./tests/test_.*\.py$", "test_cii", r"\.\./tests/test_cii\.py"]:
            self.assertIsNone(EXCLUDE_ONE_TEST.fullmatch(pattern), pattern)

    def test_the_import_check_sees_imports_inside_functions(self) -> None:
        source = "import ci\nfrom test_ubl import EXPECTED\n\ndef f() -> None:\n    from test_rule_map import RULES\n"
        self.assertEqual(imported_test_modules(source), {"ci", "test_ubl", "test_rule_map"})
        self.assertEqual(imported_test_modules("from test_nothing_here import x\nimport cider\n"), set())

    def test_the_reason_check_catches_a_bare_or_unexplained_ignore(self) -> None:
        bare = "import a  # type: ignore\n"
        no_reason = "import a  # type: ignore[import-untyped]\n"
        self.assertEqual(ignores_without_reason(bare), [1])
        self.assertEqual(ignores_without_reason("# no stubs\n" + bare), [2])
        self.assertEqual(ignores_without_reason(no_reason), [1])
        self.assertEqual(ignores_without_reason("x = 1\n" + no_reason + no_reason), [2, 3])
        self.assertEqual(ignores_without_reason("import a  # type: ignore[import-untyped]  # no stubs\n"), [])
        self.assertEqual(ignores_without_reason("# no stubs\n" + no_reason), [])
        self.assertEqual(ignores_without_reason("# no stubs for either\n" + no_reason + no_reason), [])
        self.assertEqual(ignores_without_reason('text = "a  # type: ignore"\n"""# type: ignore"""\n'), [])


if __name__ == "__main__":
    unittest.main()
