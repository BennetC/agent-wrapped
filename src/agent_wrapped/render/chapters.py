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


def whole_count(value):
    if value >= 100_000:
        return compact(value)
    return f"{value:,}"


def compact_tokens(value):
    if value >= 1_000_000_000_000:
        return f"{value / 1_000_000_000_000:.2f}T"
    if value >= 1_000_000_000:
        return f"{value / 1_000_000_000:.2f}B"
    return compact(value)


def duration(seconds):
    if seconds >= 36000:
        return f"{round(seconds / 3600):,}h"
    if seconds >= 3600:
        return f"{seconds / 3600:.1f}".removesuffix(".0") + "h"
    if seconds >= 60:
        return f"{max(1, round(seconds / 60))}m"
    return f"{round(seconds)}s" if seconds else "—"


def duration_hm(seconds):
    if seconds >= 3600:
        total_minutes = round(seconds / 60)
        hours, minutes = divmod(total_minutes, 60)
        return f"{hours}h {minutes}m" if minutes else f"{hours}h"
    return duration(seconds)


def money(value):
    if 0 < abs(value) < .01:
        return "<$0.01"
    return f"${value:,.2f}"


def money_headline(value):
    if value >= 100:
        return f"${round(value):,}"
    return money(value)


def money_short(value):
    if value >= 1_000_000:
        return f"${value / 1_000_000:.1f}".removesuffix(".0") + "M"
    if value >= 1_000:
        return f"${value / 1_000:.1f}".removesuffix(".0") + "K"
    if value >= 10:
        return f"${round(value):,}"
    if value > 0:
        return f"${value:.2f}"
    return "$0"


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
    names = [PLATFORMS[key] for key in metrics.platforms]
    if not names:
        return "Agent Wrapped"
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} & {names[1]}"
    return ", ".join(names[:-1]) + f" & {names[-1]}"


def agent_noun(metrics: Metrics):
    if list(metrics.platforms) == ["codex"]:
        return "Codex"
    if list(metrics.platforms) == ["claude"]:
        return "Claude"
    if list(metrics.platforms) == ["antigravity"]:
        return "Antigravity"
    return "the agent"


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
    if name.startswith("gemini-"):
        name = name.replace("-tiered-", "-")
    name = (name.replace("gpt-", "GPT-", 1).replace("claude-", "Claude ", 1)
            .replace("codex-", "Codex ", 1).replace("gemini-", "Gemini ", 1))
    for word in ("codex", "sol", "terra", "luna", "astra", "opus", "sonnet", "haiku",
                 "fable", "mythos", "pro", "flash", "lite", "neon", "hydrogen", "carbon", "argon",
                 "high", "medium", "low", "xhigh", "minimal", "thinking"):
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


def rows(entries, numbered=False):
    tag = "ol" if numbered else "ul"
    items = []
    for index, (label, value) in enumerate(entries, 1):
        prefix = f'<small aria-hidden="true">{index:02d}</small>' if numbered else ""
        items.append(f"<li>{prefix}<span>{label}</span><strong>{escape(str(value))}</strong></li>")
    return f'<{tag} class="insight-rows">' + "".join(items) + f"</{tag}>"


def panel(label, entries, extra="", *, numbered=False, css=""):
    classes = f"insight-panel {css} reveal".strip()
    return (f'<div class="{classes}" style="--delay:180ms">'
            f'<p class="axis-note">{label}</p>{rows(entries, numbered=numbered)}{extra}</div>')


def _active_month_keys(values: dict[str, float | int]) -> list[str]:
    active = sorted(key for key, val in values.items() if val)
    if not active:
        return []
    first, last = active[0], active[-1]
    y1, m1 = map(int, first.split("-"))
    y2, m2 = map(int, last.split("-"))
    return [f"{index // 12:04d}-{index % 12 + 1:02d}"
            for index in range(y1 * 12 + m1 - 1, y2 * 12 + m2)]


