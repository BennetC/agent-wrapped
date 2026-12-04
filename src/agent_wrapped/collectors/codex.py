"""Read Codex rollouts and enrich them with the optional Desktop SQLite projection."""

from collections import defaultdict
from contextlib import closing, contextmanager
import json
from pathlib import Path
import re
import sqlite3

from ..analytics.anonymize import PROJECT_PREFIX, clean_label, workspace_key
from ..analytics.signals import inspect_prompt
from ..schema import SourceData, ToolCall, Turn, Usage, Window, epoch
from .common import CLAUDE_TOOLS, blocks, count, decode, language, lines, model_name, obj, safe_paths

WORKTREE = re.compile(r"(?:^|/)\.codex/worktrees/[^/]+/([^/]+)(?:/|$)", re.I)
REPO_URL = re.compile(r"^(?:https?://|ssh://|git://)?(?:[^@/\s]+@)?([^:/\s]+)[:/](.+?)(?:\.git)?/?$", re.I)

START = {"task_started", "turn_started"}
END = {"task_complete", "turn_complete", "turn_aborted", "turn_interrupted"}
FIELDS = ("input_tokens", "cached_input_tokens", "cache_write_input_tokens",
          "output_tokens", "total_tokens")
ITEM_TYPES = {"userMessage", "commandExecution", "mcpToolCall", "fileChange",
              "collabAgentToolCall", "webSearch"}
HEADER = re.compile(rb'"type"\s*:\s*"([\w.]+)"')
PAYLOAD = re.compile(rb'"payload"\s*:\s*\{\s*"type"\s*:\s*"([\w.]+)"')
INTEREST = {kind.encode() for kind in START | END | {"user_message", "token_count",
            "item_completed", "exec_command_begin", "patch_apply_begin", "web_search_end",
            "function_call", "custom_tool_call", "web_search_call", "message"}}
IGNORED_ITEMS = tuple(f'"type":"{kind}"'.encode() for kind in (
    "Reasoning", "AgentMessage", "Plan", "ContextCompaction", "FunctionCallOutput",
    "SubAgentActivity",
))
PATCH = re.compile(r"^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$", re.M)
SEARCH = re.compile(r"(?:^|[;&|]\s*)(?:rg|grep|find|fd|ls|cat|sed|head|tail|less|readlink|stat)\b")
CODEX_TOOLS = {
    "exec_command": "Shell", "shell": "Shell", "shell_command": "Shell",
    "local_shell": "Shell", "apply_patch": "File edits", "read_file": "Search / read",
    "list_dir": "Search / read", "search": "Search / read", "grep": "Search / read",
    "rg": "Search / read", "web.run": "MCP / web", "web_search": "MCP / web",
    "spawn_agent": "Subagents", **CLAUDE_TOOLS,
}


def _version(path):
    suffix = path.stem.rsplit("_", 1)[-1]
    return int(suffix) if suffix.isdecimal() else -1


@contextmanager
def _database(root, prefix, table, required, coverage):
    files = root.glob(prefix + "_*.sqlite")
    for path in sorted(files, key=_version, reverse=True):
        try:
            if not path.resolve().is_relative_to(root):
                continue
            db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only = ON")
            db.execute("BEGIN")
            if required <= _columns(db, table):
                break
            db.close()
        except (OSError, sqlite3.Error):
            if "db" in locals():
                db.close()
    else:
        yield None
        return
    with closing(db):
        coverage[prefix + "_sqlite"] = 1
        yield db


def _columns(db, table):
    return {row[1] for row in db.execute(f'PRAGMA table_info("{table}")')}


def _select(db, table, fields, clause="", parameters=()):
    columns = _columns(db, table)
    projection = ", ".join(f'"{field}"' if field in columns else f'NULL AS "{field}"'
                           for field in fields)
    return db.execute(f'SELECT {projection} FROM "{table}" {clause}', parameters)


def _paths(root):
    return sorted(set(safe_paths(root / "sessions", "**/*.jsonl", root) +
                      safe_paths(root / "archived_sessions", "**/*.jsonl", root)))


