"""Read Claude Code's local project and subagent transcripts."""

from collections import defaultdict
from pathlib import Path

from ..analytics.anonymize import workspace_key
from ..analytics.signals import inspect_prompt
from ..schema import SourceData, ToolCall, Turn, Usage, Window, epoch
from .common import CLAUDE_TOOLS, blocks, count, decode, language, lines, model_name, obj, safe_paths

TOKEN_FIELDS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens",
                "output_tokens", "ephemeral_1h_input_tokens", "ephemeral_5m_input_tokens")


def available(root: Path) -> bool:
    return bool(safe_paths(root / "projects", "*/*.jsonl", root.resolve()))


def prompt_content(row, message, content):
    if (row.get("isMeta") or row.get("isCompactSummary") or row.get("toolUseResult") is not None
            or message.get("role", "user") != "user"
            or any(item.get("type") == "tool_result" for item in content)):
        return None
    text = "\n".join(item["text"] for item in content
                     if item.get("type") == "text" and isinstance(item.get("text"), str))
    if text.strip() or any(item.get("type") in ("image", "document") for item in content):
        return text
    return None


def collect(root: Path, window: Window) -> SourceData:
    root = root.resolve()
    data = SourceData("claude")
    files = safe_paths(root / "projects", "*/*.jsonl", root)
    children = set(safe_paths(root / "projects", "*/**/subagents/*.jsonl", root))
    files = sorted(set(files) | children)
    data.coverage["transcripts"] = len(files)
    prompts, turns, responses, tools = {}, {}, {}, {}
    edited = defaultdict(set)
    successful = set()
    for path in files:
        sidechain = path.name.startswith("agent-") or path in children
        active = None
        terminal = None
        project = ""
        for index, raw in enumerate(lines(path, data.coverage)):
            row = decode(raw, data.coverage)
            stamp = epoch(row.get("timestamp"))
            if stamp is None:
                continue
            thread = str(row.get("sessionId") or path.stem)
            project = workspace_key(row.get("cwd")) or project
            row_id = str(row.get("uuid") or f"{path.stem}:{index}")
            role = row.get("type")
            message = obj(row.get("message"))
            content = blocks(message.get("content"))
            child = sidechain or row.get("isSidechain") or row.get("agentId")
            if child and role in ("user", "assistant") and window.contains(stamp):
                agent = row.get("agentId")
                if not isinstance(agent, str) or not agent:
                    agent = path.stem.removeprefix("agent-") if sidechain else ""
                if agent:
                    data.sessions[f"agent:{agent.removeprefix('agent-')}"] = True
            if role == "user":
                for item in content:
                    if item.get("type") == "tool_result" and not item.get("is_error"):
                        tool_id = item.get("tool_use_id")
                        if isinstance(tool_id, str):
                            successful.add(tool_id)
                if child:
                    continue
                text = prompt_content(row, message, content)
                if isinstance(text, str) and text.lstrip().startswith("[Request interrupted by user"):
                    if active and stamp >= active.time:
                        turns[active_id] = Turn(active.thread, active.time, stamp, active.project,
                                                "interrupted", True)
                        active, terminal = None, None
                    continue
                prompt = inspect_prompt(thread, stamp, project, text) if text is not None else None
                if prompt is None:
                    continue
                if active and row_id == active_id:
                    continue
                if active:
                    turns.setdefault(active_id, make_turn(active, terminal))
                active, active_id, terminal = prompt, row_id, None
                if window.contains(stamp):
                    prompts.setdefault(row_id, prompt)
            elif role == "system" and row.get("subtype") == "turn_duration" and not child and active:
                duration = count(row.get("durationMs")) / 1000
                if duration:
                    turns[active_id] = Turn(active.thread, stamp - duration, stamp,
                                            active.project, "completed")
                    active, terminal = None, None
            elif role == "assistant" and not row.get("isApiErrorMessage"):
                if not child and window.contains(stamp) and message.get("model") != "<synthetic>":
                    data.sessions.setdefault(thread, False)
                model = model_name(message.get("model"))
                if message.get("model") == "<synthetic>":
                    continue
                if active and not child:
                    if model != "unknown" and active_id in prompts and not prompts[active_id].model:
                        p = prompts[active_id]
                        prompts[active_id] = p.__class__(
                            p.thread, p.time, p.project, p.words, p.polite,
                            p.pushback, p.emphatic, p.review, p.revision, model,
                        )
                    if message.get("stop_reason") in ("end_turn", "stop_sequence", "max_tokens", "refusal"):
                        terminal = stamp
                    elif message.get("stop_reason") == "tool_use" or any(
                        item.get("type") == "tool_use" for item in content
                    ):
                        terminal = None
                for item_index, item in enumerate(content):
                    if item.get("type") != "tool_use":
                        continue
                    tool_id = str(item.get("id") or f"{row_id}:{item_index}")
                    name = item.get("name")
                    category = CLAUDE_TOOLS.get(name, "Other") if isinstance(name, str) else "Other"
                    if isinstance(name, str) and name.startswith("mcp__"):
                        category = "MCP / web"
                    tools.setdefault(tool_id, (stamp, category))
                    if category == "File edits":
                        args = obj(item.get("input"))
                        lang = language(args.get("file_path") or args.get("notebook_path"))
                        if lang:
                            edited[tool_id].add(lang)
                counters = obj(message.get("usage"))
                if not counters:
                    continue
                expiry = obj(counters.get("cache_creation"))
                usage = {key: count(counters.get(key, expiry.get(key))) for key in TOKEN_FIELDS}
                message_id = str(message.get("id") or row_id)
                previous = responses.get(message_id)
                if previous:
                    previous_stamp, previous_model, before = previous
                    stamp = min(stamp, previous_stamp)
                    model = model if previous_model == "unknown" else previous_model
                    usage = {key: max(value, before[key]) for key, value in usage.items()}
                responses[message_id] = stamp, model, usage
        if active:
            turns.setdefault(active_id, make_turn(active, terminal))

    data.prompts.extend(prompts.values())
    data.turns.extend(turn for turn in turns.values()
                      if turn.start < window.end
                      and (turn.end > window.start if turn.end is not None else window.contains(turn.start)))
    for stamp, model, usage in responses.values():
        writes = max(usage["cache_creation_input_tokens"],
                     usage["ephemeral_5m_input_tokens"] + usage["ephemeral_1h_input_tokens"])
        record = Usage(stamp, model, usage["input_tokens"], usage["cache_read_input_tokens"],
                       writes, usage["output_tokens"], usage["ephemeral_1h_input_tokens"])
        if window.contains(stamp) and record.tokens:
            data.usage.append(record)
    for tool_id, (stamp, category) in tools.items():
        if window.contains(stamp):
            languages = tuple(sorted(edited.get(tool_id, ()))) if tool_id in successful else ()
            data.tools.append(ToolCall(stamp, category, languages))
    return data


def make_turn(prompt, terminal):
    end = terminal if terminal is not None and terminal >= prompt.time else None
    return Turn(prompt.thread, prompt.time, end, prompt.project,
                "completed" if end is not None else "open", estimated=end is not None)
