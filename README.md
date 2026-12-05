# Agent Wrapped

Your year in Codex, Claude Code, and Antigravity, in 16 slides. Open one HTML file for an interactive story with a procedural soundtrack, beat-synced Auto-Play, and a 1080 × 1350 recap PNG.

![Synthetic Agent Wrapped demo cover](docs/demo.png)

## Try it

Run the synthetic demo without reading any local history. Use Python 3.10 or newer.

~~~sh
uvx --from git+https://github.com/BennetC/agent-wrapped.git agent-wrapped --demo --open
~~~

Generate your own story. The default edition is the current year, and the CLI includes whichever sources it finds.

~~~sh
uvx --from git+https://github.com/BennetC/agent-wrapped.git agent-wrapped --anonymize --open
~~~

From a local checkout, the generator can run without installing anything.

~~~sh
git clone https://github.com/BennetC/agent-wrapped.git
cd agent-wrapped
PYTHONPATH=src python3 -m agent_wrapped --demo --open
~~~

You can also use pipx with `pipx run --spec git+https://github.com/BennetC/agent-wrapped.git agent-wrapped --demo`. Installation tools may download the package and build tooling. The installed generator uses only the Python standard library.

## Make your edition

~~~sh
agent-wrapped --source all --year 2026 --name "Avery" --out wrapped.html
agent-wrapped --source codex --all-time --anonymize --json-out recap.json
agent-wrapped --source claude --claude-dir /path/to/claude-home
agent-wrapped --source antigravity --all-time --anonymize
~~~

| Option | What it does |
| --- | --- |
| `--source auto`, `all`, `codex`, `claude`, `antigravity` | Select local histories. Both `auto` and `all` include all available sources. |
| `--year YYYY`, `--all-time` | Use a local calendar year or all recorded dates. |
| `--name NAME` | Set the recap name. The default is your system username, or “Your” in the demo. |
| `--anonymize` | Write stable project codenames in both the HTML and JSON exports. |
| `--out PATH`, `--json-out PATH` | Write the story and, optionally, a versioned aggregate JSON file. |
| `--codex-dir PATH`, `--claude-dir PATH`, `--antigravity-dir PATH` | Read the selected source from a custom history directory. |
| `--demo`, `--open` | Generate a synthetic story or open the finished file in your browser. |

The default output is `agent-wrapped-YYYY.html` or `agent-wrapped-all-time.html`. Use the chapter pills, arrow keys, or a swipe to navigate. Turn on **Auto-Play** before pressing **Play my Wrapped**, or press **Space** while viewing a chapter. Auto-Play advances on the 112 BPM bar grid with two bars per chapter once synchronized. For a recording, enable your screen recorder’s system-audio capture and start on the cover. For a still, use **Save recap PNG** on the finale.

## Privacy and counts

Generation reads local history in place. The HTML embeds the artwork, fonts, and Web Audio score and works offline. There are no runtime network requests. Exports contain aggregate counts and display labels. Raw prompts, tool arguments, session IDs, and file paths stay out of both formats.

Use `--anonymize` before sharing a story file. **Hide projects** changes visible names and the downloaded PNG, while the HTML source still contains the original display names. If you also want a generic recap name, pass `--name Your`.

- **Codex** reads linked Desktop SQLite metadata and live or archived rollouts. CLI-only histories work from JSONL. Detailed usage comes from per-response records or legacy rollout counter increases. Recorded token totals can include Desktop lifetime counters for sessions created or active during the edition. For sessions without detailed usage, the current saved model is used when available. Lifetime counters can include tokens from outside the selected year.
- **Claude Code** reads project transcripts and deduplicates streamed usage by response ID. Timing uses logged durations when present, or an authored prompt and an observed terminal response. Partial and missing coverage is reported in the finale.
- **Antigravity** reads `brain/*/.system_generated/logs/transcript.jsonl` under `~/.gemini/antigravity`, `~/.gemini/antigravity-cli`, and `~/.gemini/antigravity-ide`. These transcripts supply authored prompts, tool calls, per-response input/cache-read/output tokens, and turn timing. Workspace labels require a working directory in the transcript. [Antigravity transcript locations](https://antigravity.google/docs/hooks)
- **API value** estimates standard, short-context API rates in USD by model and UTC usage date. Only records with an input, cache, or output breakdown contribute to the estimate. Unknown or pre-price models use GPT‑5.2, Claude Sonnet 4.6, or Gemini 4 Neon reference rates for the corresponding model provider. The finale reports fallback coverage and excludes premium tiers, separate tool fees, and subscription charges. [OpenAI pricing](https://developers.openai.com/api/docs/pricing) · [OpenAI release and pricing changes](https://developers.openai.com/api/docs/changelog) · [Anthropic pricing](https://platform.claude.com/docs/en/about-claude/pricing) · [Anthropic model releases](https://www.anthropic.com/news/models) · [Gemini API pricing](https://aistudio.google.com/docs/pricing) · [Gemini API changelog](https://aistudio.google.com/docs/changelog)

## Develop

~~~sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
uvx --from . agent-wrapped --demo --anonymize --open
~~~

The project is MIT licensed. The bundled Barlow Condensed, Space Grotesk, and IBM Plex Mono fonts have their own OFL notices, which are also embedded in the story. The first iteration was inspired by [numman-ali/codex-wrapped](https://github.com/numman-ali/codex-wrapped).
