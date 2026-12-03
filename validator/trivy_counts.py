"""Counts the findings in a Trivy JSON report by severity, and how many of them have a fix.

Used by the CI `image-scan` job (.github/workflows/ci.yml) after Trivy scanned the validator image:
    python3 validator/trivy_counts.py trivy-report.json [trivy-version.json]
Prints one Markdown table (the job also appends it to the run's summary page). Standard library
only, so the job needs no virtualenv. It never fails on findings: the scan only reports for now.

The optional second file is `trivy version --format json` with the scan's cache folder. Its line above
the table says which Trivy and which vulnerability database the counts were measured against: the same
image can show 112 findings in the morning and 115 in the evening because the database was updated,
not because the image changed. The scan report itself does not name the database version.

"With a fix" means Trivy knows a package version that no longer has the vulnerability
(`FixedVersion` is set). Those are the ones a newer base image or package could remove.
"""

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"]


def count(report: dict[str, Any]) -> tuple[Counter[str], Counter[str]]:
    """(all findings, findings with a fix) per severity. One finding = one vulnerability in one package."""
    total: Counter[str] = Counter()
    fixable: Counter[str] = Counter()
    for result in report.get("Results") or []:
        for vulnerability in result.get("Vulnerabilities") or []:
            severity = vulnerability.get("Severity", "UNKNOWN")
            severity = severity if severity in SEVERITIES else "UNKNOWN"
            total[severity] += 1
            if vulnerability.get("FixedVersion"):
                fixable[severity] += 1
    return total, fixable


def table(total: Counter[str], fixable: Counter[str]) -> str:
    lines = ["| Severity | Findings | With a fix |", "|---|---:|---:|"]
    for severity in SEVERITIES:
        lines.append(f"| {severity} | {total[severity]} | {fixable[severity]} |")
    lines.append(f"| **Total** | **{sum(total.values())}** | **{sum(fixable.values())}** |")
    return "\n".join(lines) + "\n"


def measured_with(version: dict[str, Any]) -> str:
    """One line: Trivy version, vulnerability DB schema version and when that DB was built (UpdatedAt)."""
    trivy = f"Measured with Trivy {version.get('Version', 'unknown')}, vulnerability DB"
    db = version.get("VulnerabilityDB") or {}
    if not db.get("UpdatedAt"):
        # Said out loud instead of left out, so a missing DB date can't look like a complete line.
        return f"{trivy}: not reported"
    return f"{trivy} v{db.get('Version', '?')} updated {db['UpdatedAt']}"


def main(argv: list[str]) -> int:
    if len(argv) not in (1, 2):
        print("usage: python3 validator/trivy_counts.py trivy-report.json [trivy-version.json]", file=sys.stderr)
        return 2
    report = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    if len(argv) == 2:
        print(measured_with(json.loads(Path(argv[1]).read_text(encoding="utf-8"))))
        print()  # Markdown: the table needs a blank line above it
    print(table(*count(report)), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