def available(root: Path) -> bool:
    root = root.resolve()
    return bool(_paths(root) or safe_paths(root, "thread_history_*.sqlite", root)
                or safe_paths(root, "state_*.sqlite", root))


def _records(path, coverage):
    for line in lines(path, coverage):
        prefix = line[:850]
        header = HEADER.search(prefix)
        if header is None:
            yield decode(line, coverage)
            continue
        category = header[1]
        if category in (b"event_msg", b"response_item"):
            kind = PAYLOAD.search(prefix)
            if kind is not None and kind[1] not in INTEREST:
                continue
            if (kind and kind[1] == b"item_completed"
                    and any(marker in prefix for marker in IGNORED_ITEMS)):
                continue
            if kind and kind[1] == b"message" and b'"client_authored":true' not in line:
                # The dedicated user event is the usual source. Assistant messages dominate rollouts.
                if b'"role":"user"' not in prefix and b'"role": "user"' not in prefix:
                    continue
        elif category not in (b"session_meta", b"turn_context", b"token_usage_record"):
            continue
        yield decode(line, coverage)


def _tokens(value):
    counters = obj(value)
    return {key: count(counters.get(key)) for key in FIELDS if key in counters}


def _usage(stamp, model, counters):
    total_input = counters.get("input_tokens", 0)
    reading = min(total_input, counters.get("cached_input_tokens", 0))
    writing = min(total_input - reading, counters.get("cache_write_input_tokens", 0))
    output = counters.get("output_tokens", 0)
    extra = max(0, counters.get("total_tokens", 0) - total_input - output)
    return Usage(stamp, model, total_input - reading - writing, reading, writing, output, other=extra)


def _observed_delta(totals, previous, last):
    if not totals:
        return {}
    if previous:
        keys = totals.keys() & previous.keys()
        if keys and all(totals[key] >= previous[key] for key in keys):
            return {key: totals[key] - previous[key] for key in keys}
    # A reset or first observation is safe only when the latest response accounts for the whole sample.
    if last and totals == last:
        return last
    return {}


def _text(content):
    return "\n".join(item["text"] for item in blocks(content)
                     if item.get("type") in ("text", "input_text") and isinstance(item.get("text"), str))


def _command_category(item):
    actions = [item.get("parsed_cmd"), item.get("commandActions")]
    for action_list in actions:
        if isinstance(action_list, list) and action_list:
            kinds = {str(obj(action).get("type")) for action in action_list}
            if kinds <= {"read", "list_files", "search", "listFiles"}:
                return "Search / read"
    command = item.get("command") or item.get("cmd")
    if isinstance(command, list):
        command = " ".join(part for part in command if isinstance(part, str))
    return "Search / read" if isinstance(command, str) and SEARCH.search(command) else "Shell"


def _file_languages(changes):
    paths = changes if isinstance(changes, dict) else []
    if isinstance(changes, list):
        paths = [obj(item).get("path") for item in changes]
    return tuple(sorted({value for path in paths if (value := language(path))}))


def _item_call(item, stamp):
    kind = str(item.get("type", "")).casefold()
    if kind == "commandexecution":
        if item.get("source") in ("user", "userShell"):
            return None
        return ToolCall(stamp, _command_category(item))
    if kind == "filechange":
        status = str(item.get("status", "completed")).casefold()
        langs = _file_languages(item.get("changes")) if status in ("completed", "succeeded", "success") else ()
        return ToolCall(stamp, "File edits", langs)
    if kind in ("websearch", "mcptoolcall") or (kind == "extension" and item.get("kind") == "web_search"):
        return ToolCall(stamp, "MCP / web")
    if kind == "collabagenttoolcall" and item.get("tool") in ("spawnAgent", "spawn_agent"):
        return ToolCall(stamp, "Subagents")
    return None


