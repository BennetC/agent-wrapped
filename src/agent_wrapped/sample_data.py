"""A synthetic year of local observations, generated without reading any files."""

from datetime import datetime, timedelta
from random import Random

from .analytics.signals import inspect_prompt
from .schema import SourceData, ToolCall, Turn, Usage, Window

WORKSPACES = ("Moonshot Studio", "Tidal Notes", "Maple Workshop", "Night Transit")
LINES = (
    "Ship the next iteration and check the whole flow with the integration test.",
    "Please add an option that lets me filter the results by date.",
    "Danke, das passt.",
    "The dashboard is still broken. Can you reproduce the error on mobile?",
    "Rotate the puzzle.",
    "Before changing anything, review the existing pipeline and validate the snapshots in both preview and local builds. "
    "Please check that migration is idempotent and can resume after the worker stops, then report which checks you ran.",
    "Could you adjust the spacing and keep the labels visible when the numbers wrap?",
    "Nope, revert that last change.",
    "Try it again.",
    "Thanks for checking the output.",
    "Connect the two pieces and write the fixture for the edge case we just discussed.",
    "Check the output one more time.",
)
MODELS = {
    "codex": ("gpt-5.3-codex", "gpt-5.4", "gpt-5.5", "gpt-5.6-sol", "gpt-6.1-sol"),
    "claude": ("claude-sonnet-4-5", "claude-sonnet-4-6", "claude-opus-4-7",
               "claude-opus-4-8", "claude-sonnet-5-5"),
    "antigravity": ("gemini-2.5-pro", "gemini-3-flash", "gemini-4-hydrogen-tiered-high", "gemini-4-neon-high"),
}
DAY_HOURS = (9, 10, 10, 10, 11, 14, 14, 16, 20, 22, 23, 1)


def generate(window: Window, source="all") -> list[SourceData]:
    rng = Random(1977)
    year = window.year or 2026
    anchor = datetime(year, 1, 1)
    results = []
    for key in ("codex", "claude", "antigravity"):
        if source not in ("auto", "all", key):
            continue
        data = SourceData(key)
        for offset in range(354):
            if not (70 <= offset <= 90) and rng.random() > (0.63 if key == "codex" else 0.36):
                continue
            today = anchor + timedelta(days=offset)
            for batch in range(1 + (offset % 5 == 0) + (offset == 89) * 3):
                workspace = WORKSPACES[(offset + batch) % len(WORKSPACES)]
                thread = f"synthetic-{offset // 3}-{batch}"
                hour = DAY_HOURS[(offset // 4 + batch * 3) % len(DAY_HOURS)]
                start = today.replace(hour=hour, minute=rng.randrange(45)).timestamp()
                total_prompts = rng.randint(2, 12) + (offset == 89) * 12
                model = MODELS[key][min(today.month * len(MODELS[key]) // 13, len(MODELS[key]) - 1)]
                for index in range(total_prompts):
                    stamp = start + 35 * index if index < 3 and offset % 7 == 0 else start + 475 * index
                    prompt = inspect_prompt(thread, stamp, workspace, rng.choice(LINES), model)
                    if prompt:
                        data.prompts.append(prompt)
                    elapsed = rng.randrange(50, 640)
                    status = "interrupted" if rng.random() < .021 else "completed"
                    data.turns.append(Turn(thread, stamp, stamp + elapsed, workspace, status, key == "claude"))
                    if key == "codex" and rng.random() < .13:
                        data.turns.append(Turn(f"{thread}-child", stamp + 5, stamp + elapsed + 35,
                                               workspace, "completed", subagent=True))
                        data.tools.append(ToolCall(stamp + 5, "Subagents"))
                    for response in range(rng.randint(2, 7)):
                        writing = rng.randrange(6_000, 28_000) if key == "claude" and response == 0 else 0
                        data.usage.append(Usage(stamp + (response + 1) * 5, model, rng.randrange(500, 7_000),
                                                rng.randrange(35_000, 155_000), writing, rng.randrange(500, 4_000)))
                    lang = rng.choice(("TypeScript", "TypeScript", "Python", "Python", "Shell", "CSS"))
                    category = rng.choice(("Search / read", "Search / read", "Shell", "File edits", "MCP / web"))
                    data.tools.append(ToolCall(stamp + 12, category, (lang,) if category == "File edits" else ()))
        data.coverage["synthetic"] = 1
        results.append(data)
    return results
