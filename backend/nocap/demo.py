"""docs/DEMO.md: three files through the terminal check, so the demo can be rehearsed before the web app exists.

Why it exists: Sreya has to show and explain the engine in an interview with only a terminal. The
page shows the exact command, the (trimmed) JSON it prints and one plain sentence per file on what
the screen will show. The JSON is not copied by hand: this module runs `nocap.result.main`, the same
function the command runs, with the API off and a fixed day, so the output is the same every time.

    cd backend && python -m nocap.demo ../docs/DEMO.md      (Docker running: asks the real KoSIT)

tests/test_demo.py rebuilds the page from recorded KoSIT reports (no Docker) and fails if it differs
from the committed docs/DEMO.md, or if a file no longer ends with the outcome its sentence describes.
"""

from __future__ import annotations

import io
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nocap import result
from nocap.cli import Parser, missing_folder, parse, refuse
from nocap.result import Validate, validate_with_kosit

ROOT = Path(__file__).resolve().parents[2]
DAY = "2026-12-02"  # fixed, so the page doesn't change with the date (hints depend on the day)


@dataclass(frozen=True)
class DemoFile:
    path: str  # relative to the repository root, with forward slashes
    title: str
    outcome: str  # what validation.outcome must be, or the sentence is wrong
    invalid_reason: str | None
    sentence: str  # what the screen will show, in plain words


FILES = (
    DemoFile(
        path="data/samples/xrechnung/standard/01.01a-INVOICE_ubl.xml",
        title="An official XRechnung sample (green)",
        outcome="valid",
        invalid_reason=None,
        sentence=(
            "Green: KoSIT accepts the file, there is no error to explain, and the one information "
            "message (BR-DE-TMP-32) is listed but does not change the colour."
        ),
    ),
    DemoFile(
        path="data/broken/ubl-no-seller-city.xml",
        title="The same sample with the seller's city removed (red, VAT-relevant)",
        outcome="invalid",
        invalid_reason="vat_relevant_rule_error",
        sentence=(
            "Red: KoSIT rejects the file for BR-DE-3 (seller city, BT-37 missing). With the API off "
            "and no written explanation checked yet, the error is shown with KoSIT's own message."
        ),
    ),
    DemoFile(
        path="data/samples/zugferd/files/corpus/MINIMUM/zugferd_2p1_MINIMUM_Rechnung.pdf",
        title="A ZUGFeRD MINIMUM PDF (red, not an e-invoice)",
        outcome="invalid",
        invalid_reason="profile_not_allowed",
        sentence=(
            "Red without asking KoSIT: the profile is MINIMUM, which is not a valid e-invoice format, "
            "and the invoice summary from the XML helps the user ask the sender for a real one."
        ),
    ),
)

TRIMMED = (
    "Trimmed for reading: the file's size and hash, the customization id, the validator versions "
    "and scenario, and each finding's id, step, location and business terms are left out. "
    "Everything else is printed exactly as the command prints it."
)


def run(demo: DemoFile, validate: Validate = validate_with_kosit) -> dict[str, Any]:
    """The JSON `python -m nocap.result FILE --day DAY` prints with the API off."""
    out, err = io.StringIO(), io.StringIO()
    code = result.main([str(ROOT / demo.path), "--day", DAY], {}, validate=validate, out=out, err=err)
    if code != 0:
        raise RuntimeError(f"{demo.path}: exit {code}: {err.getvalue().strip()}")
    body: dict[str, Any] = json.loads(out.getvalue())
    validation = body["validation"]
    if (validation["outcome"], validation["invalid_reason"]) != (demo.outcome, demo.invalid_reason):
        raise ValueError(
            f"{demo.path}: outcome {validation['outcome']}/{validation['invalid_reason']}, "
            f"but its sentence describes {demo.outcome}/{demo.invalid_reason}"
        )
    # The sentences say errors are shown with KoSIT's message: true only while nothing is ticked.
    shown = {f["rule_id"]: (f["explanation"] or {}).get("status") for f in body["findings"]}
    explained = [rule for rule, status in shown.items() if status not in (None, "unavailable")]
    if explained:
        raise ValueError(
            f"{demo.path}: {', '.join(explained)} now has an explanation, but the page says the error "
            "is shown with KoSIT's own message: update the sentence"
        )
    return body


