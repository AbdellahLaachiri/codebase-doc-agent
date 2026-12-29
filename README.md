<div align="center">

# Codebase Doc Agent

**Point it at an unfamiliar repository. The agent explores the code on a limited budget and writes the architecture document, diagram included.**

[![CI](https://github.com/AbdellahLaachiri/codebase-doc-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/AbdellahLaachiri/codebase-doc-agent/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![Tests](https://img.shields.io/badge/tests-15%20offline-2ea44f)
![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)

[Demo](#demo) · [How it works](#how-it-works) · [Quick start](#quick-start) · [Version française](#en-français)

</div>

Documentation written by a model often describes files that do not exist. Here the document is rejected if a path it mentions is not in the repository, and a human approves it before it is saved.

## Demo

Offline demo (scripted model turns, real tools):

```text
[1] list_files {'path': '.', 'depth': 2}
[2] read_file {'path': 'pyproject.toml', 'start_line': 1, 'end_line': 30}
[2] search_code {'pattern': 'def (main|run)\\('}
[3] read_file {'path': 'src/doc_agent/agent.py', 'start_line': 40, 'end_line': 110}
[4] search_code {'pattern': 'def (list_files|read_file|search_code|write_document)'}
[5] write_document {'content': '<65 chars>'}
    The document mentions files that do not exist in the repository: src/doc_agent/planner.py ...
[6] write_document {'content': '<1698 chars>'}
    Saved to docs/ARCHITECTURE.md. You are done.
```

The generated document: [`examples/ARCHITECTURE.md`](examples/ARCHITECTURE.md).

## What it shows

| Skill | Where |
|---|---|
| Autonomous exploration: the agent decides what to list, search and read | [`agent.py`](src/doc_agent/agent.py) |
| Context management: a read budget forces the agent to read selectively | [`tools.py`](src/doc_agent/tools.py) |
| Human in the loop: write approval, and refusal feedback goes back to the agent | `tools.py`, `cli.py` |
| Safe tools: path sandbox, ignored folders, secret files (`.env`, keys) never read, binary detection | `tools.py` |
| Hallucination check: the document is rejected if it mentions a file path that does not exist | `tools.py` |
| Offline tests: 15 tests with a scripted LLM, including path traversal attempts | [`tests/`](tests) |

## How it works

```mermaid
flowchart LR
    U[docagent repo/] --> A{LLM agent}
    A -- list_files --> R[(Repository<br/>read-only, sandboxed)]
    A -- search_code --> R
    A -- read_file --> B{{Read budget}}
    B --> R
    A -- write_document --> P{{All paths exist?}}
    P -- no: error --> A
    P -- yes --> H{Human approves?}
    H -- feedback --> A
    H -- yes --> D[docs/ARCHITECTURE.md]
```

## Quick start

```bash
git clone https://github.com/AbdellahLaachiri/codebase-doc-agent
cd codebase-doc-agent
pip install -e ".[dev]"

# No API key: the agent documents this very project (scripted model turns, real tools)
docagent . --demo

# With a real model, on any repository
export ANTHROPIC_API_KEY=...   # or: ant auth login
docagent ~/code/some-project --focus "the authentication flow"
```

## Options

| Flag | Default | Meaning |
|---|---|---|
| `-o/--output` | `<repo>/docs/ARCHITECTURE.md` | Output file |
| `--focus` | none | Area to pay special attention to |
| `--budget` | 60000 | Max characters of code the agent may read |
| `--max-steps` | 30 | Hard limit on model turns |
| `--yes` | off | Save without asking |
| `AGENT_MODEL` env | `claude-opus-5-5` | Model |

## Tests

```bash
pytest -q
ruff check .
```

## En français

Un agent IA qui explore un dépôt de code inconnu avec des outils en lecture seule, choisit quoi lire avec un budget limité, puis rédige la documentation d'architecture (diagramme Mermaid, composants, flux principal, risques). Un humain valide le document avant son enregistrement.

## Author

Abdellah Laachiri, engineering student at EPISEN (AI and health IT). [LinkedIn](https://www.linkedin.com/in/abdellah-laachiri-081a6a275/)

## License

MIT
