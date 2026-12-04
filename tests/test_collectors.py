from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from agent_wrapped.collectors import claude_code, codex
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


if __name__ == "__main__":
    unittest.main()
