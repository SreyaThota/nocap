"""Dependabot keeps the GitHub Actions current, and every action stays pinned so it can.

Reads .github/dependabot.yml: weekly updates for `github-actions` and the validator's base images
(`docker`, digest moves only, no major version). Python packages are left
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
from typing import Any

try:
    import yaml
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

    def update(self, ecosystem: str) -> dict[str, Any]:
        [entry] = [u for u in self.config["updates"] if u["package-ecosystem"] == ecosystem]
        found: dict[str, Any] = entry
        return found

    def test_weekly_github_actions_and_base_images_only(self) -> None:
        self.assertEqual(self.config["version"], 2)
        ecosystems = sorted(u["package-ecosystem"] for u in self.config["updates"])
        self.assertEqual(ecosystems, ["docker", "docker-compose", "github-actions"])
        actions = self.update("github-actions")
        self.assertEqual(actions["directory"], "/")
        self.assertEqual(actions["schedule"]["interval"], "weekly")
        self.assertEqual(actions["commit-message"]["prefix"], "ci")

    def test_base_images_weekly_in_one_pull_request_never_a_major_version(self) -> None:
        docker = self.update("docker")
        self.assertEqual(docker["directories"], ["/validator", "/backend", "/frontend"])
        for folder in docker["directories"]:
            self.assertTrue((ROOT / folder.lstrip("/") / "Dockerfile").is_file())
        self.assertEqual(docker["schedule"]["interval"], "weekly")
        self.assertEqual(docker["groups"], {"base-images": {"patterns": ["*"]}})  # one PR a week
        # Java 17 -> 21 changes the runtime KoSIT runs on: a task of its own, never a Dependabot bump. The
        # same for Python 3.12 -> 3.13, which Dependabot calls a minor update.
        self.assertEqual(
            docker["ignore"],
            [
                {"dependency-name": "*", "update-types": ["version-update:semver-major"]},
                {"dependency-name": "python", "update-types": ["version-update:semver-minor"]},
            ],
        )
        self.assertEqual(docker["commit-message"]["prefix"], "build")

    def test_the_compose_database_moves_the_same_way_and_our_own_images_are_left_alone(self) -> None:
        compose = self.update("docker-compose")
        self.assertEqual((compose["directory"], compose["schedule"]["interval"]), ("/", "weekly"))
        self.assertTrue((ROOT / "docker-compose.yml").is_file())
        self.assertEqual(
            compose["ignore"],
            [
                {"dependency-name": "nocap-*"},
                {"dependency-name": "postgres", "update-types": ["version-update:semver-major"]},
            ],
        )
        self.assertEqual(compose["commit-message"]["prefix"], "build")

    def test_every_base_image_is_pinned_by_tag_and_digest(self) -> None:
        dockerfile = (ROOT / "validator" / "Dockerfile").read_text(encoding="utf-8")
        froms = [line for line in dockerfile.splitlines() if line.startswith("FROM ")]
        self.assertEqual(len(froms), 3)  # fetch, runner build, runtime
        for line in froms:
            with self.subTest(line):  # the tag tells Dependabot what to follow, the digest what we run
                self.assertRegex(line, r"^FROM [\w./-]+:[\w.-]+@sha256:[0-9a-f]{64}( AS \w+)?$")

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
