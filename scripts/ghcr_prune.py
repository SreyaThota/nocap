"""Delete old image versions from GitHub's container registry, keeping what a rollback needs.

    python3 scripts/ghcr_prune.py OWNER --keep 5 --protect COMMIT [--protect COMMIT] [--apply]

Every deploy pushes three images (nocap-backend, nocap-web, nocap-validator) tagged with the
commit. Nothing removes them, so storage grows with every merge. This keeps, per image:
- the newest KEEP versions (by creation time), and
- every version tagged with a protected commit (the live one and the previous one, read from the
  server's .deployed and .deployed.previous by .github/workflows/monitor.yml),
and deletes the rest. Without --apply it only prints what it would delete.

It calls the GitHub API through the `gh` command (preinstalled on GitHub's runners), with the
token in GH_TOKEN. Run by monitor.yml once a week; it deletes only when the repository variable
GHCR_PRUNE is "apply". NOT tested against the real registry (no images exist yet).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

IMAGES = ("nocap-backend", "nocap-web", "nocap-validator")

Api = Callable[[str, str], Any]  # (method, path) -> parsed JSON (or None)


def tags_of(version: Mapping[str, Any]) -> list[str]:
    return list(version.get("metadata", {}).get("container", {}).get("tags", []))


def to_delete(versions: Sequence[Mapping[str, Any]], keep: int, protect: Iterable[str]) -> list[Mapping[str, Any]]:
    """The versions to delete: all but the newest `keep` and those tagged with a protected commit."""
    protected = set(protect)
    newest_first = sorted(versions, key=lambda v: str(v["created_at"]), reverse=True)
    return [v for v in newest_first[keep:] if not protected.intersection(tags_of(v))]


def gh_api(method: str, path: str) -> Any:
    command = ["gh", "api", "--method", method, path]
    if method == "GET":
        command += ["--paginate", "--slurp"]
    out = subprocess.run(command, capture_output=True, text=True, check=True).stdout
    if not out.strip():
        return None
    data = json.loads(out)
    if method == "GET":  # --slurp: a list of pages
        return [item for page in data for item in page]
    return data


def prune(owner: str, keep: int, protect: Sequence[str], apply: bool, api: Api = gh_api) -> int:
    """Print (and with apply, do) the deletions. Returns how many versions it deleted or would delete."""
    total = 0
    for image in IMAGES:
        base = f"/users/{owner}/packages/container/{image}/versions"
        try:
            versions = api("GET", base)
        except subprocess.CalledProcessError as exc:
            print(f"{image}: could not list versions ({exc.stderr.strip()[:200]})")
            continue
        doomed = to_delete(versions, keep, protect)
        print(f"{image}: {len(versions)} versions, {len(doomed)} to delete")
        for version in doomed:
            label = ",".join(tags_of(version)) or "untagged"
            if apply:
                api("DELETE", f"{base}/{version['id']}")
                print(f"  deleted {label}")
            else:
                print(f"  would delete {label}")
        total += len(doomed)
    return total


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("owner")
    parser.add_argument("--keep", type=int, default=5)
    parser.add_argument("--protect", action="append", default=[], help="a commit tag never to delete")
    parser.add_argument("--apply", action="store_true", help="really delete (default: only print)")
    args = parser.parse_args(argv)
    if args.keep < 2:
        parser.error("--keep must be at least 2: a rollback needs the previous version")
    prune(args.owner.lower(), args.keep, [p for p in args.protect if p], args.apply)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
