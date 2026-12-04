"""Editorial chapters built exclusively from the aggregate report."""

from collections import Counter
from datetime import date, datetime, timedelta
from html import escape
from math import cos, pi, sin

from ..schema import PLATFORMS, Metrics, ProjectLabel


def compact(value):
    for size, suffix in ((1_000_000_000_000, "T"), (1_000_000_000, "B"),
                         (1_000_000, "M"), (1_000, "K")):
        if value >= size:
            return f"{value / size:.1f}".removesuffix(".0") + suffix
    return f"{value:,}"


def duration(seconds):
    if seconds >= 3600:
        return f"{seconds / 3600:.1f}".removesuffix(".0") + "h"
    if seconds >= 60:
        return f"{max(1, round(seconds / 60))}m"
    return f"{round(seconds)}s" if seconds else "—"


def money(value):
    if 0 < abs(value) < .01:
        return "<$0.01"
    return f"${value:,.2f}"


def project(label: ProjectLabel | None, anonymize: bool) -> str:
    if label is None:
        return "Unassigned workspace"
    if anonymize:
        return escape(label.codename)
    return (f'<span class="project-label" data-private-project="{escape(label.name)}" '
            f'data-codename="{escape(label.codename)}">{escape(label.name)}</span>')


def day(value):
    if not value:
        return "—"
    if isinstance(value, str):
        value = date.fromisoformat(value)
    return f"{value:%b} {value.day}"


def platform_title(metrics: Metrics):
    return " & ".join(PLATFORMS[key] for key in metrics.platforms) or "Agent Wrapped"


def date_range(metrics):
    if not metrics.first or not metrics.last:
        return "No activity logged"
    def label(value):
        return f"{day(value)}, {value.year}" if metrics.year is None else day(value)
    return label(metrics.first) if metrics.first == metrics.last else (
        f"{label(metrics.first)} – {label(metrics.last)}")


def model_label(name):
    if name == "unknown":
        return "Unknown model"
    name = name.replace("gpt-", "GPT-", 1).replace("claude-", "Claude ", 1).replace("codex-", "Codex ", 1)
    for word in ("codex", "sol", "terra", "luna", "astra", "opus", "sonnet", "haiku", "fable", "mythos"):
        name = name.replace("-" + word, " " + word.title()).replace(" " + word, " " + word.title())
    return name


def artwork(which):
    return f'<div class="art" aria-hidden="true"><img src="@@{which}_ART@@" width="1254" height="1254" alt=""></div>'


def reveal(text, class_name="lead", delay=160):
    return f'<p class="{class_name} reveal" style="--delay:{delay}ms">{text}</p>'


def chapter(key, css, eyebrow, heading, title, *, body="", panel="", cue=""):
    sound = f' data-cue="{cue}"' if cue else ""
    return f'''<section class="chapter {css}" aria-labelledby="{key}-title" data-title="{escape(title)}"{sound} hidden>
      <div class="copy">
        <p class="eyebrow reveal">{escape(eyebrow)}</p>
        <h2 class="display reveal" id="{key}-title" style="--delay:80ms">{heading}</h2>
        {body}
      </div>
      {panel}
    </section>'''


def rows(entries):
    return '<ul class="insight-rows">' + "".join(
        f"<li><span>{label}</span><strong>{escape(str(value))}</strong></li>"
        for label, value in entries
    ) + "</ul>"


def panel(label, entries, extra=""):
    return (f'<div class="insight-panel reveal" style="--delay:180ms">'
            f'<p class="axis-note">{escape(label)}</p>{rows(entries)}{extra}</div>')