def _raw_call(item, stamp):
    name = item.get("name")
    namespace = item.get("namespace")
    kind = item.get("type")
    if not isinstance(name, str):
        name = ""
    if kind in ("web_search_call", "web_search_end"):
        return ToolCall(stamp, "MCP / web")
    if kind == "exec_command_begin":
        return ToolCall(stamp, _command_category(item))
    if kind == "patch_apply_begin":
        return ToolCall(stamp, "File edits", _file_languages(item.get("changes")))
    category = CODEX_TOOLS.get(name)
    if category is None and (name.startswith("mcp__") or (
        isinstance(namespace, str) and namespace.startswith("mcp")
    )):
        category = "MCP / web"
    if category is None:
        return None
    args = item.get("arguments") or item.get("input")
    if category == "File edits" and isinstance(args, str) and name == "apply_patch":
        return ToolCall(stamp, category, tuple(sorted({value for path in PATCH.findall(args)
                                                       if (value := language(path))})))
    if isinstance(args, str) and args.startswith("{"):
        try:
            args = obj(json.loads(args))
        except (ValueError, RecursionError):
            args = {}
    if category == "Shell":
        category = _command_category(obj(args))
    return ToolCall(stamp, category)


def _subagent(meta):
    source = meta.get("source")
    return bool(meta.get("thread_source") == "subagent" or meta.get("parent_thread_id")
                or meta.get("agent_role")
                or (isinstance(source, dict) and "subagent" in source)
                or (isinstance(source, str) and "subagent" in source.casefold()))


def _repo_info(url):
    if not isinstance(url, str) or not url.strip():
        return None
    match = REPO_URL.match(url.strip())
    if not match:
        return None
    host = match[1].casefold()
    path = match[2].strip("/").removesuffix(".git")
    if not path:
        return None
    slug = f"{host}/{path.casefold()}"
    name = clean_label(path.rsplit("/", 1)[-1])
    return (slug, name) if name else None


def _worktree_name(path):
    if not isinstance(path, str) or not path:
        return ""
    match = WORKTREE.search(path.replace("\\", "/"))
    return clean_label(match[1]) if match else ""


class _ProjectResolver:
    """Group Codex checkouts, worktrees, migrated paths, and git clones under one project key."""

    def __init__(self, threads, projects_by_id, project_roots):
        self.threads = threads
        self.projects_by_id = projects_by_id
        self.roots = []
        basename_hits = defaultdict(set)
        for root_path, project_name in project_roots:
            key = workspace_key(root_path)
            if not key or not project_name:
                continue
            self.roots.append((key.casefold(), project_name))
            base = key.rsplit("/", 1)[-1].casefold()
            if base:
                basename_hits[base].add(project_name)
        self.roots.sort(key=lambda item: -len(item[0]))
        self.unique_basenames = {base: next(iter(names)) for base, names in basename_hits.items() if len(names) == 1}
        self.repo_to_project = {}
        for info in threads.values():
            repo = _repo_info(info.get("git_origin_url"))
            if not repo:
                continue
            slug, _ = repo
            direct = self._from_id_or_path(info.get("project_id"), info.get("cwd"))
            if direct and direct.startswith(PROJECT_PREFIX):
                self.repo_to_project.setdefault(slug, direct)
        self._thread_cache = {}

    def _from_id_or_path(self, project_id, cwd):
        if project_id and project_id in self.projects_by_id:
            return f"{PROJECT_PREFIX}{self.projects_by_id[project_id]}"
        raw = cwd if isinstance(cwd, str) else ""
        wt = _worktree_name(raw)
        if wt:
            mapped = self.unique_basenames.get(wt.casefold())
            if mapped:
                return f"{PROJECT_PREFIX}{mapped}"
        key = workspace_key(raw)
        if not key:
            return ""
        lowered = key.casefold()
        for root_prefix, project_name in self.roots:
            if lowered == root_prefix or lowered.startswith(root_prefix + "/"):
                return f"{PROJECT_PREFIX}{project_name}"
        base = lowered.rsplit("/", 1)[-1]
        if base in self.unique_basenames:
            return f"{PROJECT_PREFIX}{self.unique_basenames[base]}"
        return ""

    def for_cwd(self, cwd, thread=None):
        info = self.threads.get(thread, {}) if thread else {}
        named = self._from_id_or_path(info.get("project_id"), cwd)
        if named:
            return named
        repo = _repo_info(info.get("git_origin_url"))
        if repo:
            slug, repo_name = repo
            return self.repo_to_project.get(slug, f"{PROJECT_PREFIX}{repo_name}")
        wt = _worktree_name(cwd)
        if wt:
            return f"{PROJECT_PREFIX}{wt}"
        return workspace_key(cwd)

    def for_thread(self, thread, seen=None):
        if not thread:
            return ""
        if thread in self._thread_cache:
            return self._thread_cache[thread]
        seen = set() if seen is None else seen
        if thread in seen:
            return ""
        seen.add(thread)
        info = self.threads.get(thread, {})
        resolved = self.for_cwd(info.get("cwd"), thread)
        if not resolved:
            parent = info.get("parent_thread_id") or info.get("attached_thread_parent_id")
            if parent:
                resolved = self.for_thread(str(parent), seen)
        self._thread_cache[thread] = resolved
        return resolved


