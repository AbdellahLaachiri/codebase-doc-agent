"""Read-only tools over a repository, plus one gated write.

Safety rules enforced here, not in the prompt:
- every path is resolved and must stay inside the repository root;
- secrets-looking files (.env, keys) and binary files are never read;
- a read budget caps how much code the agent can pull into its context,
  which forces it to explore selectively instead of reading everything.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

IGNORED_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", "env", "dist", "build",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", ".idea", ".vscode", ".tox",
}  # fmt: skip
SECRET_PATTERNS = re.compile(r"(^\.env)|(\.pem$)|(\.key$)|(id_rsa)|(credentials)|(secret)", re.IGNORECASE)
MAX_LINES_PER_READ = 250
MAX_LIST_ENTRIES = 300
MAX_SEARCH_HITS = 40
# Backticked things that look like file paths, e.g. `src/app/main.py`
PATH_MENTION = re.compile(r"`([\w./-]+\.(?:py|js|ts|tsx|go|rs|java|rb|md|toml|json|ya?ml|cfg|txt|sh))`")

TOOL_SCHEMAS = [
    {
        "name": "list_files",
        "description": "List files under a directory of the repository (recursive, up to `depth` levels). "
        "Use '.' for the root. Ignores .git, virtualenvs, caches and build folders.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Directory relative to the repo root"},
                "depth": {"type": "integer", "description": "How many levels to descend, 1-4"},
            },
            "required": ["path", "depth"],
            "additionalProperties": False,
        },
    },
    {
        "name": "read_file",
        "description": f"Read lines of a text file, with line numbers. At most {MAX_LINES_PER_READ} lines per "
        "call. Reading uses your limited read budget, so prefer search_code and targeted ranges.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "start_line": {"type": "integer"},
                "end_line": {"type": "integer"},
            },
            "required": ["path", "start_line", "end_line"],
            "additionalProperties": False,
        },
    },
    {
        "name": "search_code",
        "description": "Search all text files for a regular expression (case-insensitive). "
        "Returns path:line: text for each hit. Good for finding entry points, classes and imports.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"pattern": {"type": "string"}},
            "required": ["pattern"],
            "additionalProperties": False,
        },
    },
    {
        "name": "write_document",
        "description": "Submit the final architecture document (Markdown). A human reviews it before it is "
        "saved. If they decline, you receive their feedback and can revise.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"content": {"type": "string"}},
            "required": ["content"],
            "additionalProperties": False,
        },
    },
]


class ToolError(Exception):
    pass


Approver = Callable[[str], tuple[bool, str]]


@dataclass
class RepoTools:
    root: Path
    output_path: Path
    approve: Approver
    read_budget_chars: int = 60_000
    chars_read: int = 0
    files_read: set[str] = field(default_factory=set)
    written: bool = False

    def __post_init__(self) -> None:
        self.root = Path(self.root).resolve()

    # -- helpers ---------------------------------------------------------
    def _resolve(self, rel: str) -> Path:
        path = (self.root / rel).resolve()
        if path != self.root and self.root not in path.parents:
            raise ToolError(f"'{rel}' is outside the repository.")
        if any(part in IGNORED_DIRS for part in path.relative_to(self.root).parts):
            raise ToolError(f"'{rel}' is in an ignored directory.")
        return path

    def _iter_files(self):
        for path in sorted(self.root.rglob("*")):
            rel = path.relative_to(self.root)
            if any(part in IGNORED_DIRS for part in rel.parts) or not path.is_file():
                continue
            yield path, rel

    @staticmethod
    def _is_text(path: Path) -> bool:
        try:
            return b"\0" not in path.read_bytes()[:2048]
        except OSError:
            return False

    def call(self, name: str, args: dict) -> str:
        handler = getattr(self, name, None)
        if name not in {t["name"] for t in TOOL_SCHEMAS} or handler is None:
            raise ToolError(f"Unknown tool: {name}")
        return handler(**args)

    # -- tools -----------------------------------------------------------
    def list_files(self, path: str, depth: int) -> str:
        base = self._resolve(path)
        if not base.is_dir():
            raise ToolError(f"'{path}' is not a directory.")
        depth = max(1, min(int(depth), 4))
        lines = []
        for p in sorted(base.rglob("*")):
            rel = p.relative_to(base)
            if len(rel.parts) > depth or any(part in IGNORED_DIRS for part in rel.parts):
                continue
            indent = "  " * (len(rel.parts) - 1)
            size = f"  ({p.stat().st_size} B)" if p.is_file() else "/"
            lines.append(f"{indent}{rel.name}{size}")
            if len(lines) >= MAX_LIST_ENTRIES:
                lines.append("... (truncated)")
                break
        return "\n".join(lines) or "(empty)"

    def read_file(self, path: str, start_line: int, end_line: int) -> str:
        file = self._resolve(path)
        if not file.is_file():
            raise ToolError(f"No file '{path}'. Use list_files to see what exists.")
        if SECRET_PATTERNS.search(file.name):
            raise ToolError(f"'{path}' may contain secrets and is never read.")
        if not self._is_text(file):
            raise ToolError(f"'{path}' is a binary file.")
        all_lines = file.read_text(encoding="utf-8", errors="replace").splitlines()
        start = max(1, int(start_line))
        end = min(len(all_lines), int(end_line), start + MAX_LINES_PER_READ - 1)
        chunk = "\n".join(f"{i:>4} {all_lines[i - 1]}" for i in range(start, end + 1))
        if self.chars_read + len(chunk) > self.read_budget_chars:
            raise ToolError("Read budget exhausted. Write the document with what you know, or read a smaller range.")
        self.chars_read += len(chunk)
        self.files_read.add(str(file.relative_to(self.root)))
        header = f"{path} (lines {start}-{end} of {len(all_lines)})"
        remaining = self.read_budget_chars - self.chars_read
        return f"{header}\n{chunk}\n[read budget left: {remaining} chars]"

    def search_code(self, pattern: str) -> str:
        try:
            regex = re.compile(pattern, re.IGNORECASE)
        except re.error as exc:
            raise ToolError(f"Invalid regex: {exc}") from exc
        hits = []
        for path, rel in self._iter_files():
            if SECRET_PATTERNS.search(path.name) or not self._is_text(path):
                continue
            for no, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if regex.search(line):
                    hits.append(f"{rel}:{no}: {line.strip()[:160]}")
                    if len(hits) >= MAX_SEARCH_HITS:
                        return "\n".join(hits) + "\n... (more hits; refine the pattern)"
        return "\n".join(hits) or "No matches."

    def write_document(self, content: str) -> str:
        missing = self.check_paths(content)
        if missing:
            raise ToolError(
                "The document mentions files that do not exist in the repository: "
                + ", ".join(missing)
                + ". Fix or remove these references."
            )
        approved, feedback = self.approve(content)
        if not approved:
            return f"The user declined the document. Their feedback: {feedback or '(none)'}. Revise and resubmit."
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self.output_path.write_text(content, encoding="utf-8")
        self.written = True
        return f"Saved to {self.output_path}. You are done."

    def check_paths(self, content: str) -> list[str]:
        """Return backticked file paths that don't exist (hallucination check)."""
        missing = []
        for mention in sorted(set(PATH_MENTION.findall(content))):
            candidate = (self.root / mention).resolve()
            exists = candidate.is_file() and self.root in candidate.parents
            # Accept bare file names if exactly one file in the repo has that name.
            if not exists and "/" not in mention:
                exists = any(rel.name == mention for _, rel in self._iter_files())
            if not exists:
                missing.append(mention)
        return missing
