"""Swapping a finished file into place, so readers see the whole file or none."""

from __future__ import annotations

import os
import time
from pathlib import Path

ATTEMPTS = 10


def replace(source: str | Path, target: Path) -> None:
    """os.replace, tried again for a moment on PermissionError: Windows refuses while another process
    (a virus scanner reading the file just written) has the target open. Linux never does, so there
    it is a single call."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == ATTEMPTS:
                raise
            time.sleep(0.05 * attempt)  # about 2 s in all