def _read_rollout(path, data, threads, resolver, window):
    """Produce observation groups keyed by turn; prefer dedicated items over projections of them."""
    starts, ends, projects, models = {}, {}, {}, {}
    prompts, tools, usage = defaultdict(dict), defaultdict(dict), defaultdict(dict)
    previous = None
    active = None
    thread = path.stem[-36:] if len(path.stem) >= 36 else path.stem
    current_project = ""
    fallback_model = "unknown"
    child, boundary = False, None
    for sequence, row in enumerate(_records(path, data.coverage)):
        payload = obj(row.get("payload"))
        kind = row.get("type")
        if kind == "session_meta":
            thread = str(payload.get("id") or payload.get("session_id") or thread)
            info = threads.get(thread, {})
            current_project = resolver.for_cwd(payload.get("cwd"), thread) or resolver.for_thread(thread)
            # The state model is a current setting. Attribute historical usage using turn context.
            fallback_model = model_name(payload.get("model"))
            child = _subagent(payload) or _subagent(info)
            marker = payload.get("subagent_history_start_ordinal")
            boundary = marker if type(marker) is int else None
            if (payload.get("forked_from_id") or payload.get("parent_thread_id")) and boundary is None:
                data.coverage["inherited_boundaries_unknown"] += 1
            created = epoch(payload.get("timestamp")) or epoch(row.get("timestamp"))
            if created is not None and window.contains(created):
                data.sessions[thread] = data.sessions.get(thread, False) or child
            continue
        ordinal = row.get("ordinal")
        metadata = obj(row.get("metadata"))
        if boundary is not None and type(ordinal) is int and ordinal <= boundary:
            continue
        stamp = epoch(row.get("timestamp"))
        if stamp is None:
            continue
        tag = payload.get("type")
        tag = tag if isinstance(tag, str) else ""
        inner = obj(payload.get("internal_chat_message_metadata_passthrough"))
        turn_id = str(payload.get("turn_id") or inner.get("turn_id") or active or "")
        if kind == "turn_context":
            if turn_id:
                seen_model = model_name(payload.get("model"))
                if seen_model != "unknown":
                    models[turn_id] = seen_model
                current_project = resolver.for_cwd(payload.get("cwd"), thread) or current_project
                projects[turn_id] = current_project
            continue
        if kind == "event_msg" and tag in START:
            if turn_id and turn_id != active:
                if active and active not in ends:
                    ends[active] = (None, "open", None)
                starts.setdefault(turn_id, epoch(payload.get("started_at")) or stamp)
                projects.setdefault(turn_id, current_project)
                active = turn_id
            continue
        if kind == "event_msg" and tag in END and turn_id:
            closed = epoch(payload.get("completed_at")) or stamp
            duration = count(payload.get("duration_ms"))
            explicit = epoch(payload.get("started_at"))
            if explicit is None and turn_id not in starts and duration:
                explicit = closed - duration / 1000
            status = "interrupted" if tag in {"turn_aborted", "turn_interrupted"} else (
                "failed" if payload.get("error") else "completed")
            ends[turn_id] = (closed, status, explicit)
            if active == turn_id:
                active = None
            continue
        if kind == "event_msg" and tag == "token_count":
            info = obj(payload.get("info"))
            totals = _tokens(info.get("total_token_usage"))
            if not totals:
                continue
            delta = _observed_delta(totals, previous, _tokens(info.get("last_token_usage")))
            if previous is not None and any(totals[key] < previous[key] for key in totals.keys() & previous.keys()):
                data.coverage["counter_resets"] += 1
            previous = totals
            if turn_id and window.contains(stamp) and any(delta.values()):
                observed = _usage(stamp, models.get(turn_id, fallback_model), delta)
                usage[turn_id].setdefault(0, {})[sequence] = observed
            continue
        if not window.contains(stamp):
            continue
        if kind == "token_usage_record" and turn_id:
            typed = _tokens(payload.get("usage"))
            if any(typed.values()):
                model = model_name(payload.get("model"))
                if model == "unknown":
                    model = models.get(turn_id, fallback_model)
                observed = _usage(stamp, model, typed)
                usage[turn_id].setdefault(1, {})[str(payload.get("response_id") or sequence)] = observed
            continue
        item = obj(payload.get("item"))
        item_type = str(item.get("type", "")).casefold()
        item_time = epoch(payload.get("started_at_ms")) or stamp
        group = turn_id or f"{thread}:{sequence}"
        turn_model = models.get(turn_id, "")
        if not turn_model and fallback_model != "unknown":
            turn_model = fallback_model
        if (kind == "event_msg" and tag == "item_completed" and item_type == "usermessage"
                and not (child or item.get("inherited") or metadata.get("inherited_user_message"))):
            if window.contains(item_time):
                _add_prompt(prompts, group, 2, item.get("id") or sequence, thread, item_time,
                            projects.get(turn_id, current_project), _text(item.get("content")), turn_model)
        elif kind == "event_msg" and tag == "user_message" and not child:
            message = payload.get("message")
            if isinstance(message, str):
                _add_prompt(prompts, group, 1, payload.get("id") or sequence, thread, stamp,
                            projects.get(turn_id, current_project), message, turn_model)
        elif (kind == "response_item" and tag == "message" and payload.get("role") == "user"
              and metadata.get("client_authored") and not metadata.get("inherited_user_message")
              and not child):
            _add_prompt(prompts, group, 0, payload.get("id") or sequence, thread, stamp,
                        projects.get(turn_id, current_project), _text(payload.get("content")), turn_model)
        call = None
        if kind == "event_msg" and tag == "item_completed":
            call = _item_call(item, stamp)
        elif kind == "response_item" and tag in ("function_call", "custom_tool_call", "web_search_call"):
            call = _raw_call(payload, stamp)
        elif kind == "event_msg" and tag in ("exec_command_begin", "patch_apply_begin", "web_search_end"):
            call = _raw_call(payload, stamp)
        if call:
            priority = 2 if item else 1 if kind == "event_msg" else 0
            call_id = item.get("id") or payload.get("call_id") or payload.get("id") or sequence
            tools[group].setdefault(call.category, {}).setdefault(priority, {})[str(call_id)] = call

    for turn_id, ranked in prompts.items():
        resolved_model = models.get(turn_id)
        if not resolved_model:
            continue
        for group in ranked.values():
            for key, prompt in list(group.items()):
                if not prompt.model:
                    group[key] = prompt.__class__(
                        prompt.thread, prompt.time, prompt.project, prompt.words,
                        prompt.polite, prompt.pushback, prompt.emphatic,
                        prompt.review, prompt.revision, resolved_model,
                    )

    turns = {}
    for turn_id in starts.keys() | ends.keys():
        end, status, explicit = ends.get(turn_id, (None, "open", None))
        start = explicit if explicit is not None else starts.get(turn_id)
        if start is not None:
            turns[turn_id] = Turn(thread, start, end, projects.get(turn_id, current_project), status,
                                  subagent=child)
    return thread, turns, prompts, tools, usage


