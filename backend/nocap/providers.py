"""One interface in front of any model that can write an explanation: Claude, a local open-weight
model, or a fake. The model comparison (nocap.compare) talks only to this interface.

Why an interface: Phase F compares three models (a frontier one, a small cheap one, an open-weight
one) and two prompt versions on the same 49 cases. Each provider turns the same three things (the
system prompt, the user message for one finding, the JSON schema of the answer) into a Reply with
the same fields, so the scoring, the cost and the latency code never know which model answered.

- AnthropicProvider: the Claude Messages API through the official SDK, the same request shape as
  production (nocap.claude.request_body: system prompt marked for prompt caching, structured
  output, effort low).
- OpenAICompatibleProvider: any server that speaks the OpenAI-style `/v1/chat/completions` with
  `response_format: json_schema`. Meant for an open-weight model running on Sreya's own machine
  (e.g. Ollama at http://127.0.0.1:11434/v1), so nothing leaves the laptop and nothing is billed.
  Uses only the standard library (urllib): no new dependency. Not tested against a real server
  (none was run); tests/test_providers.py runs it against a local fake HTTP server.
- FakeProvider: answers every case with its reference (or a scripted break), for CI and tests.
  Its numbers say nothing about any model: every Reply it makes carries `fake=True`.

Production still runs Claude only (nocap.claude.ClaudeExplainer, with its cap and pauses). Which
model production should use is what the comparison decides; switching production to another
provider would be a new decision (docs/DECISIONS.md), because invoice inputs would then go there.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol

Stop = Literal["end", "cut", "refused", "error"]
Kind = Literal["anthropic", "local", "fake"]


@dataclass(frozen=True)
class Reply:
    """One answer, the same for every provider. Tokens are None when the provider did not say."""

    stop: Stop  # end: a finished answer; cut: max tokens or schema failure; refused; error
    text: str
    ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    cache_read_tokens: int | None = None
    cache_write_tokens: int | None = None
    error: str | None = None  # an exception class name only, never its message
    fake: bool = False


class Provider(Protocol):
    kind: Kind
    model: str

    @property
    def label(self) -> str: ...

    def send(self, system: str, user: str, schema: Mapping[str, Any], max_tokens: int) -> Reply: ...


# ---- Claude -------------------------------------------------------------------------------------


@dataclass
class AnthropicProvider:
    """`create` is `anthropic.Anthropic(...).messages.create` (or a fake with the same shape)."""

    create: Callable[..., Any]
    model: str
    effort: str = "low"
    kind: Kind = "anthropic"

    @property
    def label(self) -> str:
        return f"anthropic:{self.model}"

    def body(self, system: str, user: str, schema: Mapping[str, Any], max_tokens: int) -> dict[str, Any]:
        return {
            "model": self.model,
            "max_tokens": max_tokens,
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": user}],
            "output_config": {"effort": self.effort, "format": {"type": "json_schema", "schema": dict(schema)}},
        }

    def send(self, system: str, user: str, schema: Mapping[str, Any], max_tokens: int) -> Reply:
        import anthropic  # only when Claude is really asked: scoring and fakes need no SDK

        started = time.monotonic()
        try:
            response = self.create(**self.body(system, user, schema, max_tokens))
        except anthropic.AnthropicError as exc:
            return Reply("error", "", _ms(started), error=type(exc).__name__)
        usage = response.usage
        stops: dict[str, Stop] = {"end_turn": "end", "refusal": "refused"}
        stop: Stop = stops.get(response.stop_reason, "cut")
        text = "".join(block.text for block in response.content if block.type == "text")
        return Reply(
            stop,
            text,
            _ms(started),
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=usage.cache_read_input_tokens,
            cache_write_tokens=usage.cache_creation_input_tokens,
        )


# ---- An open-weight model on your own machine ---------------------------------------------------

Post = Callable[[str, bytes, Mapping[str, str], float], bytes]


def _urllib_post(url: str, data: bytes, headers: Mapping[str, str], timeout: float) -> bytes:
    request = urllib.request.Request(url, data=data, headers=dict(headers), method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - URL from config
        body: bytes = response.read()
        return body


@dataclass
class OpenAICompatibleProvider:
    """POST {base_url}/chat/completions, OpenAI-style, with a strict JSON schema for the answer."""

    base_url: str
    model: str
    api_key: str = ""  # a local server needs none
    timeout_s: float = 300.0  # a laptop is slow: minutes per answer are possible
    post: Post = _urllib_post
    kind: Kind = "local"

    @property
    def label(self) -> str:
        return f"local:{self.model}"

    def body(self, system: str, user: str, schema: Mapping[str, Any], max_tokens: int) -> dict[str, Any]:
        return {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "explanation", "schema": dict(schema), "strict": True},
            },
        }

    def send(self, system: str, user: str, schema: Mapping[str, Any], max_tokens: int) -> Reply:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        data = json.dumps(self.body(system, user, schema, max_tokens)).encode("utf-8")
        started = time.monotonic()
        try:
            raw = self.post(self.base_url.rstrip("/") + "/chat/completions", data, headers, self.timeout_s)
            answer = json.loads(raw)
            choice = answer["choices"][0]
            text = choice["message"].get("content") or ""
            finish = choice.get("finish_reason")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, IndexError, TypeError) as exc:
            return Reply("error", "", _ms(started), error=type(exc).__name__)
        usage = answer.get("usage") or {}
        stop: Stop = "end" if finish == "stop" else "refused" if finish == "content_filter" else "cut"
        return Reply(
            stop,
            text,
            _ms(started),
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            cache_read_tokens=0,
            cache_write_tokens=0,
        )


# ---- Fake -----------------------------------------------------------------------------------------


@dataclass
class FakeProvider:
    """Answers from a table: user message → answer text (a reference as JSON, or anything to test a
    failure). Unknown messages get an empty, cut-off answer. Tokens are bytes / 4, latency fixed."""

    answers: Mapping[str, str]
    model: str = "fake-reference"
    ms: int = 5
    default: str | None = None  # the answer to any message not in the table
    kind: Kind = "fake"

    @property
    def label(self) -> str:
        return f"fake:{self.model}"

    def send(self, system: str, user: str, schema: Mapping[str, Any], max_tokens: int) -> Reply:
        text = self.answers.get(user, self.default)
        if text is None:
            return Reply("cut", "", self.ms, fake=True)
        return Reply(
            "end",
            text,
            self.ms,
            input_tokens=(len(system.encode()) + len(user.encode())) // 4,
            output_tokens=len(text.encode()) // 4,
            cache_read_tokens=0,
            cache_write_tokens=0,
            fake=True,
        )


def _ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


def provider_from_spec(spec: str, env: Mapping[str, str], *, fake_answers: Mapping[str, str] | None = None) -> Provider:
    """`anthropic:MODEL`, `local:MODEL` (NOCAP_LOCAL_URL, default Ollama on this machine) or `fake:NAME`.

    An Anthropic provider needs ANTHROPIC_API_KEY in `env`; the caller decides whether a real call
    is allowed at all (nocap.compare requires --real and --max-usd first).
    """
    kind, _, model = spec.partition(":")
    if not model:
        raise ValueError(f"model spec {spec!r}: write kind:model, e.g. anthropic:claude-haiku-5-5")
    if kind == "anthropic":
        import anthropic

        key = env.get("ANTHROPIC_API_KEY", "").strip()
        if not key:
            raise ValueError(f"{spec} needs ANTHROPIC_API_KEY")
        from nocap.claude import MAX_RETRIES, TIMEOUT_S

        client = anthropic.Anthropic(api_key=key, timeout=TIMEOUT_S, max_retries=MAX_RETRIES)
        return AnthropicProvider(client.messages.create, model)
    if kind == "local":
        url = env.get("NOCAP_LOCAL_URL", "").strip() or "http://127.0.0.1:11434/v1"
        return OpenAICompatibleProvider(url, model, api_key=env.get("NOCAP_LOCAL_KEY", "").strip())
    if kind == "fake":
        return FakeProvider(fake_answers or {}, model=model)
    raise ValueError(f"model spec {spec!r}: kind must be anthropic, local or fake")