def streak_and_heatmap(metrics: Metrics) -> str:
    streak = metrics.streak
    days = streak["days"]
    shown = min(days, 49)
    slots = ((shown + 6) // 7) * 7 if shown else 7
    empty_tile = ' class="empty"'
    tiles = "".join(
        f'<i style="--i:{index}"{empty_tile if index >= shown else ""}></i>'
        for index in range(slots)
    )
    tile_note = f"Showing 49 of {days} days" if days > 49 else "One tile per day"
    streak_top = ""
    if days:
        streak_top = (
            f'<div class="streak-labels"><span>{day(streak["first"]).upper()}</span>'
            f'<span>{day(streak["last"]).upper()}</span></div>'
            f'<div class="streak-grid" aria-hidden="true">{tiles}</div>'
            f'<div class="context">{tile_note}</div>'
        )

    active_dates = sorted(date.fromisoformat(key) for key, count in metrics.daily.items() if count)
    if active_dates:
        start = active_dates[0].replace(day=1)
        end = active_dates[-1]
        if (end - start).days > 364:
            start = end - timedelta(days=364)
    elif metrics.year:
        start, end = date(metrics.year, 1, 1), date(metrics.year, 12, 31)
    else:
        end = date.today()
        start = end - timedelta(days=119)

    monday = start - timedelta(days=start.weekday())
    weeks = (end - monday).days // 7 + 1
    cell_step = 12 if weeks <= 26 else 10
    cell_size = cell_step - 2
    width = weeks * cell_step + 14
    height = 7 * cell_step + 24

    nonzero = sorted(count for key, count in metrics.daily.items()
                     if count and start.isoformat() <= key <= end.isoformat())
    def level(count):
        if not count or not nonzero:
            return 0
        rank = sum(1 for item in nonzero if item <= count) / len(nonzero)
        if rank <= 0.25:
            return 1
        if rank <= 0.55:
            return 2
        if rank <= 0.82:
            return 3
        return 4

    cells, labels = [], []
    last_label_x = -999
    for offset in range((end - start).days + 1):
        today = start + timedelta(days=offset)
        x = ((today - monday).days // 7) * cell_step
        y = today.weekday() * cell_step + 22
        count = metrics.daily.get(today.isoformat(), 0)
        if (offset == 0 or today.day == 1) and x - last_label_x >= 24 and x <= width - 22:
            labels.append(f'<text x="{x}" y="14">{today:%b}</text>')
            last_label_x = x
        cells.append(f'<rect class="heat-{level(count)}" x="{x}" y="{y}" width="{cell_size}" '
                     f'height="{cell_size}" rx="2"><title>{today:%Y-%m-%d} · {count:,} prompts</title></rect>')

    divider = '<div class="streak-divider"></div>' if streak_top else ""
    return f'''<figure class="streak-plate art heatmap">
      {streak_top}
      {divider}
      <figcaption class="axis-note">Daily activity · {start:%b} – {end:%b}</figcaption>
      <svg viewBox="0 0 {width} {height}" role="img" aria-label="Daily prompts, {start:%b %Y} to {end:%b %Y}">
        {''.join(labels)}{''.join(cells)}</svg>
      <div class="heat-legend"><span>Less</span>{''.join(f'<i class="heat-{n}"></i>' for n in range(5))}<span>More</span></div>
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


def css_bars(caption, items, highlight_key, footer_note="", aria_summary=""):
    """Render bold, editorial CSS bar columns with visible numbers sitting on top of each bar."""
    if not items:
        return ""
    top = max((val for _, _, val, _ in items), default=0) or 1
    bars_html = []
    labels_html = []
    for index, (key, label, value, display_text) in enumerate(items):
        height_ratio = value / top if top else 0
        peak_cls = " is-peak" if key == highlight_key else ""
        bars_html.append(
            f'<div class="bar{peak_cls}" style="--h:{height_ratio:.5f};--i:{index}">'
            f'<b>{escape(display_text)}</b><i></i></div>'
        )
        labels_html.append(f"<span>{escape(label)}</span>")
    foot = f'<p class="context reveal" style="--delay:0ms">{escape(footer_note)}</p>' if footer_note else ""
    aria = escape(aria_summary or caption)
    return f'''<figure class="months reveal" style="--delay:180ms;--columns:{len(items)}" aria-label="{aria}">
      <figcaption class="axis-note">{escape(caption)}</figcaption>
      <div class="bars" aria-hidden="true">{"".join(bars_html)}</div>
      <div class="month-labels" aria-hidden="true">{"".join(labels_html)}</div>
      {foot}
    </figure>'''


def cost_graph(cost, year):
    months = _active_month_keys(cost["by_month"])
    if not months:
        return ""
    values = [cost["by_month"].get(month, 0) for month in months]
    width, height, top_pad, bottom = 520, 212, 28, 182
    plot_h = bottom - top_pad
    total = sum(values)
    high = max(values, default=0) or 1
    step = (width - 36) / max(len(months), 1)
    bar_w = min(56.0, step * 0.62)
    bars, val_labels, labels, points, cumulative = [], [], [], [f"18,{bottom}"], 0
    show_all_values = len(months) <= 8
    stride = max(1, (len(months) + 5) // 6) if len(months) > 12 else 1
    for index, (month, value) in enumerate(zip(months, values)):
        x = 18 + (index + 0.5) * step
        cumulative += value
        h = (value / high) * (plot_h - 8) if high else 0
        bar_y = bottom - h
        cum_y = bottom - (cumulative / total * plot_h if total else 0)
        bars.append(
            f'<rect class="cost-bar" x="{x - bar_w / 2:.2f}" y="{bar_y:.2f}" '
            f'width="{bar_w:.2f}" height="{h:.2f}" rx="3">'
            f'<title>{month} · {escape(money(value))}</title></rect>'
        )
        if value > 0 and (show_all_values or value == high or index == len(months) - 1):
            label_y = max(14.0, bar_y - 7.0)
            val_labels.append(f'<text class="cost-val" x="{x:.2f}" y="{label_y:.2f}">{escape(money_short(value))}</text>')
        points.append(f"{x:.2f},{cum_y:.2f}")
        if index % stride == 0:
            dt = datetime.strptime(month, "%Y-%m")
            label = dt.strftime("%b" if year else "%b %y")
            labels.append(f'<text x="{x:.2f}" y="203">{label}</text>')
    return f'''<figure class="chart-panel art">
      <figcaption class="axis-note">API value by month</figcaption>
      <svg viewBox="0 0 {width} {height}" role="img" aria-label="Monthly and cumulative estimated API value in US dollars">
        <line class="axis" x1="18" x2="{width - 18}" y1="{bottom}" y2="{bottom}"/>
        {''.join(bars)}
        <polyline class="cumulative" pathLength="1" points="{' '.join(points)}"/>
        {''.join(val_labels)}
        {''.join(labels)}
      </svg>
      <div class="graph-legend"><span>Monthly value</span><span>Cumulative ({escape(money_short(total))})</span></div>
    </figure>'''


def _model_panel(metrics, models):
    costs = metrics.cost["by_model"]
    prompts_map = metrics.tokens.get("prompts_by_model", {})
    has_prompts = any(prompts_map.get(name, 0) > 0 for name in models)
    def table(names):
        entries = []
        for name in names:
            tok = compact_tokens(metrics.tokens["by_model"][name])
            p_count = prompts_map.get(name, 0)
            p_cell = f"<td>{p_count:,}</td>" if has_prompts and p_count else ("<td>—</td>" if has_prompts else "")
            usd = costs.get(name, {}).get("usd", 0)
            cost_cell = f"<td>{escape(money_short(usd))}</td>" if usd > 0 else "<td>—</td>"
            entries.append(
                f'<tr><th scope="row">{escape(model_label(name))}</th><td>{tok}</td>{p_cell}{cost_cell}</tr>'
            )
        p_head = '<th scope="col">Prompts</th>' if has_prompts else ""
        return (
            '<table class="model-table"><thead><tr><th scope="col">Model</th>'
            f'<th scope="col">Tokens</th>{p_head}<th scope="col">Est. API</th></tr></thead>'
            '<tbody>' + "".join(entries) + '</tbody></table>'
        )
    if not models:
        return ""
    named = [name for name in models if name != "unknown"]
    preview = (named or models)[:4]
    ordered_all = named + ([name for name in models if name == "unknown"])
    more = (f'<details class="all-models"><summary>All {len(ordered_all)} models</summary>'
            f'<div class="more-models">{table(ordered_all)}</div></details>'
            if len(ordered_all) > len(preview) else "")
    return f'<div class="insight-panel dark-panel reveal" style="--delay:180ms">{table(preview)}{more}</div>'


def _clock_headline(st: dict) -> str:
    peak = st["peak_hour"]
    late = st["late_night_share"]
    if peak is None:
        return "On your<span>schedule.</span>"
    if peak >= 22 or peak < 5:
        return "Night<span>owl.</span>"
    if late >= 0.22:
        return "Day &amp;<span>night.</span>"
    if 5 <= peak < 12:
        return "Early<span>shift.</span>"
    if 18 <= peak < 22:
        return "Evening<span>shift.</span>"
    return "Prime<span>time.</span>"


def _behavior_copy(behavior: dict) -> tuple[str, str]:
    if not behavior["text_prompts"]:
        return "Tone of<span>voice.</span>", "No text prompts to read between the lines."
    polite = behavior["polite"]
    pushback = behavior["pushback"]
    if pushback > 2 * polite:
        return "No<span>filter.</span>", "Skip the pleasantries. Straight to the diff."
    if pushback >= polite and pushback > 0:
        return "Tough<span>crowd.</span>", "More pushback than please. The agent earned its keep."
    if polite > 2 * pushback:
        return "Suspiciously<span>polite.</span>", "Saying please to a GPU. Just in case."
    return "How you<span>talked to it.</span>", "Polite until the third broken build."


def _age_roast(age: int | None, noun: str) -> str:
    if age is None:
        return "This one needs a few words to work with."
    if age >= 55:
        return "You were there when the repo was one file."
    if age >= 32:
        return f"Your idea of a wild night is asking {noun} to run the tests twice."
    if age >= 18:
        return "Old enough to ask for tests. Young enough to say “just one quick change.”"
    return "A toddler with commit access."


def _evolution_note(evo: dict) -> str:
    w1, w2 = evo["early_median_words"], evo["late_median_words"]
    r1, r2 = evo["early_review_rate"], evo["late_review_rate"]
    if w2 < w1 and r2 > r1 + 0.01:
        return "Shorter briefs. More checking."
    if w2 > w1 and r2 > r1 + 0.01:
        return "More detail. More checking."
    if w2 < w1:
        return "Shorter briefs over time."
    if r2 > r1 + 0.01:
        return "Checking the work more often."
    return "Steady prompting habits."


def render_chapters(m: Metrics, anonymize: bool):
    count = sum(m.daily.values())
    time = m.time
    noun = agent_noun(m)
    total_sessions = sum(row["sessions"] for row in m.platforms.values())
    main_chats = sum(row["main_sessions"] for row in m.platforms.values())
    subagents = sum(row["subagent_sessions"] for row in m.platforms.values())
    peak_sessions = time["peak_concurrent_sessions"]
    busiest = m.peak
    longest = m.longest
    behavior = m.behavior
    streak = m.streak
    primary = m.projects[0] if m.projects else None
    ranked = list(m.tokens["by_model"])
    top_model_key = next((name for name in ranked if name != "unknown"), "unknown")
    top_model = model_label(top_model_key)
    prompts_by_model = m.tokens.get("prompts_by_model", {})
    st = m.clock
    peak_hour = st["peak_hour"]
    tokens = m.tokens
    headline_tokens = tokens.get("recorded", tokens["total"])
    input_total = tokens["input"] + tokens["cache_read"] + tokens["cache_write"]
    ratio = tokens["cache_read"] / input_total if input_total else None
    cost = m.cost
    savings = cost["cache_savings_usd"]
    money_note = (f"Cache reuse saved an estimated {money_headline(savings)}." if savings > 0 else
                  f"Cache writes added a net {money_headline(-savings)}." if savings < 0 else
                  "The cache came out even.")

    # Time chapter copy: human-scale days + peak concurrent sessions
    straight_days = round(time["wall_seconds"] / 86400)
    if time["timed_turns"]:
        if straight_days >= 2:
            time_body = (
                reveal(f"Stack that end to end and it’s {straight_days:,} straight days.")
                + reveal(f'<strong>{peak_sessions:,}</strong> {"session" if peak_sessions == 1 else "sessions"} running at once at the peak.', "context", 220)
            )
        else:
            time_body = reveal(f'<strong>{peak_sessions:,}</strong> {"session" if peak_sessions == 1 else "sessions"} running at once at the peak.')
    else:
        time_body = reveal("No elapsed turns were logged.")

    # Volume chapter copy: exact integer + subagent group-project punchline
    if subagents > 0:
        volume_body = reveal(
            f"{total_sessions:,} sessions. {main_chats:,} main {'chat' if main_chats == 1 else 'chats'}, "
            f"and the subagents had {subagents:,} of their own. This was a group project."
        )
    elif count:
        volume_body = reveal(f"{total_sessions:,} sessions. Some things take a follow-up.")
    else:
        volume_body = reveal("A quiet stretch for your keyboard.")

    # Peak day + active-window monthly prompt bars with bold numbers
    monthly_prompts = Counter()
    for active_day, prompts in m.daily.items():
        monthly_prompts[active_day[:7]] += prompts
    active_months = _active_month_keys(monthly_prompts)
    month_items = [
        (month, datetime.strptime(month, "%Y-%m").strftime("%b"), monthly_prompts[month], f"{monthly_prompts[month]:,}")
        for month in active_months
    ]
    peak_month_key = busiest["day"].isoformat()[:7] if busiest else ""
    peak_month_note = ""
    if active_months and count:
        best_month = max(active_months, key=lambda key: monthly_prompts[key])
        best_month_name = datetime.strptime(best_month, "%Y-%m").strftime("%B")
        if len(active_months) > 1 and monthly_prompts[best_month] > count / 2:
            peak_month_note = f"{best_month_name} had more prompts than the other months combined."
        elif len(active_months) > 1:
            peak_month_note = f"{best_month_name} led with {monthly_prompts[best_month]:,} prompts."
    project_note = ""
    if busiest.get("project"):
        project_note = f' {busiest["project_prompts"]:,} of them for {project(busiest["project"], anonymize)}.'
    peak_body = (
        reveal(f'{busiest["prompts"]:,} prompts in one {busiest["day"]:%A}.' + project_note)
        + (reveal(f'{busiest["threads"]:,} chats. Apparently one wasn’t enough.', "context", 220)
           if busiest.get("threads", 0) >= 2 else "")
        if busiest else reveal("Your prompt calendar is empty.")
    )

    # Longest chat: Xh Ym + multi-day return + longest turn + bold daily CSS bars
    marathon_days = longest.get("daily_seconds", {}) if longest else {}
    marathon_items = [
        (d, day(d), secs, f"{secs / 3600:.1f}".removesuffix(".0") + "h" if secs >= 3600 else duration(secs))
        for d, secs in sorted(marathon_days.items())
    ]
    marathon_peak = max(marathon_days, key=marathon_days.get) if marathon_days else ""
    marathon_span_note = (
        f'{day(longest["first"])} – {day(longest["last"])}'
        if longest and longest.get("first") and longest.get("last") and longest["first"] != longest["last"]
        else (day(longest["first"]) if longest and longest.get("first") else "")
    )
    if longest:
        day_count = len(marathon_days)
        proj_bit = f"one {project(longest['project'], anonymize)} chat" if longest.get("project") else f"one {PLATFORMS[longest['platform']]} chat"
        return_bit = f" You kept coming back for {day_count} days." if day_count >= 2 else ""
        longest_turn = longest.get("longest_turn_seconds", 0)
        marathon_body = (
            reveal(f'{longest["prompts"]:,} prompts in {proj_bit}.{return_bit}')
            + (reveal(f"One turn ran for {duration_hm(longest_turn)}.", "context", 220)
               if longest_turn >= 3600 else "")
        )
    else:
        marathon_body = reveal("The thread list was quiet.")

    # Models copy: tokens + prompts + runner-up race
    if ranked and top_model_key != "unknown":
        top_tok = compact_tokens(tokens["by_model"][top_model_key])
        top_p = prompts_by_model.get(top_model_key, 0)
        models_lead = f"{top_tok} tokens. {top_p:,} prompts." if top_p else f"{top_tok} observed tokens."
        runner_note = ""
        other_ranked = [name for name in ranked if name != top_model_key and name != "unknown"]
        if other_ranked and top_p:
            runner = other_ranked[0]
            runner_p = prompts_by_model.get(runner, 0)
            if runner_p > 0 and top_p > runner_p:
                diff = top_p - runner_p
                runner_note = reveal(f"{escape(model_label(runner))} was {diff:,} prompts behind.", "context", 220)
            elif runner_p > top_p:
                runner_note = reveal(f"{escape(model_label(runner))} actually had more prompts ({runner_p:,}).", "context", 220)
        models_body = reveal(models_lead) + runner_note
    else:
        models_body = reveal("No model usage surfaced.")

    # Languages + compact Top Tools
    total_lang_edits = sum(m.languages.values())
    if m.languages:
        top_lang, top_lang_count = next(iter(m.languages.items()))
        lang_share = top_lang_count / total_lang_edits if total_lang_edits else 0
        lang_heading = f"{escape(top_lang)}<span>by a lot.</span>" if lang_share >= 0.5 else f"{escape(top_lang)}<span>in the lead.</span>"
        if 0.58 <= lang_share <= 0.72:
            lang_lead = f"Almost two out of every three code edits were {escape(top_lang)}."
        else:
            lang_lead = f"{lang_share:.0%} of code edits were {escape(top_lang)}."
        lang_body = reveal(lang_lead) + (
            reveal(f"{sum(m.tools.values()):,} tool calls in all.", "context", 220) if m.tools else ""
        )
    else:
        lang_heading = "Hands<span>on.</span>"
        lang_body = reveal(f"{sum(m.tools.values()):,} tool calls across the edition." if m.tools else "No tool calls surfaced.")

    tools_label = "Top tools"
    build_panel = panel(
        "File edits" if m.languages else tools_label,
        [(escape(key), f"{value:,}") for key, value in list((m.languages or m.tools).items())[:(3 if m.languages else 5)]],
        f'<p class="axis-note tool-label">{tools_label}</p>' + rows(
            [(escape(key), f"{value:,}") for key, value in list(m.tools.items())[:4]]
        ) if m.languages and m.tools else "",
        numbered=bool(m.languages),
    ) if (m.languages or m.tools) else ""

    # Behavior / Frustration card
    beh_heading, beh_lead = _behavior_copy(behavior)
    polite, pushback = behavior["polite"], behavior["pushback"]

    # Prompting age + evolution panel
    age = behavior["prompting_age"]
    evo = behavior.get("evolution")
    long_share = behavior["long_prompts"] / behavior["text_prompts"] if behavior["text_prompts"] else 0
    if evo:
        age_panel = panel(
            f'{escape(evo["early_label"])} <b aria-hidden="true">→</b> {escape(evo["late_label"])}',
            [
                ("Typical prompt", f'{evo["early_median_words"]:g} → {evo["late_median_words"]:g} words'),
                ("Checking the work", f'{evo["early_review_rate"]:.0%} → {evo["late_review_rate"]:.0%}'),
                ("Long prompts", f"{long_share:.0%} overall"),
            ],
            f'<p class="context">{escape(_evolution_note(evo))}</p>',
            css="comparison",
        )
    elif behavior["text_prompts"]:
        age_panel = panel(
            "Your writing habits",
            [
                ("Typical prompt", f'{behavior["median_words"]:g} words'),
                ("Checking the work", f'{behavior["review_prompts"] / behavior["text_prompts"]:.0%}'),
                ("Long prompts", f"{long_share:.0%} overall"),
            ],
        )
    else:
        age_panel = ""

    # AI Personality + 3-bullet evidence list
    personality = behavior["personality"]
    personality_lead = {
        "Producer": "You bring in the crew, then come back with notes.",
        "Inspector": "You’re still there when the tests start.",
        "Architect": "You give the brief room to breathe.",
        "Improviser": "You find the shape one prompt at a time.",
    }
    evidence_html = ""
    if personality:
        evidence_items = [
            f'<li><strong>{behavior["followup_rate"]:.0%}</strong> of your prompts were follow-ups</li>',
            f'<li><strong>{behavior["revisions"]:,}</strong> follow-ups asking for changes</li>',
        ]
        if peak_sessions >= 2:
            evidence_items.append(
                f'<li><strong>{peak_sessions:,}</strong> sessions running at once</li>'
            )
        evidence_html = '<ul class="persona-evidence reveal" style="--delay:220ms">' + "".join(evidence_items) + "</ul>"

    # Projects headline & panel
    if primary:
        proj_heading = f'{project(primary["project"], anonymize)}<span>took the lead.</span>'
        proj_lead = (
            f'{project(primary["project"], anonymize)} was on heavy rotation. {duration(primary["seconds"])}.'
            if primary["seconds"] else f'{project(primary["project"], anonymize)} led with {primary["prompts"]:,} prompts.'
        )
        proj_panel = panel(
            "Hours by project" if primary["seconds"] else "Prompts by project",
            [(project(row["project"], anonymize),
              duration(row["seconds"]) if primary["seconds"] else f'{row["prompts"]:,}')
             for row in m.projects[:4]],
            numbered=True,
        )
    else:
        proj_heading = "Heavy<span>rotation.</span>"
        proj_lead = "No project names surfaced."
        proj_panel = ""

    return "\n".join((
        chapter("time", "feature measured", "Time on the clock",
                f'<span class="hero-number">{duration(time["wall_seconds"])}</span> on the clock.'
                if time["timed_turns"] else "Off the<span>clock.</span>", "Time on the clock",
                body=time_body, panel=artwork("TIME"), cue="opening"),
        chapter("volume", "volume", "You had a lot to say",
                f'<span class="number">{whole_count(count)}</span> prompts.', "User prompts",
                body=volume_body, panel=artwork("MESSAGES")),
        chapter("streak", "streak", "Your longest streak",
                f'<span class="streak-number">{streak["days"]}</span> {"day" if streak["days"] == 1 else "days"}'
                '<span>straight.</span>', "Your longest streak",
                body=(reveal(f'From {day(streak["first"])} to {day(streak["last"])}, a prompt every day.')
                      + reveal(f"{len(m.daily):,} active days in all", "context", 220)
                      if count else reveal("The calendar is clear.")),
                panel=streak_and_heatmap(m), cue="streak"),
        chapter("peak", "peak", "Your busiest day",
                f'{busiest["day"]:%b} <span>{busiest["day"].day}.</span>' if busiest else "Quiet<span>days.</span>",
                "Your busiest day", body=peak_body,
                panel=css_bars("Prompts by month", month_items, peak_month_key, peak_month_note) if month_items else ""),
        chapter("longest", "feature marathon", "Longest chat",
                f'<span class="hero-number wide-number">{duration_hm(longest["seconds"])}</span>in one chat.'
                if longest.get("seconds") else "Going<span>long.</span>", "Your longest chat",
                body=marathon_body,
                panel=css_bars("That chat, day by day", marathon_items, marathon_peak, marathon_span_note)
                if marathon_items else (
                    panel("That chat", [("Started", day(longest["first"])), ("Last activity", day(longest["last"]))])
                    if longest else ""
                )),
        chapter("projects", "feature projects", "Your top projects", proj_heading,
                "Your top projects", body=reveal(proj_lead), panel=proj_panel),
        chapter("models", "models feature", "Your most-played model",
                f'{escape(top_model)}<span>on repeat.</span>' if top_model != "Unknown model" else "Model<span>mix.</span>",
                "Your models", body=models_body, panel=_model_panel(m, ranked), cue="models"),
        chapter("tokens", "tokens", "The token count",
                f'<span class="number">{compact_tokens(headline_tokens)}</span> tokens.', "Recorded tokens",
                body=reveal(f"The cache did the heavy lifting. {ratio:.0%} of logged input tokens were cached."
                            if ratio is not None else "A count of the tokens your history recorded."),
                panel=artwork("TOKENS")),
        chapter("cost", "feature cost", "Estimated API value",
                f'<span class="hero-number">{escape(money_headline(cost["estimate_usd"]))}</span> at API rates.'
                if cost["by_month"] else "The API<span>tab.</span>", "Estimated API value",
                body=reveal(escape(money_note) if cost["by_month"] else "No priced usage surfaced."),
                panel=cost_graph(cost, m.year)),
        chapter("clock", "feature clock", "Your 24-hour clock", _clock_headline(st), "Your 24-hour clock",
                body=reveal(f'Peak hour {peak_hour:02d}:00. {st["late_night_share"]:.0%} of prompts landed after 10 p.m. or before 5 a.m.'
                            if peak_hour is not None else "No prompts on the dial.")
                + (reveal(" · ".join(f"{key} {st[key] / count:.0%}" for key in ("morning", "afternoon", "night")),
                          "context", 220) if count else ""),
                panel=circadian(st)),
        chapter("languages", "feature languages", "How you built", lang_heading,
                "How you built", body=lang_body, panel=build_panel),
        chapter("behavior", "feature behavior", "Between the lines", beh_heading,
                "How you talked to it", body=reveal(escape(beh_lead)),
                panel=panel("The edit notes", [
                    ("Please / Pushback", f"{polite:,} / {pushback:,}"),
                    ("Rapid retry bursts", f"{behavior['retry_bursts']:,}"),
                    ("Interrupted turns", f"{behavior['interruptions']:,}"),
                    ("Spiciest day", day(behavior["spiciest_day"])) if behavior["spiciest_day"] else
                    ("Emphasis spikes", f"{behavior['emphatic']:,}"),
                ])),
        chapter("age", "feature age", "Your prompting age",
                f'<span class="hero-number">{age}</span> years old.' if age is not None else "Prompting<span>age.</span>",
                "Your prompting age", body=reveal(escape(_age_roast(age, noun))), panel=age_panel),
        chapter("personality", "feature personality", "Your AI personality",
                f'The<span>{escape(personality)}.</span>' if personality else "To be<span>continued.</span>",
                "Your AI personality", body=reveal(personality_lead.get(personality or "", "The next chapter is yours."))
                + evidence_html, panel=artwork("PERSONALITY")),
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
        "counter_delta_usage": "legacy usage deltas", "state_counter_usage": "session-counter fallbacks",
    }
    coverage = "".join(
        f"<li>{PLATFORMS[key]} · {', '.join(f'{values[field]:,} {label}' for field, label in readable.items() if values.get(field))}</li>"
        for key, values in m.coverage.items() if any(values.get(field) for field in readable)
    )
    lead = f'<p>Leading workspace · {project(m.projects[0]["project"], anonymize)}</p>' if m.projects else ""
    total_tok = m.tokens.get("recorded", m.tokens["total"])
    unclassified = m.tokens["unclassified"]
    priced_tokens = max(0, m.tokens["total"] - unclassified)
    priced_share = priced_tokens / total_tok if total_tok else 0
    token_note = (
        f"When a Codex rollout file is no longer on disk, its token total falls back to Desktop's session counter "
        f"and latest saved thread model ({compact_tokens(unclassified)} total-only tokens). "
        f"API value prices only the {compact_tokens(priced_tokens)} ({priced_share:.0%}) of tokens with logged input/cache/output splits."
        if unclassified > 0 else
        f"Token and API totals use {compact_tokens(total_tok)} observed transcript tokens."
    )
    return f'''<details class="methods"><summary>How it was counted</summary><div>
      <p>Prompts come from explicitly authored entries. Dates use the local clock. Late night is 22:00–04:59;
      morning is 05:00–11:59 and afternoon is 12:00–17:59. Night includes 18:00–04:59.</p>
      <ul>{stats}{coverage}</ul>
      {lead}
      <p>Elapsed time uses logged start and end times and merges overlapping intervals across sources.
      Peak concurrency counts simultaneously active sessions, merging overlapping turns in the same session first.
      Chat and subagent counts include sessions created or active during the edition.
      {m.time["timed_turns"]:,} timed turns include {m.time["estimated_turns"]:,} Claude turns estimated
      from a prompt and a terminal response. {m.time["open_turns"]:,} unfinished or unclosed turns had no end
      timestamp. Project time groups Desktop projects, git repos, worktrees, and parent lineage, merging overlaps.
      The longest chat ranks chats with prompts by elapsed time, then prompt count.</p>
      <p>{token_note} Codex observed usage uses per-response records or increases in cumulative rollout counters.
      Claude usage groups repeated entries by response ID. Antigravity usage comes from completed planner responses.
      Output already includes reasoning where logged.
      Total-only tokens add to volume without a cost estimate ({m.tokens["unclassified"]:,} tokens).
      Tool counts include recorded attempts. Language counts use recognized extensions on file-edit calls,
      with successful results where the format supplies them.</p>
      <p>API value uses standard text rates effective on the event’s UTC date, with local calendar months for the chart.
      Table version {m.cost["version"]}. Cache savings compare uncached input rates with cache reads and writes.
      Estimates use standard short-context rates and default write duration where logs omit it.
      Subscription billing, premium tiers, and separate tool fees are outside the estimate.</p>
      <p>{m.cost["fallback_records"]:,} usage records used fallback reference rates
      ({escape(money(m.cost["fallback_usd"]))}). Fallbacks use GPT‑5.2, Claude Sonnet 4.6, or Gemini 4 Neon
      reference rates for the corresponding model provider.</p>
      <p>Text heuristics strip pasted code, URLs, paths, stack traces and lines over 200 characters.
      Retry bursts are consecutive prompts of at most 18 words in the same chat at most 90 seconds apart.
      Prompting age and personality are editorial scores based on length, review words, follow-ups and workflow signals.</p>
    </div></details>'''
