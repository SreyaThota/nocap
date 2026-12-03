"""Builds the broken test invoices in data/broken from official KoSIT samples.

Every case in cases.json takes one official sample from data/samples and applies small text
edits (find -> replace). Each `find` must occur exactly once, so an edit can never silently hit
the wrong element. A `"\\n"` in find/replace stands for the source file's own line ending
(the official samples use CRLF). Cases with `content` instead of `source` are synthetic files.

    python data/broken/generate.py          # (re)write data/broken/*.xml
    python data/broken/generate.py --check  # exit 1 if a committed file differs (used by tests)

Standard library only.
"""

import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SAMPLES = HERE.parent / "samples"


def load_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))["cases"]
    return cases


def build(case: dict[str, Any]) -> bytes:
    if "content" in case:
        content: str = case["content"]
        return content.encode("utf-8")
    data: bytes = (SAMPLES / case["source"]).read_bytes()
    eol = "\r\n" if b"\r\n" in data else "\n"
    for edit in case["edits"]:
        find: bytes = edit["find"].replace("\n", eol).encode("utf-8")
        replace: bytes = edit["replace"].replace("\n", eol).encode("utf-8")
        count = data.count(find)
        if count != 1:
            raise ValueError(f"{case['id']}: expected 1 match for {edit['find']!r}, found {count}")
        data = data.replace(find, replace)
    return data


def main(argv: list[str]) -> int:
    check = "--check" in argv
    stale = []
    for case in load_cases():
        path = HERE / f"{case['id']}.xml"
        data = build(case)
        if check:
            if not path.exists() or path.read_bytes() != data:
                stale.append(path.name)
        else:
            path.write_bytes(data)
    if stale:
        print("out of date, run python data/broken/generate.py:", ", ".join(stale))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
