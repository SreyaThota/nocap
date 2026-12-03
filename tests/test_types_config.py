"""mypy stays strict, checks every Python file outside tests/, and every ignore says why.

The `types` job in .github/workflows/ci.yml runs plain `mypy` in backend/, so what it checks is
whatever backend/pyproject.toml says. These tests make that config hard to weaken by accident:
- `strict = true` stays on (it also turns on warn_unused_ignores, so a stale ignore fails mypy);
- every committed .py file outside tests/ is in `files`, so a new script can't escape the check;
- every `# type: ignore` names its error code and has a reason (same line, or a comment line above it
  or above a block of ignored lines), like the `--ignore-vuln` rule in the audit job.
tests/ itself is not type-checked yet (about 190 strict errors, mostly JSON read as plain dicts).

Needs PyYAML (backend/requirements-dev.lock); skipped (not passed) without it. CI fails on any skip
(tests/ci.py).
"""

import re
import subprocess
import tomllib
import unittest
from pathlib import Path, PurePosixPath

try:
    import yaml
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the locked dependencies (make venv): {exc}") from exc

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
IGNORE = re.compile(r"#\s*type:\s*ignore(?P<code>\[[\w,\s-]+\])?(?P<rest>.*)$")


def mypy_config() -> dict:
    with (BACKEND / "pyproject.toml").open("rb") as f:
        return tomllib.load(f)["tool"]["mypy"]


def checked_paths() -> list[PurePosixPath]:
    """The `files` entries as repo-relative paths (mypy runs in backend/)."""
    return [PurePosixPath((BACKEND / entry).resolve().relative_to(ROOT).as_posix()) for entry in mypy_config()["files"]]


def committed_python_files() -> list[PurePosixPath]:
    listed = subprocess.run(["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True, check=True)
    return [PurePosixPath(line) for line in listed.stdout.splitlines()]


def ignores_without_reason(source: str) -> list[int]:
    """Line numbers of `# type: ignore` without an error code, or without a reason next to or above it."""
    lines = source.splitlines()
    bad = []
    for number, line in enumerate(lines, start=1):
        found = IGNORE.search(line)
        if not found:
            continue
        reason_after = re.match(r"\s*#\s*\S", found["rest"])
        above = number - 2  # index of the line above; one comment may cover a block of ignored lines
        while above >= 0 and IGNORE.search(lines[above]):
            above -= 1
        reason_above = above >= 0 and lines[above].lstrip().startswith("#")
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

    def test_every_python_file_outside_tests_is_checked(self) -> None:
        checked = checked_paths()
        for path in checked:
            self.assertTrue((ROOT / path).exists(), f"mypy `files` entry does not exist: {path}")
        missing = [
            str(path)
            for path in committed_python_files()
            if path.parts[0] != "tests" and not any(path == c or c in path.parents for c in checked)
        ]
        self.assertEqual(missing, [], "add these to [tool.mypy] files in backend/pyproject.toml")

    def test_every_type_ignore_has_a_code_and_a_reason(self) -> None:
        bad = {}
        for path in committed_python_files():
            if path.parts[0] != "tests" and (lines := ignores_without_reason((ROOT / path).read_text("utf-8"))):
                bad[str(path)] = lines
        self.assertEqual(bad, {})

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


if __name__ == "__main__":
    unittest.main()
