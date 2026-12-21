#!/usr/bin/env python3
"""Fail closed when the production compose wrapper has no usable secrets."""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path

PLACEHOLDER_WORDS = (
    "change",
    "dummy",
    "example",
    "localdevonly",
    "password",
    "placeholder",
    "replace",
    "secret",
    "test",
    "todo",
    "your",
)


def _environment() -> dict[str, str]:
    """Read only simple KEY=value entries, without executing the dotenv file."""
    values: dict[str, str] = {}
    path = Path(".env")
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            name, value = stripped.split("=", 1)
            name, value = name.strip(), value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                value = value[1:-1]
            values[name] = value
    values.update(os.environ)
    return values


def validate(env: Mapping[str, str]) -> list[str]:
    errors = []
    password = env.get("POSTGRES_PASSWORD", "")
    if not password:
        errors.append("POSTGRES_PASSWORD is required")
    elif not re.fullmatch(r"[A-Za-z0-9]{32,}", password):
        errors.append("POSTGRES_PASSWORD must be at least 32 alphanumeric characters")
    else:
        lowered = password.lower()
        if any(word in lowered for word in PLACEHOLDER_WORDS) or len(set(password)) < 12:
            errors.append("POSTGRES_PASSWORD looks like a placeholder or weak example")

    api_key = env.get("ANTHROPIC_API_KEY", "")
    if api_key:
        lowered = api_key.lower()
        if len(api_key) < 20 or any(word in lowered for word in PLACEHOLDER_WORDS):
            errors.append("ANTHROPIC_API_KEY must be a real key or left empty")
    return errors


def main() -> int:
    errors = validate(_environment())
    if errors:
        for error in errors:
            print(f"Production secret check: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
