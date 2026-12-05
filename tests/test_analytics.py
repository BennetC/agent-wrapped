from datetime import date, datetime
from decimal import Decimal
import unittest

from agent_wrapped.analytics.anonymize import project_labels, workspace_key
from agent_wrapped.analytics.pricing import Cost, rate_at
from agent_wrapped.analytics.signals import behavior, inspect_prompt
from agent_wrapped.analytics.timing import clip, interval_metrics
from agent_wrapped.collectors.unify import merge
from agent_wrapped.render.build import build_html
from agent_wrapped.schema import Prompt, SourceData, Turn, Usage, Window


class TimingTests(unittest.TestCase):
    def test_overlap_touching_and_invalid_intervals(self):
        self.assertEqual(interval_metrics([(0, 10), (2, 8), (10, 14), (3, 5),
                                           (13, 16), (20, 20), (22, 21)]),
                         {"agent_seconds": 25, "wall_seconds": 16, "peak_concurrent": 3})
        self.assertEqual(interval_metrics([(1, 2), (2, 3)])["peak_concurrent"], 1)
        self.assertEqual(interval_metrics([])["wall_seconds"], 0)

    def test_clip(self):
        window = Window.for_year(2026)
        self.assertEqual(clip(window.start - 20, window.start + 10, window),
                         (window.start, window.start + 10))
        self.assertIsNone(clip(window.start - 20, window.start, window))
        self.assertIsNone(clip(window.start, None, window))


class PricingTests(unittest.TestCase):
    def test_known_historical_rate_changes_and_snapshot(self):
        first, fallback = rate_at("codex", "gpt-5.6-sol", date(2026, 8, 20))
        after, post_fallback = rate_at("codex", "gpt-5.6-sol-2026-08-20", date(2026, 8, 21))
        self.assertEqual((first.input, after.input), (Decimal("5"), Decimal("4")))
        self.assertFalse(fallback or post_fallback)
        terra, _ = rate_at("codex", "gpt-5.6-terra", date(2026, 7, 29))
        self.assertEqual(terra.input, Decimal("2.50"))
        self.assertTrue(rate_at("claude", "claude-opus-4-9", date(2026, 8, 1))[1])
        self.assertTrue(rate_at("codex", "gpt-6.2-sol", date(2026, 10, 1))[1])
        self.assertTrue(rate_at("claude", "claude-mythos-preview", date(2026, 11, 1))[1])

    def test_cache_savings_and_cost_rollup(self):
        stamp = datetime(2026, 3, 1, 12).timestamp()
        cost = Cost()
        cost.add("codex", Usage(stamp, "gpt-5.2", 1_000_000, 1_000_000, 0, 1_000_000))
        cost.add("claude", Usage(stamp, "claude-sonnet-4-6", 1_000_000, 1_000_000,
                                 1_000_000, 1_000_000, 400_000))
        cost.add("codex", Usage(stamp, "unknown", other=8_000_000))
        totals = cost.summary()
        self.assertEqual(totals["estimate_usd"], 38.875)
        self.assertEqual(totals["cache_savings_usd"], 2.625)
        self.assertEqual(totals["by_month"], {"2026-03": 38.875})
        self.assertEqual(totals["fallback_records"], 0)
        self.assertAlmostEqual(sum(record["share"] for record in totals["by_model"].values()), 1)

    def test_antigravity_gemini_effort_suffix_pricing_and_merge(self):
        rate, fallback = rate_at("antigravity", "gemini-4-neon-high", date(2026, 12, 5))
        self.assertFalse(fallback)
        self.assertEqual((rate.input, rate.read, rate.output), (Decimal("3"), Decimal(".15"), Decimal("15")))
        hydrogen, hydrogen_fallback = rate_at("antigravity", "gemini-4-hydrogen-tiered-high", date(2026, 12, 5))
        self.assertFalse(hydrogen_fallback)
        self.assertEqual((hydrogen.input, hydrogen.read, hydrogen.output),
                         (Decimal("1.50"), Decimal(".075"), Decimal("7.50")))
        self.assertTrue(rate_at("antigravity", "gemini-4-neon-high", date(2026, 11, 17))[1])
        claude_rate, claude_fallback = rate_at("antigravity", "claude-sonnet-4-6-high", date(2026, 12, 5))
        self.assertFalse(claude_fallback)
        self.assertEqual(claude_rate.input, Decimal("3"))
        window = Window.for_year(2026)
        stamp = datetime(2026, 12, 5, 15).timestamp()
        ag = SourceData("antigravity", [Prompt("ag-1", stamp, "", 5)], [
            Turn("ag-1", stamp, stamp + 30, "", "completed"),
        ], [Usage(stamp, "gemini-4-neon-high", 1_000_000, 1_000_000, 0, 500_000)])
        merged = merge([ag], window)
        self.assertEqual(merged.cost["estimate_usd"], 10.65)
        self.assertEqual(merged.cost["fallback_records"], 0)
        html = build_html(merged, "Test")
        self.assertIn("Antigravity", html)
        self.assertIn("Gemini 4 Neon High", html)


