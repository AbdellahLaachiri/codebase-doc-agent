"""Command line entry point: `docagent path/to/repo`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .agent import DocAgent
from .llm import ClaudeLLM, ScriptedLLM, tool_turn
from .tools import RepoTools

DIM, CYAN, GREEN, RED, BOLD, RESET = "\033[2m", "\033[36m", "\033[32m", "\033[31m", "\033[1m", "\033[0m"
PACKAGE_REPO = Path(__file__).resolve().parents[2]


def print_event(kind: str, data: dict) -> None:
    if kind == "thought":
        print(f"{DIM}[{data['step']}] {data['text'].strip()[:200]}{RESET}")
    elif kind == "tool_call":
        args = {k: (v if k != "content" else f"<{len(v)} chars>") for k, v in data["input"].items()}
        print(f"{CYAN}[{data['step']}] {data['name']}{RESET} {DIM}{args}{RESET}")
    elif kind == "tool_result":
        color = RED if data["error"] else DIM
        print(f"{color}    {data['output'].strip().splitlines()[0][:150] if data['output'].strip() else ''}{RESET}")


def interactive_approver(content: str) -> tuple[bool, str]:
    """Human-in-the-loop gate: show a preview and ask before anything is written."""
    lines = content.splitlines()
    print(f"\n{BOLD}--- Proposed document ({len(lines)} lines) ---{RESET}")
    print("\n".join(lines[:40]) + ("\n..." if len(lines) > 40 else ""))
    answer = input(f"{BOLD}Save it? [y]es / [n]o / or type feedback for a revision: {RESET}").strip()
    if answer.lower() in {"y", "yes", "o", "oui"}:
        return True, ""
    return False, "" if answer.lower() in {"n", "no", "non"} else answer


DEMO_DOC_DRAFT = "# Architecture\n\nThe planner lives in `src/doc_agent/planner.py`.\n"

DEMO_DOC = """# codebase-doc-agent — Architecture

## Overview
A command line agent that explores a code repository with read-only tools and writes an
architecture document like this one. It is meant for developers who join a project and
need a map of the code. A human approves the document before anything is written.

## Architecture
```mermaid
flowchart LR
    CLI[cli.py] --> AG[DocAgent loop]
    AG <--> LLM[Claude / ScriptedLLM]
    AG --> T[RepoTools]
    T --> FS[(Repository, read-only)]
    T --> H{Human approval}
    H -- yes --> DOC[ARCHITECTURE.md]
    H -- feedback --> AG
```

## Components
| Module | Role |
|---|---|
| `src/doc_agent/cli.py` | Parses arguments, prints the live trace, asks for approval |
| `src/doc_agent/agent.py` | The agent loop, the step limit and the system prompt |
| `src/doc_agent/tools.py` | The four tools, path sandbox, secret filter, read budget |
| `src/doc_agent/llm.py` | Claude client and a scripted LLM with the same interface for tests |

## Main flow
1. `cli.py` builds `RepoTools` for the target folder and starts `DocAgent.run()`.
2. Each turn, the model picks tools; results (or errors) go back as tool results.
3. `read_file` charges a read budget, so the agent must explore selectively.
4. `write_document` first checks that every backticked path exists, then asks the human.
5. Declined drafts come back to the model with the feedback, and the loop continues.

## How to run and test
`pip install -e ".[dev]"`, then `docagent <repo>`; `pytest -q` runs the tests offline.

## Observations
- Search is a plain regex scan; very large repositories would need an index.
- The read budget is in characters, not tokens; a token count would be more precise.
"""


def demo_llm() -> ScriptedLLM:
    return ScriptedLLM(
        [
            tool_turn(("list_files", {"path": ".", "depth": 2}), text="Let me map the repository first."),
            tool_turn(
                ("read_file", {"path": "pyproject.toml", "start_line": 1, "end_line": 30}),
                ("search_code", {"pattern": r"def (main|run)\("}),
            ),
            tool_turn(("read_file", {"path": "src/doc_agent/agent.py", "start_line": 40, "end_line": 110})),
            tool_turn(("search_code", {"pattern": "def (list_files|read_file|search_code|write_document)"})),
            tool_turn(("write_document", {"content": DEMO_DOC_DRAFT}), text="Submitting a first draft."),
            tool_turn(("write_document", {"content": DEMO_DOC}), text="planner.py does not exist; fixing."),
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI agent that documents a code repository.")
    parser.add_argument("repo", type=Path, help="Path to the repository to document")
    parser.add_argument("-o", "--output", type=Path, help="Where to write (default: <repo>/docs/ARCHITECTURE.md)")
    parser.add_argument("--focus", default="", help="Optional area to focus on, e.g. 'the payment flow'")
    parser.add_argument("--budget", type=int, default=60_000, help="Max characters of code the agent may read")
    parser.add_argument("--max-steps", type=int, default=30)
    parser.add_argument("--yes", action="store_true", help="Approve the document without asking")
    parser.add_argument("--demo", action="store_true", help="Scripted run on this project itself, no API key")
    args = parser.parse_args(argv)

    repo = PACKAGE_REPO if args.demo else args.repo
    if not repo.is_dir():
        print(f"Not a directory: {repo}", file=sys.stderr)
        return 1
    output = args.output or repo / "docs" / "ARCHITECTURE.md"
    approver = (lambda content: (True, "")) if args.yes else interactive_approver

    tools = RepoTools(repo, output, approver, read_budget_chars=args.budget)
    llm = demo_llm() if args.demo else ClaudeLLM()
    result = DocAgent(llm, tools, max_steps=args.max_steps, on_event=print_event).run(args.focus)

    color = GREEN if result.status == "written" else RED
    print(
        f"\n{color}{result.status}{RESET} · {result.steps} steps · read {len(result.files_read)} files "
        f"({result.chars_read} chars) · tokens {result.input_tokens} in / {result.output_tokens} out"
    )
    if result.status == "written":
        print(f"Document: {output}")
    return 0 if result.status == "written" else 2


if __name__ == "__main__":
    raise SystemExit(main())
