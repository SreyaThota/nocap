"""scripts/ghcr_prune.py: which image versions are deleted, with a fake GitHub API (no network)."""

import importlib.util
import io
import unittest
import unittest.mock
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ghcr_prune", ROOT / "scripts" / "ghcr_prune.py")
assert spec and spec.loader
ghcr_prune = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ghcr_prune)


def version(n: int, *tags: str) -> dict[str, Any]:
    return {"id": n, "created_at": f"2027-01-{n:02d}T10:00:00Z", "metadata": {"container": {"tags": list(tags)}}}


class ToDeleteTest(unittest.TestCase):
    def test_keeps_the_newest_and_the_protected_commits(self) -> None:
        versions = [version(n, f"c{n}") for n in range(1, 9)]
        doomed = ghcr_prune.to_delete(versions, keep=3, protect=["c2"])
        self.assertEqual([v["id"] for v in doomed], [5, 4, 3, 1])

    def test_nothing_to_delete_when_there_are_few_versions(self) -> None:
        self.assertEqual(ghcr_prune.to_delete([version(1, "a"), version(2, "b")], keep=5, protect=[]), [])

    def test_untagged_versions_are_deleted_once_old_enough(self) -> None:
        versions = [version(1), version(2, "b"), version(3, "c")]
        self.assertEqual([v["id"] for v in ghcr_prune.to_delete(versions, keep=2, protect=[])], [1])


class PruneTest(unittest.TestCase):
    def setUp(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def api(self, method: str, path: str) -> Any:
        self.calls.append((method, path))
        return [version(n, f"c{n}") for n in range(1, 5)] if method == "GET" else None

    def test_dry_run_deletes_nothing(self) -> None:
        with redirect_stdout(io.StringIO()) as out:
            count = ghcr_prune.prune("sreyathota", 2, ["c1"], apply=False, api=self.api)
        self.assertEqual(count, 3)  # c2 in each of the three images
        self.assertTrue(all(method == "GET" for method, _ in self.calls))
        self.assertIn("would delete c2", out.getvalue())

    def test_apply_deletes_only_the_chosen_versions(self) -> None:
        with redirect_stdout(io.StringIO()):
            ghcr_prune.prune("sreyathota", 2, ["c1"], apply=True, api=self.api)
        deletes = [path for method, path in self.calls if method == "DELETE"]
        self.assertEqual(
            deletes,
            [f"/users/sreyathota/packages/container/{image}/versions/2" for image in ghcr_prune.IMAGES],
        )

    def test_keep_below_two_is_refused(self) -> None:
        with self.assertRaises(SystemExit), redirect_stdout(io.StringIO()), unittest.mock.patch("sys.stderr"):
            ghcr_prune.main(["owner", "--keep", "1"])


if __name__ == "__main__":
    unittest.main()
