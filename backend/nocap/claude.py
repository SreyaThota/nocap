"""The Claude client that turns one KoSIT error into an Explanation (an Explainer for nocap.result).

What happens per error, and why:

0. A rule already explained under the same prompt, model and rule text comes from the cache
   (nocap.cache) and no request is made. Only a `ready` answer is cached.
1. The prompt comes from nocap.prompt: one fixed system prompt (marked for prompt caching, so a
   repeat within a few minutes is billed at the cache price) and one small user message with the
   finding. No invoice value is in either.
2. The answer is forced into ExplanationDraft's shape with structured output (`output_config.format`,
   a strict JSON schema). We still validate it with Pydantic: the schema can't say "at most 400
   characters" and the answer is untrusted input either way.
3. Failures never cost the user the result, they only cost the explanation:
   - 429, 5xx, timeouts and dropped connections are retried by the SDK itself, with exponential
     backoff (MAX_RETRIES), and every attempt has a time limit (TIMEOUT_S).
   - An answer that is cut off, doesn't fit the schema or fails a guard (nocap.guards: fixed legal
     sentence, made-up rule ids, a verdict on the invoice, a missing language) is asked for once
     more, then given up.
   - A refusal, a 4xx (bad key, unknown model) or retries running out → `unavailable` at once, and
     the UI shows KoSIT's own message.
4. The model writes text; it never decides anything. `status` is set here, after the checks, and
   the verdict is KoSIT's (nocap.result copies it before any explanation exists).

Model: env NOCAP_MODEL, default claude-haiku-5-5: the cheapest, until the P2-08 eval decides between
models once a key exists (Decision 2026-11-29 in docs/DECISIONS.md, "Which Claude model").
No key = no client: see nocap.result.explainer_from_env.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

import anthropic
import httpx2
from anthropic.types import Message
from pydantic import ValidationError

from nocap.cache import ExplanationCache, cache_key
from nocap.explanation import Explanation, ExplanationDraft, output_schema
from nocap.guards import check
from nocap.kosit import Finding
from nocap.prompt import PROMPT_VERSION, SYSTEM_PROMPT, PromptInput, prompt_input, user_message

DEFAULT_MODEL = "claude-haiku-5-5"
TIMEOUT_S = 30.0  # per attempt; an explanation is ~1k tokens out, far below this
MAX_RETRIES = 2  # SDK retries on 408/409/429/5xx/connection errors, with backoff
MAX_TOKENS = 4096  # room for the JSON (≤ 6 × 400 chars) plus a little thinking at low effort
EFFORT = "low"  # a short, grounded text: depth doesn't buy quality here, it buys tokens
ATTEMPTS = 2  # invalid or rejected output → one more try, then `unavailable`

# "cached": served by the explanation cache, no request made (attempt 0, no tokens).
Outcome = Literal["cached", "ready", "invalid_output", "rejected", "refused", "api_error"]

# The one SDK method we use (`client.messages.create`). Tests pass a fake with the same shape.
Create = Callable[..., Message]


@dataclass(frozen=True)
class CallRecord:
    """One request to the API, or one cache hit, for cost and latency tracking (nocap.costs).

    Tokens are None on errors and on cache hits.
    """

    model: str
    prompt_version: str
    rule_id: str
    attempt: int
    outcome: Outcome
    ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    cache_read_tokens: int | None = None
    cache_write_tokens: int | None = None
    error: str | None = None  # exception class name only, never a message (it may echo the request)
    rejected: tuple[str, ...] = ()  # guard codes when the draft was rejected, e.g. "verdict:de"


class ClaudeExplainer:
    def __init__(
        self,
        create: Create,
        *,
        model: str = DEFAULT_MODEL,
        on_call: Callable[[CallRecord], None] | None = None,
        cache: ExplanationCache | None = None,
    ) -> None:
        self._create = create
        self.model = model
        self._on_call = on_call or (lambda record: None)
        self.cache = cache

    @classmethod
    def from_key(
        cls,
        api_key: str,
        *,
        model: str = DEFAULT_MODEL,
        cache: ExplanationCache | None = None,
        on_call: Callable[[CallRecord], None] | None = None,
        http_client: httpx2.Client | None = None,
    ) -> ClaudeExplainer:
        """The real client. `http_client` only for tests (a mock transport: no network)."""
        # The key is passed explicitly: the SDK would otherwise also look for other credentials on
        # the machine (e.g. a logged-in CLI profile), and "no key = API off" must really mean off.
        client = anthropic.Anthropic(
            api_key=api_key, timeout=TIMEOUT_S, max_retries=MAX_RETRIES, http_client=http_client
        )
        return cls(client.messages.create, model=model, cache=cache, on_call=on_call)

    def explain(self, finding: Finding) -> Explanation:
        item = prompt_input(finding)
        key = cache_key(item, self.model)
        started = time.monotonic()
        cached = self.cache.get(key) if self.cache else None
        if cached is not None:
            self._record(finding, 0, "cached", started)
            return cached
        explanation = self._ask(finding, item)
        if self.cache:
            self.cache.put(key, item, self.model, explanation)  # stores `ready` only
        return explanation

    def _ask(self, finding: Finding, item: PromptInput) -> Explanation:
        params = self.request(finding)
        for attempt in range(1, ATTEMPTS + 1):
            started = time.monotonic()
            try:
                response = self._create(**params)
            except anthropic.AnthropicError as exc:  # the SDK has already retried what is worth retrying
                self._record(finding, attempt, "api_error", started, error=type(exc).__name__)
                return Explanation.unavailable()
            if response.stop_reason == "refusal":
                self._record(finding, attempt, "refused", started, response)
                return Explanation.unavailable()
            draft = parse_draft(response)
            if draft is None:
                self._record(finding, attempt, "invalid_output", started, response)
                continue
            rejected = check(draft, item)
            self._record(finding, attempt, "rejected" if rejected else "ready", started, response, rejected=rejected)
            if not rejected:
                return draft.ready()
        return Explanation.unavailable()

    def request(self, finding: Finding) -> dict[str, Any]:
        """The request body for one finding. Same finding → same bytes (and the same cache prefix)."""
        return request_body(prompt_input(finding), self.model)

    def _record(
        self,
        finding: Finding,
        attempt: int,
        outcome: Outcome,
        started: float,
        response: Message | None = None,
        error: str | None = None,
        rejected: tuple[str, ...] = (),
    ) -> None:
        usage = response.usage if response is not None else None
        self._on_call(
            CallRecord(
                model=self.model,
                prompt_version=PROMPT_VERSION,
                rule_id=finding.rule_id,
                attempt=attempt,
                outcome=outcome,
                ms=round((time.monotonic() - started) * 1000),
                input_tokens=usage.input_tokens if usage else None,
                output_tokens=usage.output_tokens if usage else None,
                cache_read_tokens=usage.cache_read_input_tokens if usage else None,
                cache_write_tokens=usage.cache_creation_input_tokens if usage else None,
                error=error,
                rejected=rejected,
            )
        )


def request_body(item: PromptInput, model: str) -> dict[str, Any]:
    """The request body for one prompt input. The eval (nocap.evaluation) records with this too, so
    it measures exactly what production sends."""
    return {
        "model": model,
        "max_tokens": MAX_TOKENS,
        "system": [{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": user_message(item)}],
        "output_config": {"effort": EFFORT, "format": {"type": "json_schema", "schema": output_schema()}},
    }


def parse_draft(response: Message) -> ExplanationDraft | None:
    """The draft in a finished answer, or None if it was cut off, empty or doesn't fit the schema."""
    if response.stop_reason != "end_turn":
        return None  # max_tokens: the JSON is cut off; anything else is not an answer
    text = "".join(block.text for block in response.content if block.type == "text")
    try:
        return ExplanationDraft.model_validate(json.loads(text))
    except (ValueError, ValidationError):  # json.JSONDecodeError is a ValueError
        return None
