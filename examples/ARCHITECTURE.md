# codebase-doc-agent — Architecture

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