class SignalTests(unittest.TestCase):
    def test_excludes_code_paths_links_traces_and_paste(self):
        tick = chr(96)
        prompt = inspect_prompt("chat", 1, "key", (
            'Bitte take a look at "/tmp/still broken/test.md".\n'
            f"{tick * 3}text\nwrong STOP!!!\n{tick * 3}\n"
            f"Also check {tick}NOPE???{tick} and https://example.com/still-broken. "
            "Is it a stopwatch?\n"
            "Traceback (most recent call last):\n"
            '  File "main.py", line 12, in start\n'
            '    assert "wrong!!!"\n'
            "ValueError: still broken\n"
            + "still broken " * 25
        ))
        self.assertTrue(prompt.polite)
        self.assertFalse(prompt.pushback)
        self.assertFalse(prompt.emphatic)
        self.assertIsNone(inspect_prompt("chat", 1, "key", "<system-reminder>NOPE</system-reminder>"))
        marked = inspect_prompt("chat", 2, "key", "Das funktioniert nicht. STOPP!!!")
        self.assertTrue(marked.pushback and marked.emphatic)

    def test_retry_bursts_can_include_three_prompts(self):
        prompts = [Prompt("main", t, "", 3) for t in (1, 30, 70, 180, 190)]
        prompts += [Prompt("separate", 200, "", 2, polite=True)]
        stats = behavior(prompts, 1, 0, 0)
        self.assertEqual(stats["retry_bursts"], 2)
        self.assertEqual(stats["interruptions"], 1)
        self.assertEqual(stats["polite"], 1)


class PrivacyAndMergeTests(unittest.TestCase):
    def test_session_split_and_peak_count_unique_sessions(self):
        window = Window.for_year(2026)
        stamp = window.start + 100
        codex = SourceData("codex", turns=[
            Turn("main", stamp, stamp + 20, "", "completed"),
            Turn("main", stamp + 2, stamp + 8, "", "completed"),
            Turn("child", stamp + 3, stamp + 10, "", "completed", subagent=True),
        ], sessions={"main": False, "child": True, "child-without-timeline": True})
        claude = SourceData("claude", turns=[Turn("main", stamp + 4, stamp + 12, "", "completed")])
        report = merge([codex, claude], window)
        self.assertEqual(report.time["peak_concurrent"], 4)
        self.assertEqual(report.time["peak_concurrent_sessions"], 3)
        self.assertEqual(report.platforms["codex"]["main_sessions"], 1)
        self.assertEqual(report.platforms["codex"]["subagent_sessions"], 2)
        self.assertEqual(report.platforms["codex"]["sessions"], 3)
        html = build_html(report, "Test")
        self.assertIn("2 main chats, and the subagents had 2 of their own. This was a group project.", html)
        self.assertIn("<strong>3</strong> sessions running at once at the peak.", html)

    def test_codenames_are_stable_clean_and_hash_free(self):
        a = workspace_key(r"C:\Projects\Secret\.")
        b = workspace_key("/work/secret")
        self.assertEqual(a, "c:/projects/secret")
        codename_a = project_labels({a})[a].codename
        self.assertEqual(codename_a, project_labels({a, b})[a].codename)
        self.assertNotEqual(codename_a, project_labels({a, b})[b].codename)
        self.assertEqual(len(codename_a.split()), 3)
        self.assertTrue(codename_a.startswith("Project "))

    def test_prompt_evolution_across_months(self):
        early = [Prompt("e", datetime(2026, 8, 10, 12).timestamp() + i * 100, "", 30, review=(i < 1)) for i in range(12)]
        late = [Prompt("l", datetime(2026, 11, 10, 12).timestamp() + i * 100, "", 16, review=(i < 6)) for i in range(12)]
        stats = behavior(early + late, 0, 1, 0)
        evo = stats["evolution"]
        self.assertIsNotNone(evo)
        self.assertEqual((evo["early_label"], evo["late_label"]), ("Aug", "Nov"))
        self.assertEqual((evo["early_median_words"], evo["late_median_words"]), (30, 16))
        self.assertGreater(evo["late_review_rate"], evo["early_review_rate"])

    def test_merges_both_sources_and_exports_only_project_codenames(self):
        window = Window.for_year(2026)
        stamp = datetime(2026, 3, 5, 23).timestamp()
        path = "/a-path/super-secret-project"
        codex = SourceData("codex", [Prompt("same-id", stamp, path, 4)], [
            Turn("same-id", stamp, stamp + 100, path, "completed"),
        ], [Usage(stamp, "gpt-5.2", 100, 100, 0, 40)])
        claude = SourceData("claude", [Prompt("same-id", stamp + 30, path, 5)], [
            Turn("same-id", stamp + 25, stamp + 145, path, "completed", True),
        ], [Usage(stamp, "claude-sonnet-4-6", 200, 300, 10, 25)])
        merged = merge([codex, claude], window)
        self.assertEqual(merged.time["wall_seconds"], 145)
        self.assertEqual(merged.time["agent_seconds"], 220)
        self.assertEqual(merged.time["peak_concurrent"], 2)
        self.assertEqual(merged.time["estimated_turns"], 1)
        self.assertEqual(merged.clock["peak_hour"], 23)
        self.assertEqual(merged.clock["late_night_share"], 1)
        self.assertEqual(merged.behavior["retry_bursts"], 0)
        self.assertEqual(merged.peak["threads"], 2)
        self.assertEqual(sum(merged.daily.values()), 2)
        self.assertEqual(len(merged.projects), 1)
        self.assertEqual(merged.tokens["total"], 775)
        self.assertNotIn(path, str(merged.to_dict()))
        self.assertIn("super-secret-project", build_html(merged, "Test"))
        html = build_html(merged, "Test", anonymize=True)
        self.assertNotIn("super-secret-project", html)
        self.assertNotIn("super-secret-project", str(merged.to_dict(True)))
        self.assertIn("Codex &amp; Claude Code", html)
        self.assertEqual(html.count('<section class="chapter'), 16)
        self.assertEqual(html.count("data:image/jpeg;base64,"), 5)


if __name__ == "__main__":
    unittest.main()
