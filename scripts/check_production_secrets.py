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


# Phase E decision 5: no real Claude key reaches the server before the worker's monthly cap exists.
# Built in Phase F (backend/nocap/spend.py, tests/test_spend.py): a key is now accepted, but only with
# a cap the worker can work out (the worker refuses to start otherwise, too), no higher than the
# 10 EUR decided on 27 Dec, and a model with a price in backend/nocap/costs.py.
CLAUDE_CAP_BUILT = True
MAX_CAP_EUR = 10.0
PRICED_MODELS = ("claude-haiku-5-5", "claude-opus-5-5", "claude-opus-5-6", "claude-sonnet-5-6")

LEGAL_PAGES = ("frontend/src/app/privacy/page.tsx", "frontend/src/app/imprint/page.tsx")


def unfinished_legal_pages(root: Path | None = None) -> list[str]:
    """The legal pages that still show a TODO: the site must not go public while there is one."""
    base = root or Path(__file__).resolve().parents[1]
    return [page for page in LEGAL_PAGES if "<Todo" in (base / page).read_text(encoding="utf-8")]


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

    if not env.get("NOCAP_DOMAIN", "").strip():
        errors.append("NOCAP_DOMAIN is required (the domain that points at this server)")
    mode = env.get("NOCAP_SITE_MODE", "") or "preview"
    if mode not in ("preview", "public"):
        errors.append('NOCAP_SITE_MODE must be "preview" or "public"')
    elif mode == "preview":
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,}", env.get("NOCAP_PREVIEW_USER", "")):
            errors.append("NOCAP_PREVIEW_USER is required in preview mode (letters, digits, . _ -)")
        if not re.fullmatch(r"\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}", env.get("NOCAP_PREVIEW_HASH", "")):
            errors.append("NOCAP_PREVIEW_HASH must be a bcrypt hash from `caddy hash-password`")
    else:
        for page in unfinished_legal_pages():
            errors.append(f"NOCAP_SITE_MODE=public is refused: {page} still has a TODO")

    api_key = env.get("ANTHROPIC_API_KEY", "")
    if api_key and not CLAUDE_CAP_BUILT:
        errors.append(
            "ANTHROPIC_API_KEY must stay empty on the server until the 10 EUR monthly cap and the "
            "24-hour pause after a failed explanation (P4-01) are built (docs/BACKLOG.md)"
        )
    if api_key:
        lowered = api_key.lower()
        if len(api_key) < 20 or any(word in lowered for word in PLACEHOLDER_WORDS):
            errors.append("ANTHROPIC_API_KEY must be a real key or left empty")
        errors.extend(_claude_limits(env))
    return errors


def _number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def _claude_limits(env: Mapping[str, str]) -> list[str]:
    """With a key: the monthly cap must be computable and within the owner's decision."""
    errors = []
    rate = _number(env.get("NOCAP_USD_PER_EUR", "").strip() or "x")
    if rate is None or not 0.5 <= rate <= 2:
        errors.append("NOCAP_USD_PER_EUR (USD for one EUR, e.g. 1.07) is required with ANTHROPIC_API_KEY")
    cap = _number(env.get("NOCAP_CLAUDE_CAP_EUR", "").strip() or "10")
    if cap is None or not 0 < cap <= MAX_CAP_EUR:
        errors.append(f"NOCAP_CLAUDE_CAP_EUR must be above 0 and at most {MAX_CAP_EUR:g} (decision of 27 Dec)")
    model = env.get("NOCAP_MODEL", "").strip() or "claude-haiku-5-5"
    if model not in PRICED_MODELS:
        errors.append(f"NOCAP_MODEL must be one with a price, so the cap can count it: {', '.join(PRICED_MODELS)}")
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