def trim(body: dict[str, Any]) -> dict[str, Any]:
    fmt, validation = body["format"], body["validation"]
    return {
        "file": {"name": body["file"]["name"], "media_type": body["file"]["media_type"]},
        "format": {k: fmt[k] for k in ("syntax", "container", "specification", "profile")},
        "invoice": body["invoice"],
        "validation": {k: validation[k] for k in ("assessment", "outcome", "invalid_reason", "counts")},
        "summary": body["summary"],
        "findings": [
            {
                "rule_id": f["rule_id"],
                "severity": f["severity"],
                "category": f["category"],
                "kosit_message": f["kosit_message"],
                "explanation": f["explanation"] and {"status": f["explanation"]["status"]},
            }
            for f in body["findings"]
        ],
        "hints": body["hints"],
    }


def demo_page(validate: Validate = validate_with_kosit) -> str:
    lines = [
        "# Demo: three files through the terminal check",
        "",
        "Generated by `python -m nocap.demo ../docs/DEMO.md` (from backend/). Do not edit by hand:",
        "tests/test_demo.py fails when this page differs from what the code prints.",
        "",
        'Set up once: the Python environment ([FIRST_RUN.md](FIRST_RUN.md), "Set up once") and the',
        "validator image (the command in [validator/README.md](../validator/README.md) builds it; without",
        "it every file that reaches KoSIT fails: Docker says `pull access denied for nocap-validator`).",
        "",
        "`python` below means that environment's Python: `..\\.venv\\Scripts\\python.exe` from backend/ on",
        "Windows, `../.venv/bin/python` on Linux (one `..` less for fetch.py, which runs from the repo",
        "root). Another Python without the locked packages fails (a global Python 3.14 crashed with",
        "`TypeError: Configuration.__init__() got an unexpected keyword argument",
        "'brotli_maximum_output_length'`). Windows PowerShell 5.1 has no `&&`: run `cd backend` on its",
        "own line, then the command.",
        "",
        "Before you start: Docker running (the KoSIT validator runs in it), no `ANTHROPIC_API_KEY` set,",
        "so the API is off and the terminal says so on stderr. The MINIMUM PDF comes from",
        "`python data/samples/zugferd/fetch.py`. `--day` is fixed so the output is the same every time;",
        "without it the check uses today's date in Berlin. Each check takes a few seconds (KoSIT starts",
        "in Docker); the MINIMUM PDF is decided before KoSIT and returns at once.",
        "",
        "KoSIT decides valid or invalid. NoCap only copies its verdict and explains it.",
        "Checks against official rules. Not tax advice.",
        "",
        TRIMMED,
    ]
    for number, demo in enumerate(FILES, start=1):
        body = trim(run(demo, validate))
        lines += [
            "",
            f"## {number}. {demo.title}",
            "",
            "```",
            f"cd backend && python -m nocap.result ../{demo.path} --day {DAY}",
            "```",
            "",
            f"**On screen:** {demo.sentence}",
            "",
            "```json",
            json.dumps(body, ensure_ascii=False, indent=2),
            "```",
        ]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    parser = Parser(
        "python -m nocap.demo",
        "Write docs/DEMO.md: three invoices through the terminal check (API off, fixed day), each with"
        " the command, the trimmed JSON it prints and one sentence on what the screen shows. Asks the"
        " real KoSIT validator, so Docker must be running.",
    )
    parser.add_argument("out", type=Path, metavar="OUT.md", help="the page to write, e.g. ../docs/DEMO.md")
    args = parse(parser, argv)
    if isinstance(args, int):
        return args
    if problem := missing_folder(args.out):
        return refuse(parser.prog, problem)
    args.out.write_text(demo_page(), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
