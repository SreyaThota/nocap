"""The pin table in validator/README.md names exactly the base images validator/Dockerfile uses.

Dependabot's docker updates change only the `FROM` line. Without this test such a PR is green
while the README still names the old tag and digest, and the docs lie about what is pinned.
Here both directions are checked: every `FROM image:tag@sha256:...` has a README row with the same
tag and the full digest, and every base-image row in the table is still used by a `FROM`.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = ROOT / "validator" / "Dockerfile"
README = ROOT / "validator" / "README.md"

FROM = re.compile(r"^FROM\s+(\S+?)@(sha256:[0-9a-f]{64})(?:\s+AS\s+\S+)?\s*$", re.IGNORECASE)
# | Component | Version | SHA-256 | Source | Licence | - base-image rows carry `sha256:<digest>`
ROW = re.compile(r"^\|[^|]*\|\s*([^|\s]+)\s*\|\s*`(sha256:[0-9a-f]+)`")


def dockerfile_pins(text: str) -> set[tuple[str, str]]:
    """(image:tag, sha256:digest) of every FROM line; a FROM without a full digest fails."""
    pins = set()
    for line in text.splitlines():
        if line.upper().startswith("FROM "):
            match = FROM.match(line)
            if match is None:
                raise AssertionError(f"FROM line is not pinned to tag@sha256 digest: {line!r}")
            pins.add((match[1], match[2]))
    return pins


def readme_pins(text: str) -> set[tuple[str, str]]:
    """(version, sha256:digest) of every pin-table row whose SHA-256 cell is an image digest."""
    return {(m[1], m[2]) for line in text.splitlines() if (m := ROW.match(line))}


class ValidatorPinsTest(unittest.TestCase):
    def test_readme_pin_table_matches_every_from_line(self) -> None:
        in_dockerfile = dockerfile_pins(DOCKERFILE.read_text(encoding="utf-8"))
        in_readme = readme_pins(README.read_text(encoding="utf-8"))
        self.assertEqual(
            len(in_dockerfile),
            3,
            "validator/Dockerfile: expected fetch, runner build and runtime stage",
        )
        self.assertEqual(
            in_dockerfile - in_readme,
            set(),
            "in validator/Dockerfile but not in the README pin table",
        )
        self.assertEqual(
            in_readme - in_dockerfile,
            set(),
            "in the README pin table but no longer in validator/Dockerfile",
        )

    def test_a_dockerfile_only_bump_is_caught(self) -> None:
        # What a Dependabot docker PR does: change the FROM line, leave the README alone.
        dockerfile = DOCKERFILE.read_text(encoding="utf-8")
        [(image, digest)] = [p for p in dockerfile_pins(dockerfile) if p[0].startswith("alpine:")]
        bumped = dockerfile.replace(f"{image}@{digest}", f"alpine:9.99@sha256:{'0' * 64}")
        in_readme = readme_pins(README.read_text(encoding="utf-8"))
        self.assertNotEqual(dockerfile_pins(bumped), in_readme)

    def test_unpinned_from_line_is_rejected(self) -> None:
        with self.assertRaisesRegex(AssertionError, "not pinned"):
            dockerfile_pins("FROM alpine:3.24 AS fetch\n")
