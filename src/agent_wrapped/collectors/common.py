"""Reader helpers. Diagnostics contain fixed counters only."""

from collections import Counter
import json
from pathlib import Path, PurePosixPath
import re

MAX_RECORD_BYTES = 16 * 1024 * 1024
LANGUAGES = {
    ".bash": "Shell", ".c": "C", ".cc": "C++", ".cpp": "C++", ".cs": "C#",
    ".css": "CSS", ".go": "Go", ".html": "HTML", ".ipynb": "Jupyter", ".java": "Java",
    ".js": "JavaScript", ".jsx": "JavaScript", ".kt": "Kotlin", ".mjs": "JavaScript",
    ".php": "PHP", ".ps1": "PowerShell", ".py": "Python", ".rb": "Ruby", ".rs": "Rust",
    ".sh": "Shell", ".sql": "SQL", ".swift": "Swift", ".svelte": "Svelte",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".vue": "Vue", ".zsh": "Shell",
}
CLAUDE_TOOLS = {
    "Bash": "Shell", "Edit": "File edits", "MultiEdit": "File edits", "Write": "File edits",
    "NotebookEdit": "File edits", "Read": "Search / read", "Grep": "Search / read",
    "Glob": "Search / read", "WebSearch": "MCP / web", "WebFetch": "MCP / web",
    "Agent": "Subagents", "Task": "Subagents",
}
ANTIGRAVITY_TOOLS = {
    "run_command": "Shell", "manage_task": "Shell",
    "edit_file": "File edits", "write_file": "File edits",
    "read_file": "Search / read",
    "search_web": "MCP / web", "search_marketplace": "MCP / web",
    "webview_browser": "MCP / web", "call_mcp_tool": "MCP / web",
    "invoke_subagent": "Subagents", "define_subagent": "Subagents",
    "manage_subagents": "Subagents", "send_message": "Subagents",
    "swarm": "Subagents", "run_workflow": "Subagents",
}
MODEL_NAME = re.compile(r"(?:gpt(?:-|[0-9])|codex-|o[134](?:-|$)|claude-|gemini-)[a-z0-9._-]{0,90}\Z")


def model_name(value: object) -> str:
    if isinstance(value, str) and MODEL_NAME.fullmatch(value.lower()):
        return value.lower()
    return "unknown"


def count(value: object) -> int:
    return value if type(value) is int and 0 <= value <= 2**63 - 1 else 0


def obj(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def blocks(value: object) -> list:
    if isinstance(value, str):
        return [{"type": "text", "text": value}]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


def language(path: object) -> str | None:
    if not isinstance(path, str):
        return None
    return LANGUAGES.get(PurePosixPath(path.replace("\\", "/")).suffix.lower())


def safe_paths(folder: Path, pattern: str, root: Path) -> list[Path]:
    try:
        return sorted({path.resolve() for path in folder.glob(pattern)
                       if path.is_file() and path.resolve().is_relative_to(root)})
    except (OSError, RuntimeError):
        return []


def lines(path: Path, coverage: Counter[str]):
    """Stream bounded records and recover after malformed or long lines."""
    try:
        with path.open("rb") as stream:
            while line := stream.readline(MAX_RECORD_BYTES + 1):
                if len(line) > MAX_RECORD_BYTES:
                    coverage["oversized_records"] += 1
                    while line and not line.endswith(b"\n"):
                        line = stream.readline(MAX_RECORD_BYTES + 1)
                    continue
                if line.strip():
                    yield line
    except OSError:
        coverage["unreadable_files"] += 1


def decode(raw: bytes | str, coverage: Counter[str]) -> dict:
    try:
        row = json.loads(raw)
        if isinstance(row, dict):
            return row
    except (ValueError, RecursionError):
        pass
    coverage["malformed_records"] += 1
    return {}
