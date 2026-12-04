"""The explanation cache: each rule is explained once, not once per upload.

Why: the same few rules fail again and again (a missing buyer reference, a missing VAT id). Asking
the model each time would cost money and seconds for an answer we already have and already checked.

What is cached, and under which key:

- The key is a sha256 over everything that shapes the answer: the prompt version, the model, the
  guards version, and the whole prompt input (nocap.prompt.PromptInput: rule id, step, category, tolerated, business
  terms, the official rule text, and the masked KoSIT message where there is no rule text). So a new
  rule text (a validator update), a new prompt (PROMPT_VERSION), a new model (NOCAP_MODEL) or new
  output guards (GUARDS_VERSION: an answer is only as good as the checks it passed) never gets an
  old answer; it is simply a miss. The prompt input holds no invoice value (nocap.prompt), so
  neither does the key or the cache, and one user's upload can't leak into another user's result.
- Only `ready` explanations are stored, after the guards passed them. `unavailable` is never stored:
  a timeout tonight must not mean "no explanation" for this rule forever.

The cache is a convenience, never a dependency: if the file can't be opened, read or written, or a
row doesn't parse, it counts as a miss and the explainer asks the model as if there were no cache.

Storage: one SQLite file (Python's own sqlite3, no server). Path from env NOCAP_EXPLANATION_CACHE,
default outside the repository (~/.cache/nocap/explanations.sqlite3), so it never ends up in git.
Postgres replaces it in Phase 4. Separately, the API's prompt caching makes the fixed system prompt
cheaper on every call that does reach the model (cache_control in nocap.claude).
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from nocap.explanation import Explanation
from nocap.guards import GUARDS_VERSION
from nocap.prompt import PROMPT_VERSION, PromptInput

DEFAULT_PATH = Path.home() / ".cache" / "nocap" / "explanations.sqlite3"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS explanations (
    key TEXT PRIMARY KEY,
    rule_id TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    model TEXT NOT NULL,
    explanation TEXT NOT NULL,
    created_at TEXT NOT NULL
)
"""


def cache_key(
    item: PromptInput,
    model: str,
    prompt_version: str = PROMPT_VERSION,
    guards_version: str | None = None,
) -> str:
    """sha256 over (prompt version, guards version, model, prompt input). Same input → same key.

    The guards version is read at call time (not as a default value), so whatever GUARDS_VERSION is
    when the explainer runs is the one in the key.
    """
    parts = {
        "prompt_version": prompt_version,
        "guards_version": GUARDS_VERSION if guards_version is None else guards_version,
        "model": model,
        "input": asdict(item),
    }
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class ExplanationCache:
    """Ready explanations in one SQLite file. Every failure is a miss, never an exception."""

    def __init__(self, path: Path) -> None:
        self.path = path

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> ExplanationCache:
        configured = env.get("NOCAP_EXPLANATION_CACHE", "").strip()
        return cls(Path(configured) if configured else DEFAULT_PATH)

    def get(self, key: str) -> Explanation | None:
        try:
            with self._connect() as db:
                row = db.execute("SELECT explanation FROM explanations WHERE key = ?", (key,)).fetchone()
        except sqlite3.Error:
            return None
        if row is None:
            return None
        try:
            explanation = Explanation.model_validate_json(row[0])
        except ValidationError:
            return None  # a damaged row: ask the model again, and put() overwrites it
        return explanation if explanation.status == "ready" and explanation.source == "model" else None

    def put(self, key: str, item: PromptInput, model: str, explanation: Explanation) -> None:
        if explanation.status != "ready":
            return
        row = (
            key,
            item.rule_id,
            PROMPT_VERSION,
            model,
            explanation.model_dump_json(),
            datetime.now(UTC).isoformat(timespec="seconds"),
        )
        try:
            with self._connect() as db:
                db.execute("INSERT OR REPLACE INTO explanations VALUES (?, ?, ?, ?, ?, ?)", row)
        except sqlite3.Error:
            pass  # not stored: the next upload with this rule asks the model again, nothing worse

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        # One short connection per read or write, always closed (an open one locks the file on
        # Windows): simple, and safe when several checks run at once.
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise sqlite3.OperationalError(str(exc)) from exc
        db = sqlite3.connect(self.path, timeout=5)
        try:
            db.execute(_SCHEMA)
            yield db
            db.commit()
        finally:
            db.close()