def _add_prompt(prompts, turn, rank, key, thread, stamp, project, message, model=""):
    prompt = inspect_prompt(thread, stamp, project, message, model)
    if prompt is not None:
        prompts[turn].setdefault(rank, {})[str(key)] = prompt


def _merge_turns(target, incoming):
    for key, turn in incoming.items():
        existing = target.get(key)
        if existing is None or (existing.end is None and turn.end is not None):
            target[key] = turn


def _state(root, data):
    threads = {}
    projects_by_id = {}
    project_roots = []
    try:
        with _database(root, "state", "threads", {"id"}, data.coverage) as db:
            if db is not None:
                fields = (
                    "id", "cwd", "source", "thread_source", "rollout_path", "agent_role",
                    "created_at_ms", "created_at", "updated_at_ms", "updated_at",
                    "tokens_used", "git_origin_url", "project_id", "model", "attached_thread_parent_id",
                )
                threads.update((str(row["id"]), dict(row)) for row in _select(db, "threads", fields))
                if {"parent_thread_id", "child_thread_id"} <= _columns(db, "thread_spawn_edges"):
                    for parent, child in db.execute("SELECT parent_thread_id, child_thread_id FROM thread_spawn_edges"):
                        if child in threads:
                            threads[child]["parent_thread_id"] = parent
                if {"id", "name"} <= _columns(db, "projects"):
                    for pid, name in db.execute("SELECT id, name FROM projects"):
                        cleaned = clean_label(str(name or ""))
                        if pid and cleaned:
                            projects_by_id[str(pid)] = cleaned
                if {"project_id", "path"} <= _columns(db, "project_roots"):
                    for pid, path in db.execute("SELECT project_id, path FROM project_roots"):
                        if str(pid) in projects_by_id and isinstance(path, str) and path:
                            project_roots.append((path, projects_by_id[str(pid)]))
    except sqlite3.Error:
        data.coverage["sqlite_read_errors"] += 1
    return threads, _ProjectResolver(threads, projects_by_id, project_roots)


