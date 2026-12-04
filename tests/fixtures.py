"""Small synthetic transcript fixtures for tests and manual verification."""

import json
from pathlib import Path


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def claude_fixture(root: Path):
    def row(kind, second, identity, message=None, **extra):
        return {"type": kind, "timestamp": f"2026-03-05T21:16:{second:02d}Z", "uuid": identity,
                "cwd": "/synthetic/Claude Example", "sessionId": "c1", "message": message, **extra}
    first = row("user", 1, "prompt1", {"content": "Please review. Synthetic private prompt."})
    response = row("assistant", 5, "row2", {"id": "message0", "model": "claude-sonnet-4-6",
                   "usage": {"input_tokens": 10, "cache_read_input_tokens": 8, "output_tokens": 3},
                   "content": [{"type": "tool_use", "name": "Edit", "id": "tool1",
                                "input": {"file_path": "/synthetic/secret_file.py"}}]})
    repeated = row("assistant", 5, "row3", {"id": "message0", "model": "claude-sonnet-4-6",
                   "stop_reason": "tool_use", "usage": {"input_tokens": 10, "cache_read_input_tokens": 8,
                                                       "output_tokens": 9}, "content": []})
    result = row("user", 8, "row4", {"content": [{"type": "tool_result", "tool_use_id": "tool1",
                                                "content": "Nope! Tool result, never a human prompt."}]})
    final = row("assistant", 17, "row5", {"id": "message1", "model": "claude-sonnet-4-6",
                "stop_reason": "end_turn", "usage": {"output_tokens": 20},
                "content": [{"type": "text", "text": "Done."}]})
    second = row("user", 22, "prompt2", {"content": "Nope, still broken."})
    interruption = row("user", 24, "row6", {"content": "[Request interrupted by user]"})
    third = row("user", 35, "prompt3", {"content": "Need a writeup."})
    write_jsonl(root / "projects" / "-synthetic-claude" / "c1.jsonl",
                [first, response, repeated, result, final, second, interruption, third])


def codex_fixture(root: Path):
    def row(kind, second, **payload):
        return {"type": kind, "timestamp": f"2026-03-05T21:18:{second:02d}Z", "payload": payload}
    def event(tag, second, **payload):
        return row("event_msg", second, type=tag, **payload)
    def usage(input_tokens, cached_input, output_tokens):
        return {"input_tokens": input_tokens, "cached_input_tokens": cached_input,
                "output_tokens": output_tokens, "total_tokens": input_tokens + output_tokens}
    rows = [
        row("session_meta", 0, id="c1", cwd="/synthetic/Codex Example"),
        event("task_started", 1, turn_id="first"),
        row("turn_context", 1, turn_id="first", model="gpt-5.2"),
        event("user_message", 2, turn_id="first", message="Please review. Synthetic private prompt."),
        event("item_completed", 2, turn_id="first", item={"type": "UserMessage", "id": "prompt1",
              "content": [{"type": "text", "text": "Please review. Synthetic private prompt."}]}),
        row("response_item", 3, type="function_call", name="exec_command", call_id="call1",
            arguments='{"cmd":"rg test"}'),
        event("token_count", 3, info={"total_token_usage": usage(80, 60, 10),
                                    "last_token_usage": usage(80, 60, 10)}),
        row("token_usage_record", 3, turn_id="first", response_id="response1", usage=usage(80, 60, 10)),
        row("token_usage_record", 3, turn_id="first", response_id="response1", usage=usage(80, 60, 10)),
        event("token_count", 4, info={"total_token_usage": usage(80, 60, 10),
                                    "last_token_usage": usage(80, 60, 10)}),
        event("task_complete", 8, turn_id="first", duration_ms=7000),
        event("task_started", 9, turn_id="second"),
        row("turn_context", 9, turn_id="second", model="gpt-5.3-codex"),
        event("user_message", 10, turn_id="second", message="STOP!!!"),
        event("token_count", 11, info={"total_token_usage": usage(180, 140, 50)}),
        row("turn_context", 12, turn_id="second", model="gpt-5.4"),
        event("token_count", 13, info={"total_token_usage": usage(290, 200, 100)}),
        event("turn_aborted", 19, turn_id="second"),
    ]
    write_jsonl(root / "sessions" / "rollout-c1.jsonl", rows)
    return rows
