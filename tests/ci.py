"""Runs every test in tests/ and fails if any test was skipped.

Locally, Docker- and make-dependent tests skip when the tool is missing, which is convenient on
a laptop. In CI a skip would hide a broken setup (the KoSIT tests would just not run), so CI
uses this runner instead of `python -m unittest`:

    NOCAP_REQUIRE_SAMPLES=1 python3 tests/ci.py

Standard library only.
"""

import sys
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent


def main() -> int:
    suite = unittest.defaultTestLoader.discover(str(TESTS))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    for test, reason in result.skipped:
        print(f"NOT ALLOWED IN CI, skipped: {test.id()}: {reason}", file=sys.stderr)
    return 0 if result.wasSuccessful() and not result.skipped else 1


if __name__ == "__main__":
    sys.exit(main())