def _desktop(root, data, threads, resolver, turns, prompts, tools, window):
    fields = ("thread_id", "turn_id", "started_at", "completed_at", "duration_ms", "status")
    required = {"thread_id", "turn_id", "started_at", "completed_at"}
    try:
        with _database(root, "thread_history", "thread_turns", required, data.coverage) as db:
            if db is None:
                return
            missing = []
            for row in _select(db, "thread_turns", fields):
                key = str(row["turn_id"])
                thread = str(row["thread_id"])
                start, end = epoch(row["started_at"]), epoch(row["completed_at"])
                logged_bounds = start is not None and end is not None and end >= start
                if start is None and end is not None and count(row["duration_ms"]):
                    start = end - row["duration_ms"] / 1000
                if start is None or start >= window.end or (end or start) < window.start:
                    continue
                metadata = threads.get(thread, {})
                project = resolver.for_thread(thread)
                current = turns.get(key)
                status = str(row["status"] or "open")
                if logged_bounds or current is None or (current.end is None and end is not None):
                    observed_project = current.project if current and current.project else project
                    turns[key] = Turn(thread, start, end, observed_project, status,
                                      subagent=_subagent(metadata) or bool(current and current.subagent))
                if key not in prompts or key not in tools:
                    missing.append((thread, key, start, project))

            if not {"thread_id", "turn_id", "item_type", "item_json"} <= _columns(db, "thread_items"):
                return
            fields = ("item_type", "item_json", "item_id", "created_at_ms", "started_at_ms")
            for thread, key, start, project in missing:
                filter_types = ("userMessage",) if key in tools else tuple(sorted(ITEM_TYPES))
                filter_slots = ", ".join("?" for _ in filter_types)
                clause = f"WHERE thread_id=? AND turn_id=? AND item_type IN ({filter_slots})"
                for index, row in enumerate(_select(db, "thread_items", fields, clause, (
                    thread, key, *filter_types,
                ))):
                    stamp = epoch(row["started_at_ms"]) or epoch(row["created_at_ms"]) or start
                    raw = row["item_json"]
                    if not window.contains(stamp) or not isinstance(raw, (str, bytes)):
                        continue
                    if row["item_type"] == "userMessage" and (key in prompts or turns[key].subagent):
                        continue
                    item = decode(raw, data.coverage)
                    item_id = row["item_id"] or index
                    if row["item_type"] == "userMessage":
                        thread_model = model_name(threads.get(thread, {}).get("model"))
                        _add_prompt(prompts, key, 3, item_id, thread, stamp, project,
                                    _text(item.get("content")), "" if thread_model == "unknown" else thread_model)
                    elif (call := _item_call(item, stamp)) is not None:
                        tools[key].setdefault(call.category, {}).setdefault(3, {})[str(item_id)] = call
    except sqlite3.Error:
        data.coverage["sqlite_read_errors"] += 1


