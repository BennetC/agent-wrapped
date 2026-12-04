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

    def test_codex_desktop_fallback_without_rollouts(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            stamp = 1_772_748_000
            with closing(sqlite3.connect(root / "state_4.sqlite")) as db, db:
                db.execute("CREATE TABLE threads (id TEXT, cwd TEXT)")
                db.execute("INSERT INTO threads VALUES ('c1', '/synthetic/workspace')")
            with closing(sqlite3.connect(root / "thread_history_2.sqlite")) as db, db:
                db.execute("CREATE TABLE thread_turns (thread_id TEXT, turn_id TEXT, started_at INTEGER, completed_at INTEGER, status TEXT)")
                db.execute("INSERT INTO thread_turns VALUES ('c1','turn',?,?,'completed')", (stamp, stamp + 14))
                db.execute("CREATE TABLE thread_items (thread_id TEXT, turn_id TEXT, item_type TEXT, item_json TEXT)")
                db.execute("INSERT INTO thread_items VALUES ('c1','turn','userMessage',?)", (
                    '{"type":"userMessage","content":[{"type":"text","text":"Bitte review"}]}',
                ))
            data = codex.collect(root, Window.for_year(2026))
        self.assertEqual(data.coverage["state_sqlite"], 1)
        self.assertEqual(data.coverage["thread_history_sqlite"], 1)
        self.assertEqual(len(data.turns), 1)
        self.assertEqual(len(data.prompts), 1)
        self.assertTrue(data.prompts[0].polite)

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
