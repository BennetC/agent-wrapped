"""Read Antigravity's local brain conversation transcripts."""

from dataclasses import replace
import json
from pathlib import Path
import re

from ..analytics.anonymize import workspace_key
from ..analytics.signals import inspect_prompt
from ..schema import SourceData, ToolCall, Turn, Usage, Window, epoch
from .common import ANTIGRAVITY_TOOLS, count, decode, language, lines, model_name, obj, safe_paths

USER_REQUEST_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.S)
DATA_DIRECTORIES = ("antigravity", "antigravity-cli", "antigravity-ide")


def history_roots(root: Path | None) -> tuple[Path, ...]:
    if root is not None:
        return (root.expanduser().resolve(),)
    home = Path.home() / ".gemini"
    return tuple((home / name).resolve() for name in DATA_DIRECTORIES)


def _transcripts(root: Path | None) -> list[Path]:
    return sorted({path for folder in history_roots(root)
                   for path in safe_paths(folder / "brain", "*/.system_generated/logs/transcript.jsonl", folder)})


def available(root: Path | None) -> bool:
    return bool(_transcripts(root))


def _prompt_text(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    match = USER_REQUEST_RE.search(raw)
    text = match.group(1) if match else raw
    return text if text.strip() else None


def _unquote(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        try:
            decoded = json.loads(text)
            if isinstance(decoded, str):
                return decoded
        except ValueError:
            pass
    return text or None


def collect(root: Path | None, window: Window) -> SourceData:
    data = SourceData("antigravity")
    files = _transcripts(root)
    data.coverage["transcripts"] = len(files)

    prompts, turns = {}, {}
    for path in files:
        thread = path.parents[2].name
        active = None
        active_id = None
        last_stamp = None
        terminal = None
        project = ""

        def close_active(next_prompt: float | None = None) -> None:
            nonlocal active, active_id, last_stamp, terminal
            if active is None:
                return
            if terminal is not None and active.time <= terminal and (next_prompt is None or terminal <= next_prompt):
                end, status = terminal, "completed"
            elif next_prompt is not None:
                # A queued prompt may be logged after steps with later timestamps.
                end, status = max(active.time, min(last_stamp, next_prompt)), "interrupted"
            else:
                end, status = None, "open"
            turns.setdefault(active_id, Turn(active.thread, active.time, end, active.project, status))
            active, active_id, last_stamp, terminal = None, None, None, None

        for index, raw in enumerate(lines(path, data.coverage)):
            row = decode(raw, data.coverage)
            stamp = epoch(row.get("created_at"))
            if stamp is None:
                continue
            step = row.get("step_index")
            row_id = (thread, "step", step) if type(step) is int else (thread, "line", index)
            project = workspace_key(row.get("cwd")) or project
            step_type = row.get("type")
            source = row.get("source")
            status = row.get("status")

            if step_type == "USER_INPUT" and source == "USER_EXPLICIT":
                text = _prompt_text(row.get("content"))
                prompt = inspect_prompt(thread, stamp, project, text) if text is not None else None
                if prompt is None:
                    continue
                close_active(next_prompt=stamp)
                active, active_id, last_stamp, terminal = prompt, row_id, stamp, None
                if window.contains(stamp):
                    prompts.setdefault(row_id, prompt)
                    data.sessions.setdefault(thread, False)
                continue

            if active is not None and (last_stamp is None or stamp >= last_stamp):
                last_stamp = stamp

            if step_type == "PLANNER_RESPONSE" and status == "DONE":
                if window.contains(stamp):
                    data.sessions.setdefault(thread, False)
                model = model_name(row.get("model"))
                if active is not None and model != "unknown" and active_id in prompts and not prompts[active_id].model:
                    prompts[active_id] = replace(prompts[active_id], model=model)
                tool_calls = row.get("tool_calls")
                has_tools = isinstance(tool_calls, list) and len(tool_calls) > 0
                if has_tools:
                    terminal = None
                    for call in tool_calls:
                        if not isinstance(call, dict):
                            continue
                        name = call.get("name")
                        category = ANTIGRAVITY_TOOLS.get(name, "Other") if isinstance(name, str) else "Other"
                        if isinstance(name, str) and (name.startswith("mcp__") or name.startswith("mcp_")):
                            category = "MCP / web"
                        langs = ()
                        if category == "File edits":
                            args = obj(call.get("args"))
                            lang = language(_unquote(args.get("Path") or args.get("path")))
                            if lang:
                                langs = (lang,)
                        if window.contains(stamp):
                            data.tools.append(ToolCall(stamp, category, langs))
                elif isinstance(row.get("content"), str) and row["content"].strip():
                    terminal = stamp

                inp = count(row.get("input_tokens"))
                cached = count(row.get("cache_read_tokens"))
                out = count(row.get("output_tokens"))
                usage = Usage(stamp, model, inp, cached, 0, out)
                if window.contains(stamp) and usage.tokens:
                    data.usage.append(usage)

        close_active()

    data.prompts.extend(prompts.values())
    data.turns.extend(
        turn for turn in turns.values()
        if turn.start < window.end
        and (turn.end > window.start if turn.end is not None else window.contains(turn.start))
    )
    return data
