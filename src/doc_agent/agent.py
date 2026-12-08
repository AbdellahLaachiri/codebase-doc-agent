"""Explore a repository, then write its architecture document."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from .llm import LLM
from .tools import TOOL_SCHEMAS, RepoTools, ToolError

SYSTEM_PROMPT = """You are a senior engineer writing onboarding documentation for a code repository.

Explore before writing:
- Start with list_files on '.', then read the README and the build/dependency files.
- Find entry points and core modules with search_code, then read the important parts.
- Your read budget is limited: read what matters, not everything.

Then call write_document with one Markdown document containing:
1. Overview: what the project does and for whom (3-5 sentences).
2. Architecture: a Mermaid flowchart of the main components and how data flows.
3. Components: a table of the key modules, each with its file path in backticks and its role.
4. Main flow: what happens, step by step, when the program runs.
5. How to run and test it.
6. Observations: risks, missing tests, or improvement ideas you noticed.

Rules: only describe what you saw in the code. Put file paths in backticks exactly as
they appear in the repository; the document is rejected if a path does not exist.
If the user declines your draft, apply their feedback and submit again."""


@dataclass
class RunResult:
    status: str  # "written", "declined", "no_document", "max_steps", "refusal", "max_tokens"
    steps: int
    files_read: list[str]
    chars_read: int
    input_tokens: int
    output_tokens: int
    final_text: str = ""
    tool_log: list[dict] = field(default_factory=list)


class DocAgent:
    def __init__(
        self,
        llm: LLM,
        tools: RepoTools,
        max_steps: int = 30,
        on_event: Callable[[str, dict], None] | None = None,
    ):
        self.llm = llm
        self.tools = tools
        self.max_steps = max_steps
        self.on_event = on_event or (lambda kind, data: None)

    def run(self, focus: str = "") -> RunResult:
        task = "Document this repository's architecture."
        if focus:
            task += f" Pay special attention to: {focus}"
        messages: list[dict] = [{"role": "user", "content": task}]
        tin = tout = 0
        log: list[dict] = []

        for step in range(1, self.max_steps + 1):
            response = self.llm.complete(system=SYSTEM_PROMPT, messages=messages, tools=TOOL_SCHEMAS)
            tin += response.input_tokens
            tout += response.output_tokens
            if response.text:
                self.on_event("thought", {"step": step, "text": response.text})

            if response.stop_reason in ("refusal", "max_tokens") or not response.tool_calls:
                status = response.stop_reason if response.stop_reason in ("refusal", "max_tokens") else "no_document"
                if self.tools.written:
                    status = "written"
                return self._result(status, step, tin, tout, response.text, log)

            messages.append({"role": "assistant", "content": response.raw_content})
            results = []
            for call in response.tool_calls:
                self.on_event("tool_call", {"step": step, "name": call.name, "input": call.input})
                try:
                    output, is_error = self.tools.call(call.name, call.input), False
                except ToolError as exc:
                    output, is_error = str(exc), True
                except (TypeError, ValueError) as exc:
                    output, is_error = f"Bad arguments: {exc}", True
                self.on_event("tool_result", {"step": step, "name": call.name, "output": output, "error": is_error})
                log.append({"step": step, "tool": call.name, "error": is_error})
                results.append({"type": "tool_result", "tool_use_id": call.id, "content": output, "is_error": is_error})
            messages.append({"role": "user", "content": results})

            if self.tools.written:
                return self._result("written", step, tin, tout, "", log)

        return self._result("max_steps", self.max_steps, tin, tout, "", log)

    def _result(self, status, steps, tin, tout, text, log) -> RunResult:
        return RunResult(status, steps, sorted(self.tools.files_read), self.tools.chars_read, tin, tout, text, log)
