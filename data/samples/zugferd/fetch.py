"""Downloads the pinned ZUGFeRD / Factur-X samples listed in manifest.json.

The samples are not committed: FeRD publishes its package without a licence, so the public repo
must not redistribute it. Instead every file is pinned by URL + SHA-256 and downloaded into
data/samples/zugferd/files/ (git-ignored). A file whose checksum differs is rejected, so the
tests always see exactly the bytes recorded here.

    python data/samples/zugferd/fetch.py          # download what is missing, verify everything
    python data/samples/zugferd/fetch.py --check  # no network; exit 1 if anything is missing or changed

Standard library only.
"""

import hashlib
import json
import shutil
import sys
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
FILES = HERE / "files"
DOWNLOADS = FILES / "_downloads"
TIMEOUT_S = 60
ATTEMPTS = 3
EXTRACTED_MARKER = ".extracted-sha256"


def load_manifest() -> list[dict[str, Any]]:
    sources: list[dict[str, Any]] = json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))["sources"]
    return sources


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def is_verified(path: Path, source: dict[str, Any]) -> bool:
    return path.is_file() and sha256_of(path) == source["sha256"]


def download(source: dict[str, Any], target: Path) -> None:
    """Download to a temporary name, verify, then rename, so a half-written file never counts."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    request = urllib.request.Request(source["url"], headers={"User-Agent": "nocap-sample-fetch"})
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response, partial.open("wb") as out:
                shutil.copyfileobj(response, out)
            break
        except OSError as error:
            if attempt == ATTEMPTS:
                raise RuntimeError(f"{source['id']}: download failed after {ATTEMPTS} attempts: {error}")
            time.sleep(2 * attempt)
    actual = sha256_of(partial)
    if actual != source["sha256"]:
        partial.unlink()
        raise RuntimeError(f"{source['id']}: SHA-256 mismatch, expected {source['sha256']}, got {actual}")
    partial.replace(target)


def extract(source: dict[str, Any], archive: Path) -> None:
    dest = FILES / source["dest"]
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    with zipfile.ZipFile(archive) as z:
        for member in z.infolist():
            # zipfile already drops "../" and absolute paths; check again, the archive is external input.
            if not (dest / member.filename).resolve().is_relative_to(dest.resolve()):
                raise RuntimeError(f"{source['id']}: refusing path outside target: {member.filename}")
            z.extract(member, dest)
    (dest / EXTRACTED_MARKER).write_text(source["sha256"], encoding="ascii")


def zip_path(source: dict[str, Any]) -> Path:
    return DOWNLOADS / f"{source['id']}.zip"


def is_extracted(source: dict[str, Any]) -> bool:
    marker: Path = FILES / source["dest"] / EXTRACTED_MARKER
    return marker.is_file() and marker.read_text(encoding="ascii") == source["sha256"]


def problems() -> list[str]:
    """What is missing or changed, without touching the network."""
    found = []
    for source in load_manifest():
        if source["kind"] == "zip":
            if not is_verified(zip_path(source), source):
                found.append(f"{source['id']}: archive missing or changed")
            elif not is_extracted(source):
                found.append(f"{source['id']}: not extracted")
        elif not is_verified(FILES / source["dest"], source):
            found.append(f"{source['id']}: file missing or changed")
    return found


def fetch() -> None:
    for source in load_manifest():
        if source["kind"] == "zip":
            archive = zip_path(source)
            if not is_verified(archive, source):
                print(f"download {source['id']}")
                download(source, archive)
            if not is_extracted(source):
                print(f"extract  {source['id']} -> files/{source['dest']}")
                extract(source, archive)
        else:
            target = FILES / source["dest"]
            if not is_verified(target, source):
                print(f"download {source['id']}")
                download(source, target)
    print(f"ok: {len(load_manifest())} sources verified in {FILES}")


def main(argv: list[str]) -> int:
    if argv == ["--check"]:
        found = problems()
        for line in found:
            print(line)
        if not found:
            print("ok")
        return 1 if found else 0
    if argv:
        print(__doc__)
        return 2
    try:
        fetch()
    except RuntimeError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
