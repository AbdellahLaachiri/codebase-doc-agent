"""Thin LLM layer.

`ClaudeLLM` talks to the Anthropic Messages API. `ScriptedLLM` replays canned
responses so the whole agent loop can be tested offline (no API key, no cost).
Both return the same `LLMResponse` shape, so the agent never knows which one it
is talking to.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Protocol

DEFAULT_MODEL = os.environ.get("AGENT_MODEL", "claude-opus-5-5")


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class LLMResponse:
    stop_reason: str
    text: str
    tool_calls: list[ToolCall]
    # Content exactly as returned by the API. It is sent back unchanged on the
    # next turn (thinking blocks must be replayed as-is).
    raw_content: list[Any]
    input_tokens: int = 0
    output_tokens: int = 0


class LLM(Protocol):
    def complete(self, *, system: str, messages: list[dict], tools: list[dict]) -> LLMResponse: ...


class ClaudeLLM:
    """Claude via the official SDK, with server-side refusal fallbacks enabled."""

    def __init__(self, model: str = DEFAULT_MODEL, effort: str = "high", max_tokens: int = 16000):
        import anthropic  # imported lazily so tests don't need credentials

        self.client = anthropic.Anthropic()
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens

    def complete(self, *, system: str, messages: list[dict], tools: list[dict]) -> LLMResponse:
        response = self.client.beta.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system,
            messages=messages,
            tools=tools,
            output_config={"effort": self.effort},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        text = "".join(b.text for b in response.content if b.type == "text")
        calls = [ToolCall(id=b.id, name=b.name, input=dict(b.input)) for b in response.content if b.type == "tool_use"]
        return LLMResponse(
            stop_reason=response.stop_reason or "end_turn",
            text=text,
            tool_calls=calls,
            raw_content=response.content,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )


@dataclass
class ScriptedLLM:
    """Replays a fixed list of responses. Records every request it receives."""

    script: list[LLMResponse]
    requests: list[dict] = field(default_factory=list)

    def complete(self, *, system: str, messages: list[dict], tools: list[dict]) -> LLMResponse:
        self.requests.append({"system": system, "messages": list(messages), "tools": tools})
        if not self.script:
            raise RuntimeError("ScriptedLLM ran out of responses")
        return self.script.pop(0)


def tool_turn(*calls: tuple[str, dict], text: str = "") -> LLMResponse:
    """Helper to build a scripted assistant turn that calls tools."""
    tool_calls = [ToolCall(id=f"call_{i}", name=n, input=a) for i, (n, a) in enumerate(calls)]
    raw: list[Any] = [{"type": "text", "text": text}] if text else []
    raw += [{"type": "tool_use", "id": c.id, "name": c.name, "input": c.input} for c in tool_calls]
    return LLMResponse("tool_use", text, tool_calls, raw)


def final_turn(text: str) -> LLMResponse:
    """Helper to build a scripted final assistant answer."""
    return LLMResponse("end_turn", text, [], [{"type": "text", "text": text}])