def heatmap(metrics):
    if metrics.year:
        start = date(metrics.year, 1, 1)
        end = date(metrics.year, 12, 31)
    else:
        end = max((date.fromisoformat(key) for key in metrics.daily), default=metrics.last or date.today())
        start = end - timedelta(days=364)
    monday = start - timedelta(days=start.weekday())
    weeks = (end - monday).days // 7 + 1
    width = weeks * 10
    high = max((count for key, count in metrics.daily.items()
                if start.isoformat() <= key <= end.isoformat()), default=1)
    cells, labels = [], []
    for offset in range((end - start).days + 1):
        today = start + timedelta(days=offset)
        x = ((today - monday).days // 7) * 10
        y = today.weekday() * 10 + 22
        count = metrics.daily.get(today.isoformat(), 0)
        intensity = min(4, max(1, int((count / high) ** .45 * 4))) if count else 0
        if offset == 0 or (today.day == 1 and x >= 29 and x <= width - 29):
            style = ' class="secondary-month"' if len(labels) % 2 else ""
            labels.append(f'<text{style} x="{x}" y="15">{today:%b}</text>')
        cells.append(f'<rect class="heat-{intensity}" x="{x}" y="{y}" width="8" height="8" rx="1">'
                     f'<title>{today:%Y-%m-%d} · {count:,} prompts</title></rect>')
    return f'''<figure class="streak-plate art heatmap">
      <figcaption class="axis-note">{"Prompt calendar" if metrics.year else "Latest 365 days"}</figcaption>
      <svg viewBox="0 0 {width} 93" role="img" aria-label="Daily prompts, {start:%b %Y} to {end:%b %Y}">
        {''.join(labels)}{''.join(cells)}</svg>
      <div class="heat-legend"><span>Fewer</span>{''.join(f'<i class="heat-{n}"></i>' for n in range(5))}<span>More</span></div>
    </figure>'''


def circadian(data):
    hours = data["hours"]
    peak = data["peak_hour"]
    max_count = max(1, max(hours))
    marks = []
    for index, count in enumerate(hours):
        angle = (index / 24) * pi * 2 - pi / 2
        radius = 85 + (count / max_count) * 80
        mark = "clock-peak" if index == peak else "clock-bar"
        marks.append(
            f'<line class="{mark}" x1="{200 + 85 * cos(angle):.2f}" y1="{200 + 85 * sin(angle):.2f}" '
            f'x2="{200 + radius * cos(angle):.2f}" y2="{200 + radius * sin(angle):.2f}">'
            f'<title>{index:02d}:00 · {count:,} prompts</title></line>'
        )
    peak_text = f"{peak:02d}:00" if peak is not None else "—"
    return f'''<figure class="clock-dial art">
      <svg viewBox="0 0 400 400" role="img" aria-label="24-hour prompt clock, peak {peak_text}">
        <circle cx="200" cy="200" r="85"/><circle cx="200" cy="200" r="166"/>
        {''.join(marks)}
        <text x="200" y="221" class="clock-center">{peak_text}</text>
        <text x="200" y="21">00</text><text x="384" y="205">06</text>
        <text x="200" y="391">12</text><text x="16" y="205">18</text>
      </svg>
    </figure>'''


def months_for(values, year):
    if year:
        return [f"{year:04d}-{month:02d}" for month in range(1, 13)]
    if not values:
        return []
    first, last = sorted(values)[0], sorted(values)[-1]
    y1, m1 = map(int, first.split("-"))
    y2, m2 = map(int, last.split("-"))
    return [f"{index // 12:04d}-{index % 12 + 1:02d}"
            for index in range(y1 * 12 + m1 - 1, y2 * 12 + m2)]


def cost_graph(cost, year):
    months = months_for(cost["by_month"], year)
    values = [cost["by_month"].get(month, 0) for month in months]
    width, height, bottom = 520, 200, 176
    total = sum(values)
    high = max(values, default=0) or 1
    step = (width - 28) / max(len(months), 1)
    bars, labels, points, cumulative = [], [], ["14,176"], 0
    stride = max(1, (len(months) + 5) // 6) if len(months) > 12 else 1
    for index, (month, value) in enumerate(zip(months, values)):
        x = 14 + (index + .5) * step
        cumulative += value
        h = value / high * (bottom - 11)
        y = bottom - (cumulative / total * (bottom - 11) if total else 0)
        bars.append(f'<rect class="cost-bar" x="{x - step * .34:.3f}" y="{bottom - h:.3f}" '
                    f'width="{step * .68:.3f}" height="{h:.3f}" rx="2">'
                    f'<title>{month} · {escape(money(value))}</title></rect>')
        points.append(f"{x:.3f},{y:.3f}")
        if index % stride == 0:
            dt = datetime.strptime(month, "%Y-%m")
            label = dt.strftime("%b" if year else "%b %y")
            labels.append(f'<text x="{x:.2f}" y="196">{label}</text>')
    return f'''<figure class="chart-panel art">
      <figcaption class="axis-note">API cost over time</figcaption>
      <svg viewBox="0 0 {width} {height}" role="img" aria-label="Monthly and cumulative estimated API value in US dollars">
        <line class="axis" x1="14" x2="506" y1="{bottom}" y2="{bottom}"/>
        {''.join(bars)}<polyline class="cumulative" pathLength="1" points="{' '.join(points)}"/>
        {''.join(labels)}
      </svg>
      <div class="graph-legend"><span>Monthly value</span><span>Cumulative value</span></div>
    </figure>'''


def story_bars(label, values, short_label, display_value, highlight):
    if not values:
        return ""
    top = max(values.values())
    columns = len(values)
    step = 496 / columns
    bars, labels = [], []
    stride = (columns + 5) // 6
    for index, (key, value) in enumerate(sorted(values.items())):
        x = 12 + index * step
        h = 143 * value / top if top else 0
        css = "story-bar peak-bar" if key == highlight else "story-bar"
        bars.append(f'<rect class="{css}" x="{x:.2f}" y="{156-h:.2f}" width="{step*.66:.2f}" '
                    f'height="{h:.2f}" rx="2"><title>{key} · {display_value(value)}</title></rect>')
        if index % stride == 0:
            labels.append(f'<text x="{x + step*.33:.2f}" y="178">{short_label(key)}</text>')
    return f'''<figure class="story-plot art">
      <figcaption class="axis-note">{escape(label)}</figcaption>
      <svg viewBox="0 0 520 184" role="img" aria-label="{escape(label)}">
        <line x1="10" x2="508" y1="156" y2="156"/>
        {"".join(bars)}{"".join(labels)}
      </svg>
    </figure>'''


def _model_panel(metrics, models):
    costs = metrics.cost["by_model"]
    def table(names):
        entries = "".join(
            f'<tr><th scope="row">{escape(model_label(name))}</th><td>{compact(metrics.tokens["by_model"][name])}'
            f'</td><td>{costs.get(name, {}).get("share", 0):.0%}</td></tr>' for name in names
        )
        return ('<table class="model-table"><thead><tr><th scope="col">Model</th><th scope="col">Tokens</th>'
                '<th scope="col">API value</th></tr></thead><tbody>' + entries + '</tbody></table>')
    if not models:
        return ""
    more = (f'<details class="all-models"><summary>All {len(models)} models</summary><div class="more-models">{table(models)}</div></details>'
            if len(models) > 4 else "")
    return f'<div class="insight-panel dark-panel reveal" style="--delay:180ms">{table(models[:4])}{more}</div>'


def render_chapters(m: Metrics, anonymize: bool):
    count = sum(m.daily.values())
    time = m.time
    main_chats = sum(row["main_sessions"] for row in m.platforms.values())
    subagents = sum(row["subagent_sessions"] for row in m.platforms.values())
    peak_sessions = time["peak_concurrent_sessions"]
    busiest = m.peak
    longest = m.longest
    behavior = m.behavior
    streak = m.streak
    primary = m.projects[0] if m.projects else None
    ranked = list(m.tokens["by_model"])
    top_model = model_label(next((name for name in ranked if name != "unknown"), "unknown"))
    st = m.clock
    peak_hour = st["peak_hour"]
    tokens = m.tokens
    input_total = tokens["input"] + tokens["cache_read"] + tokens["cache_write"]
    ratio = tokens["cache_read"] / input_total if input_total else None
    cost = m.cost
    savings = cost["cache_savings_usd"]
    money_note = (f"Cache reuse saved an estimated {money(savings)}." if savings > 0 else
                  f"Cache writes added a net {money(-savings)}." if savings < 0 else
                  "The cache came out even.")
    polite = behavior["polite"]
    pushback = behavior["pushback"]
    if polite > 2 * pushback:
        etiquette = "Even your follow-ups had manners."
    elif pushback > 2 * polite:
        etiquette = "You were clear about what needed another pass."
    else:
        etiquette = "Some thanks. Some second drafts."
    if not behavior["text_prompts"]:
        etiquette = "No text prompts to read between the lines."
    personality = behavior["personality"]
    personality_lead = {
        "Producer": "You bring in the crew, then come back with notes.",
        "Inspector": "You’re still there when the tests start.",
        "Architect": "You give the brief room to breathe.",
        "Improviser": "You find the shape one prompt at a time.",
    }
    age = behavior["prompting_age"]
    roast = ("You remember what happened the last time nobody ran the tests." if age and age >= 45
             else "Young enough to think it’ll just be one quick change." if age and age >= 20
             else "Old enough to ask why. Young enough to ask it again.")
    if not age:
        roast = "This one needs a few words to work with."
    tools_label = "Top tools"
    build_panel = panel(
        "File edits by language" if m.languages else tools_label,
        [(escape(key), f"{value:,}") for key, value in list((m.languages or m.tools).items())[:(3 if m.languages else 5)]],
        f'<p class="axis-note tool-label">{tools_label}</p>' + rows(
            [(escape(key), f"{value:,}") for key, value in list(m.tools.items())[:5]]
        ) if m.languages and m.tools else "",
    ) if m.tools else ""
    monthly_prompts = Counter()
    for active_day, prompts in m.daily.items():
        monthly_prompts[active_day[:7]] += prompts
    month_counts = {month: monthly_prompts[month] for month in months_for(monthly_prompts, m.year)}
    marathon_days = longest.get("daily_seconds", {})
    project_note = ""
    if busiest.get("project"):
        project_note = (f' {busiest["project_prompts"]:,} for {project(busiest["project"], anonymize)}.')
    return "\n".join((
        chapter("time", "feature measured", "Time on the clock",
                f'<span class="hero-number">{duration(time["wall_seconds"])}</span> on the clock.'
                if time["timed_turns"] else "Off the<span>clock.</span>", "Time on the clock",
                body=(reveal(f'<strong>{peak_sessions:,}</strong> {"session" if peak_sessions == 1 else "sessions"} running at once.')
                      + reveal("Peak concurrent sessions", "context", 220)
                      if time["timed_turns"] else reveal("No elapsed turns were logged.")),
                panel=artwork("TIME"), cue="opening"),
        chapter("volume", "volume", "You had a lot to say",
                f'<span class="number">{compact(count)}</span> prompts.', "User prompts",
                body=reveal(f'{main_chats:,} main {"chat" if main_chats == 1 else "chats"}. '
                            f'{subagents:,} subagent {"session" if subagents == 1 else "sessions"}.'),
                panel=artwork("MESSAGES")),
        chapter("streak", "streak", "Your longest streak",
                f'<span class="streak-number">{streak["days"]}</span> {"day" if streak["days"] == 1 else "days"}'
                '<span>straight.</span>', "Your longest streak",
                body=reveal(f'{day(streak["first"])} – {day(streak["last"])}. '
                            f'{len(m.daily):,} active days across the edition.' if count else "The calendar is clear."),
                panel=heatmap(m), cue="streak"),
        chapter("peak", "peak", "Your busiest day",
                f'{busiest["day"]:%b} <span>{busiest["day"].day}.</span>' if busiest else "Quiet<span>days.</span>",
                "Your busiest day",
                body=reveal(f'{busiest["prompts"]:,} prompts in one {busiest["day"]:%A}.' + project_note
                            if busiest else "Your prompt calendar is empty."),
                panel=story_bars("Prompts by month", month_counts, lambda key: datetime.strptime(key, "%Y-%m").strftime("%b"),
                                 lambda value: f"{value:,} prompts", busiest["day"].isoformat()[:7])
                if busiest else ""),
        chapter("longest", "feature marathon", "Your longest chat",
                f'<span class="hero-number">{duration(longest["seconds"])}</span> in one chat.'
                if longest.get("seconds") else "Going<span>long.</span>", "Your longest chat",
                body=reveal(f'{longest["prompts"]:,} prompts in a {PLATFORMS[longest["platform"]]} chat'
                            + (f' for {project(longest["project"], anonymize)}.' if longest["project"] else ".")
                            if longest else "The thread list was quiet."),
                panel=story_bars("Time in that chat by day", marathon_days, day, duration,
                                 max(marathon_days, key=marathon_days.get)) if marathon_days else
                panel("That chat", [("Started", day(longest["first"])), ("Last activity", day(longest["last"]))])
                if longest else ""),
        chapter("projects", "feature projects", "Your top projects", "Heavy<span>rotation.</span>",
                "Your top projects", body=reveal(f'{project(primary["project"], anonymize)} took the lead.'
                                                if primary else "No project names surfaced."),
                panel=panel("Time on each project" if primary and primary["seconds"] else "Prompts by project",
                            [(project(row["project"], anonymize),
                              duration(row["seconds"]) if primary["seconds"] else f'{row["prompts"]:,}')
                             for row in m.projects[:4]]) if primary else ""),
        chapter("models", "models feature", "Your most-played model",
                f'{escape(top_model)}<span>on repeat.</span>' if top_model != "Unknown model" else "Model<span>mix.</span>",
                "Your models", body=reveal("Ranked by observed tokens.") if ranked else reveal("No model usage surfaced."),
                panel=_model_panel(m, ranked), cue="models"),
        chapter("tokens", "tokens", "Observed token usage",
                f'<span class="number">{compact(tokens["total"])}</span> tokens.', "Observed tokens",
                body=reveal(f'{ratio:.0%} of recorded input tokens came from the cache.' if ratio is not None
                            else "A count of the tokens your history recorded."),
                panel=artwork("TOKENS")),
        chapter("cost", "feature cost", "Estimated API value",
                f'<span class="hero-number">{escape(money(cost["estimate_usd"]))}</span> at API rates.'
                if cost["by_month"] else "The API<span>tab.</span>", "Estimated API value",
                body=reveal(escape(money_note) if cost["by_month"] else "No priced usage surfaced."),
                panel=cost_graph(cost, m.year)),
        chapter("clock", "feature clock", "Your 24-hour clock", "After<span>hours.</span>" if st["late_night_share"] >= .2
                else "On your<span>schedule.</span>", "Your 24-hour clock",
                body=reveal(f'Peak hour {peak_hour:02d}:00. {st["late_night_share"]:.0%} of prompts after 10 p.m. or before 5 a.m.'
                            if peak_hour is not None else "No prompts on the dial.")
                + (reveal(" · ".join(f"{key} {st[key] / count:.0%}" for key in ("morning", "afternoon", "night")),
                          "context", 220) if count else ""),
                panel=circadian(st)),
        chapter("languages", "feature languages", "How you built",
                f'{escape(next(iter(m.languages)))}<span>in the lead.</span>' if m.languages else "Hands<span>on.</span>",
                "How you built", body=reveal(f'{sum(m.tools.values()):,} tool calls across the edition.'
                                             if m.tools else "No tool calls surfaced."),
                panel=build_panel),
        chapter("behavior", "feature behavior", "Between the lines", "Tone of<span>voice.</span>",
                "Tone of voice", body=reveal(escape(etiquette)),
                panel=panel("The edit notes", [
                    ("Polite prompts / Pushback", f"{polite:,} / {pushback:,}"),
                    ("Rapid retry bursts", behavior["retry_bursts"]),
                    ("Interrupted turns", behavior["interruptions"]),
                    ("Spiciest day", day(behavior["spiciest_day"])) if behavior["spiciest_day"] else
                    ("Emphasis spikes", behavior["emphatic"]),
                ])),
        chapter("age", "feature age", "Your prompting age",
                f'<span class="hero-number">{age}</span> years old.' if age is not None else "Prompting<span>age.</span>",
                "Your prompting age", body=reveal(escape(roast)),
                panel=panel("Your writing habits", [
                    ("Typical prompt", f'{behavior["median_words"]:g} words'),
                    ("Checking the work", f'{behavior["review_prompts"] / behavior["text_prompts"]:.0%}'),
                    ("Long prompts", f'{behavior["long_prompts"] / behavior["text_prompts"]:.0%}'),
                ]) if behavior["text_prompts"] else ""),
        chapter("personality", "feature personality", "Your AI personality",
                f'The<span>{escape(personality)}.</span>' if personality else "To be<span>continued.</span>",
                "Your AI personality", body=reveal(personality_lead.get(personality or "", "The next chapter is yours."))
                + (reveal(f'{behavior["followups"]:,} follow-ups. {behavior["revisions"]:,} asking for changes.',
                          "context", 220) if personality else ""),
                panel=artwork("PERSONALITY")),
    ))


def render_methods(m, anonymize):
    stats = "".join(
        f'<li><strong>{PLATFORMS[key]}</strong> · {m.platforms.get(key, {}).get("prompts", 0):,} prompts'
        f' · {values.get("transcripts", 0):,} transcripts'
        + (" · Desktop history" if values.get("thread_history_sqlite") else "") + "</li>"
        for key, values in m.coverage.items()
    )
    readable = {
        "malformed_records": "unreadable records", "unreadable_files": "unreadable files",
        "oversized_records": "oversized records", "sqlite_read_errors": "database read errors",
        "inherited_boundaries_unknown": "unverified inherited-history boundaries",
        "counter_resets": "counter resets", "response_usage": "per-response records",
        "counter_delta_usage": "legacy usage deltas",
    }
    coverage = "".join(
        f"<li>{PLATFORMS[key]} · {', '.join(f'{values[field]:,} {label}' for field, label in readable.items() if values.get(field))}</li>"
        for key, values in m.coverage.items() if any(values.get(field) for field in readable)
    )
    lead = f'<p>Leading workspace · {project(m.projects[0]["project"], anonymize)}</p>' if m.projects else ""
    return f'''<details class="methods"><summary>How it was counted</summary><div>
      <p>Prompts come from explicitly authored entries. Dates use the local clock. Late night is 22:00–04:59;
      morning is 05:00–11:59 and afternoon is 12:00–17:59. Night includes 18:00–04:59.</p>
      <ul>{stats}{coverage}</ul>
      {lead}
      <p>Elapsed time uses logged start and end times and merges overlapping intervals across both tools.
      Peak concurrency counts simultaneously active sessions, merging overlapping turns in the same session first.
      Chat and subagent counts include sessions created or active during the edition.
      {m.time["timed_turns"]:,} timed turns include {m.time["estimated_turns"]:,} Claude turns estimated
      from a prompt and a terminal response. {m.time["open_turns"]:,} unfinished or unclosed turns had no end
      timestamp. Project time also merges overlaps. The longest chat ranks chats with prompts by elapsed time, then prompt count.</p>
      <p>Codex observed usage uses per-response records or increases in cumulative rollout counters.
      Desktop's lifetime session snapshots can cover usage whose underlying rollout is unavailable. Claude usage
      groups repeated entries by response ID. Output already includes reasoning where logged. Total-only
      tokens add to volume without a cost estimate ({m.tokens["unclassified"]:,} tokens).
      Tool counts include recorded attempts. Language counts use recognized extensions on file-edit calls,
      with successful results where the format supplies them.</p>
      <p>API value uses standard text rates effective on the event’s UTC date, with local calendar months for the chart.
      Table version {m.cost["version"]}. Cache savings compare uncached input rates with cache reads and writes.
      Estimates use standard short-context rates and default write duration where logs omit it.
      Subscription billing, premium tiers, and separate tool fees are outside the estimate.</p>
      <p>{m.cost["fallback_records"]:,} usage records used fallback reference rates
      ({escape(money(m.cost["fallback_usd"]))}). Unrecognized or pre-price models use GPT‑5.2-class rates for Codex
      and Claude Sonnet 4.6-class rates for Claude Code.</p>
      <p>Text heuristics strip pasted code, URLs, paths, stack traces and lines over 200 characters.
      Retry bursts are consecutive prompts of at most 18 words in the same chat at most 90 seconds apart.
      Prompting age and personality are editorial scores based on length, review words, follow-ups and workflow signals.</p>
    </div></details>'''
