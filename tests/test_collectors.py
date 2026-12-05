from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from agent_wrapped.collectors import antigravity, claude_code, codex
from agent_wrapped.schema import Window
from fixtures import claude_fixture, codex_fixture, write_jsonl


class CollectorTests(unittest.TestCase):
    def test_codex_cli_only_and_mirrored_archive(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows = codex_fixture(root)
            write_jsonl(root / "archived_sessions" / "rollout-c1.jsonl", rows)
            data = codex.collect(root, Window.for_year(2026))
        self.assertEqual(len(data.turns), 2)
        self.assertEqual(len(data.prompts), 2)
        self.assertEqual([call.category for call in data.tools], ["Search / read"])
        self.assertEqual({usage.model: usage.tokens for usage in data.usage},
                         {"gpt-5.2": 90, "gpt-5.3-codex": 140, "gpt-5.4": 160})
        self.assertEqual(sum(usage.cache_read for usage in data.usage), 200)
        self.assertEqual({turn.status for turn in data.turns}, {"completed", "interrupted"})
        closed = next(turn for turn in data.turns if turn.status == "completed")
        self.assertEqual(closed.end - closed.start, 7)
        self.assertEqual(data.sessions, {"c1": False})

    def test_codex_desktop_fallback_without_rollouts(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            stamp = 1_772_748_000
            with closing(sqlite3.connect(root / "state_4.sqlite")) as db, db:
                db.execute("CREATE TABLE threads (id TEXT, cwd TEXT, thread_source TEXT, created_at INTEGER)")
                db.execute("INSERT INTO threads VALUES ('c1', '/synthetic/workspace', 'user', ?)", (stamp,))
                db.execute("INSERT INTO threads VALUES ('c2', '', 'subagent', ?)", (stamp,))
            with closing(sqlite3.connect(root / "thread_history_2.sqlite")) as db, db:
                db.execute("CREATE TABLE thread_turns (thread_id TEXT, turn_id TEXT, started_at INTEGER, completed_at INTEGER, status TEXT, duration_ms INTEGER)")
                db.execute("INSERT INTO thread_turns VALUES ('c1','turn',?,?,'completed',4000)", (stamp, stamp + 14))
                db.execute("CREATE TABLE thread_items (thread_id TEXT, turn_id TEXT, item_type TEXT, item_json TEXT)")
                db.execute("INSERT INTO thread_items VALUES ('c1','turn','userMessage',?)", (
                    '{"type":"userMessage","content":[{"type":"text","text":"Bitte review"}]}',
                ))
            data = codex.collect(root, Window.for_year(2026))
        self.assertEqual(data.coverage["state_sqlite"], 1)
        self.assertEqual(data.coverage["thread_history_sqlite"], 1)
        self.assertEqual(len(data.turns), 1)
        self.assertEqual(data.turns[0].end - data.turns[0].start, 14)
        self.assertEqual(len(data.prompts), 1)
        self.assertTrue(data.prompts[0].polite)
        self.assertEqual(data.sessions, {"c1": False, "c2": True})

    def test_codex_groups_worktrees_and_records_state_tokens(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            stamp = 1_772_748_000
            with closing(sqlite3.connect(root / "state_5.sqlite")) as db, db:
                db.execute("CREATE TABLE projects (id TEXT, name TEXT)")
                db.execute("CREATE TABLE project_roots (project_id TEXT, path TEXT)")
                db.execute("CREATE TABLE threads (id TEXT, cwd TEXT, source TEXT, created_at INTEGER, tokens_used INTEGER, git_origin_url TEXT, model TEXT)")
                db.execute("INSERT INTO projects VALUES ('p1', 'Orbit')")
                db.execute("INSERT INTO project_roots VALUES ('p1', '/work/Social-Tracker')")
                db.execute("INSERT INTO threads VALUES ('t1', '/work/Social-Tracker', 'cli', ?, 5000, 'https://github.com/u/Orbit.git', 'gpt-6.1-sol')", (stamp,))
                db.execute("INSERT INTO threads VALUES ('t2', '/home/.codex/worktrees/8d85/Social-Tracker', 'cli', ?, 3000, 'https://github.com/u/Orbit.git', 'gpt-6.2-sol')", (stamp,))
            with closing(sqlite3.connect(root / "thread_history_2.sqlite")) as db, db:
                db.execute("CREATE TABLE thread_turns (thread_id TEXT, turn_id TEXT, started_at INTEGER, completed_at INTEGER, status TEXT)")
                db.execute("INSERT INTO thread_turns VALUES ('t1','k1',?,?,'completed')", (stamp, stamp + 60))
                db.execute("INSERT INTO thread_turns VALUES ('t2','k2',?,?,'completed')", (stamp + 100, stamp + 160))
            data = codex.collect(root, Window.for_year(2026))
        self.assertEqual(data.recorded_tokens, 8000)
        self.assertEqual({turn.project for turn in data.turns}, {"project:Orbit"})
        self.assertEqual({u.model: u.other for u in data.usage}, {"gpt-6.1-sol": 5000, "gpt-6.2-sol": 3000})
        self.assertEqual(data.coverage["state_counter_usage"], 2)

    def test_codex_uses_closed_desktop_boundaries_when_both_sources_are_present(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows = codex_fixture(root)
            start = rows[1]["timestamp"]
            with closing(sqlite3.connect(root / "thread_history_2.sqlite")) as db, db:
                db.execute("CREATE TABLE thread_turns (thread_id TEXT, turn_id TEXT, started_at TEXT, completed_at TEXT, status TEXT)")
                db.execute("INSERT INTO thread_turns VALUES ('c1','first',?,?,'completed')",
                           (start, "2026-03-05T21:18:09Z"))
            data = codex.collect(root, Window.for_year(2026))
        closed = next(turn for turn in data.turns if turn.status == "completed")
        self.assertEqual(closed.end - closed.start, 8)
        self.assertEqual(closed.project, "/synthetic/Codex Example")

    def test_claude_counts_subagent_transcript_separately_from_parent(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            claude_fixture(root)
            rows = [{"type": "user", "timestamp": "2026-03-05T21:16:03Z", "sessionId": "c1",
                     "message": {"content": "Delegated task"}, "isSidechain": True, "agentId": "a1"}]
            write_jsonl(root / "projects" / "-synthetic-claude" / "c1" / "subagents" / "agent-a1.jsonl", rows)
            data = claude_code.collect(root, Window.for_year(2026))
        self.assertEqual(data.sessions, {"c1": False, "agent:a1": True})
        self.assertEqual(len(data.prompts), 3)

    def test_claude_response_groups_tools_and_turn_boundaries(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            claude_fixture(root)
            data = claude_code.collect(root, Window.for_year(2026))
        self.assertEqual(len(data.prompts), 3)
        self.assertEqual([turn.status for turn in data.turns], ["completed", "interrupted", "open"])
        self.assertEqual(data.turns[0].end - data.turns[0].start, 16)
        self.assertTrue(data.turns[0].estimated)
        self.assertIsNone(data.turns[-1].end)
        self.assertEqual(sum(usage.tokens for usage in data.usage), 47)
        self.assertEqual(data.tools[0].languages, ("Python",))

    def test_antigravity_transcript_turns_tokens_and_tools(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows = [
                {
                    "step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "status": "DONE",
                    "created_at": "2026-12-05T15:00:00Z",
                    "content": "<USER_REQUEST>\nPlease fix the parser\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\nmeta\n</ADDITIONAL_METADATA>",
                },
                {
                    "step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE",
                    "created_at": "2026-12-05T15:00:10Z", "model": "gemini-4-neon-high",
                    "input_tokens": 1000, "cache_read_tokens": 500, "output_tokens": 200,
                    "tool_calls": [{"name": "edit_file", "args": {"Path": '"/tmp/app.py"'}}, {"name": "invoke_subagent"}],
                },
                {
                    "step_index": 2, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE",
                    "created_at": "2026-12-05T15:00:40Z", "model": "gemini-4-neon-high",
                    "input_tokens": 300, "cache_read_tokens": 1200, "output_tokens": 100,
                    "content": "Fixed the parser.",
                },
                {
                    "step_index": 3, "source": "USER_EXPLICIT", "type": "USER_INPUT", "status": "DONE",
                    "created_at": "2026-12-05T15:02:00Z",
                    "content": "<USER_REQUEST>\nNow run tests\n</USER_REQUEST>",
                },
                {
                    "step_index": 4, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE",
                    "created_at": "2026-12-05T15:02:15Z", "model": "gemini-4-neon-high",
                    "input_tokens": 100, "cache_read_tokens": 1400, "output_tokens": 50,
                    "tool_calls": [{"name": "run_command"}],
                },
            ]
            write_jsonl(root / "brain" / "24587747-aed4-4ba1-a47c-24502ccfb9ad" / ".system_generated" / "logs" / "transcript.jsonl", rows)
            self.assertTrue(antigravity.available(root))
            data = antigravity.collect(root, Window.for_year(2026))
        self.assertEqual(len(data.prompts), 2)
        self.assertTrue(data.prompts[0].polite)
        self.assertEqual(data.prompts[0].model, "gemini-4-neon-high")
        self.assertEqual([t.status for t in data.turns], ["completed", "open"])
        self.assertEqual(data.turns[0].end - data.turns[0].start, 40)
        self.assertIsNone(data.turns[1].end)
        self.assertEqual(sum(u.tokens for u in data.usage), 4850)
        self.assertEqual(sum(u.cache_read for u in data.usage), 3100)
        self.assertEqual([c.category for c in data.tools], ["File edits", "Subagents", "Shell"])
        self.assertEqual(data.tools[0].languages, ("Python",))
        self.assertEqual(data.sessions, {"24587747-aed4-4ba1-a47c-24502ccfb9ad": False})

    def test_antigravity_discovers_app_cli_and_ide_or_uses_override(self):
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            for name in ("antigravity", "antigravity-cli", "antigravity-ide"):
                transcript = home / ".gemini" / name / "brain" / name / ".system_generated/logs/transcript.jsonl"
                write_jsonl(transcript, [
                    {"type": "USER_INPUT", "source": "USER_EXPLICIT", "step_index": 0,
                     "created_at": "2026-12-05T15:00:00Z", "content": "Please check this"},
                ])
            with patch("agent_wrapped.collectors.antigravity.Path.home", return_value=home):
                window = Window.for_year(2026)
                self.assertTrue(antigravity.available(None))
                data = antigravity.collect(None, window)
                single = antigravity.collect(home / ".gemini" / "antigravity-cli", window)
            self.assertEqual(data.coverage["transcripts"], 3)
            self.assertEqual(len(data.prompts), 3)
            self.assertEqual(list(single.sessions), ["antigravity-cli"])

    def test_antigravity_closes_turn_at_queued_prompt_without_overlap(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_jsonl(root / "brain/chat/.system_generated/logs/transcript.jsonl", [
                {"type": "USER_INPUT", "source": "USER_EXPLICIT", "step_index": 0,
                 "created_at": "2026-12-05T15:00:00Z", "content": "Check the parser"},
                {"type": "PLANNER_RESPONSE", "status": "DONE", "step_index": 1,
                 "created_at": "2026-12-05T15:02:00Z", "content": "Checked"},
                {"type": "USER_INPUT", "source": "USER_EXPLICIT", "step_index": 2,
                 "created_at": "2026-12-05T15:01:00Z", "content": "Review the test"},
                {"type": "PLANNER_RESPONSE", "status": "DONE", "step_index": 3,
                 "created_at": "2026-12-05T15:03:00Z", "content": "Reviewed"},
            ])
            first, second = antigravity.collect(root, Window.for_year(2026)).turns
        self.assertEqual(first.end, second.start)
        self.assertEqual(second.status, "completed")


if __name__ == "__main__":
    unittest.main()
