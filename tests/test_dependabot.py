"""Dependabot keeps the GitHub Actions current, and every action stays pinned so it can.

Reads .github/dependabot.yml: weekly updates for `github-actions` only. Python packages are left
out on purpose (the reason is written in the file): Dependabot would not re-run pip-compile for
our pyproject.toml -> *.lock layout, so the hashed locks would go stale.

Then reads every workflow: each `uses:` must be `owner/repo@<full 40-character commit SHA> # v<version>`.
A tag can be moved to other code, a commit cannot; and Dependabot updates the SHA and the version
comment together only when both are there.

Needs PyYAML (backend/requirements-dev.lock); skipped (not passed) without it. CI fails on any skip
(tests/ci.py).
"""

import re
import unittest
from pathlib import Path

try:
    import yaml  # type: ignore[import-untyped]  # no hints in PyYAML; types-PyYAML not locked
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the locked dependencies (make venv): {exc}") from exc

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / ".github" / "dependabot.yml"
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))

PINNED = re.compile(r"uses:[ \t]+[\w.-]+/[\w./-]+@[0-9a-f]{40}[ \t]+#[ \t]*v\d+(\.\d+)*[ \t]*$")


def unpinned(workflow: str) -> list[str]:
    """The `uses:` lines in `workflow` that are not pinned to a full SHA with a `# vX.Y.Z` comment."""
    lines = [line.strip().removeprefix("- ") for line in workflow.splitlines()]
    return [line for line in lines if line.startswith("uses:") and not PINNED.fullmatch(line)]


class DependabotConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        self.config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))

    def test_weekly_github_actions_updates_only(self) -> None:
        self.assertEqual(self.config["version"], 2)
        [update] = self.config["updates"]
        self.assertEqual(update["package-ecosystem"], "github-actions")
        self.assertEqual(update["directory"], "/")
        self.assertEqual(update["schedule"]["interval"], "weekly")
        self.assertEqual(update["commit-message"]["prefix"], "ci")

    def test_says_why_python_packages_are_left_out(self) -> None:
        text = CONFIG.read_text(encoding="utf-8")
        self.assertNotIn("package-ecosystem: pip", text)
        self.assertIn("NOT updated here, on purpose", text)
        self.assertIn("audit", text)  # what still catches a vulnerable package


class ActionsArePinnedTest(unittest.TestCase):
    def test_there_are_workflows_to_check(self) -> None:
        self.assertTrue(WORKFLOWS)

    def test_every_action_is_pinned_to_a_sha_with_its_version(self) -> None:
        for workflow in WORKFLOWS:
            with self.subTest(workflow.name):
                text = workflow.read_text(encoding="utf-8")
                self.assertIn("uses:", text)
                self.assertEqual(unpinned(text), [])

    def test_a_tag_a_short_sha_or_a_missing_version_is_caught(self) -> None:
        sha = "3d3c42e5aac5ba805825da76410c181273ba90b1"
        good = f"      - uses: actions/checkout@{sha} # v7.0.1\n"
        self.assertEqual(unpinned(good), [])
        for bad in [
            "      - uses: actions/checkout@v7\n",
            f"      - uses: actions/checkout@{sha[:12]} # v7.0.1\n",
            f"      - uses: actions/checkout@{sha}\n",
            f"        uses: actions/cache@{sha} # latest\n",
        ]:
            with self.subTest(bad.strip()):
                self.assertEqual(len(unpinned(bad)), 1)


if __name__ == "__main__":
    unittest.main()