def collect(root: Path, window: Window) -> SourceData:
    root = root.resolve()
    data = SourceData("codex")
    threads, resolver = _state(root, data)
    paths = set(_paths(root))
    path_to_threads = defaultdict(set)
    recorded_total = 0
    for thread, metadata in threads.items():
        created = epoch(metadata.get("created_at_ms")) or epoch(metadata.get("created_at"))
        updated = epoch(metadata.get("updated_at_ms")) or epoch(metadata.get("updated_at"))
        active_in_window = (
            (created is not None and window.contains(created))
            or (updated is not None and window.contains(updated))
        )
        if active_in_window:
            data.sessions[thread] = _subagent(metadata)
            recorded_total += count(metadata.get("tokens_used"))
        stored = metadata.get("rollout_path")
        if not isinstance(stored, str) or not stored:
            continue
        try:
            path = Path(stored)
            path = (root / path).resolve()
            if path.is_relative_to(root) and path.suffix == ".jsonl" and path.is_file():
                paths.add(path)
                path_to_threads[path].add(thread)
        except (OSError, RuntimeError):
            continue
    data.recorded_tokens = recorded_total
    data.coverage["transcripts"] = len(paths)
    turns, prompts, tools, usage = {}, defaultdict(dict), defaultdict(dict), defaultdict(dict)
    rollout_usage_threads = set()
    for path in sorted(paths):
        rollout_thread, source_turns, source_prompts, source_tools, source_usage = _read_rollout(
            path, data, threads, resolver, window
        )
        if source_usage:
            rollout_usage_threads.add(rollout_thread)
            rollout_usage_threads.update(path_to_threads.get(path, ()))
            file_tid = path.stem[-36:] if len(path.stem) >= 36 else path.stem
            if file_tid in threads:
                rollout_usage_threads.add(file_tid)
        _merge_turns(turns, source_turns)
        for key, groups in source_prompts.items():
            for priority, group in groups.items():
                previous = prompts[key].get(priority, {})
                if len(group) > len(previous):
                    prompts[key][priority] = group
        for key, categories in source_tools.items():
            for category, groups in categories.items():
                best = tools[key].setdefault(category, {})
                for priority, group in groups.items():
                    if len(group) > len(best.get(priority, {})):
                        best[priority] = group
        for key, groups in source_usage.items():
            for priority, group in groups.items():
                previous = usage[key].get(priority, {})
                if len(group) > len(previous):
                    usage[key][priority] = group
    _desktop(root, data, threads, resolver, turns, prompts, tools, window)
    data.turns.extend(turn for turn in turns.values()
                      if turn.start < window.end
                      and (turn.end > window.start if turn.end is not None else window.contains(turn.start)))
    for groups in prompts.values():
        data.prompts.extend(groups[max(groups)].values())
    for categories in tools.values():
        for groups in categories.values():
            data.tools.extend(groups[max(groups)].values())
    for groups in usage.values():
        rank = max(groups)
        records = groups[rank].values()
        data.coverage["response_usage" if rank else "counter_delta_usage"] += len(records)
        data.usage.extend(records)
    for thread, metadata in threads.items():
        if thread in rollout_usage_threads:
            continue
        state_tokens = count(metadata.get("tokens_used"))
        if not state_tokens:
            continue
        stamp = (epoch(metadata.get("updated_at_ms")) or epoch(metadata.get("updated_at"))
                 or epoch(metadata.get("created_at_ms")) or epoch(metadata.get("created_at")))
        if stamp is not None and window.contains(stamp):
            data.usage.append(Usage(stamp, model_name(metadata.get("model")), other=state_tokens))
            data.coverage["state_counter_usage"] += 1
    return data
