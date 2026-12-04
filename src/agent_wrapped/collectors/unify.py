"""Aggregate platform-scoped observations into one story."""

from collections import Counter, defaultdict
from dataclasses import replace
from datetime import date, datetime, timedelta

from ..analytics.anonymize import project_labels
from ..analytics.pricing import Cost
from ..analytics.signals import behavior, clock
from ..analytics.timing import clip, daily_intervals, interval_metrics, merge_intervals
from ..schema import Metrics, SourceData, Window


def _rank(mapping):
    return dict(sorted(mapping.items(), key=lambda pair: (-pair[1], pair[0])))


def _streak(daily):
    best = current = 0
    start = end = previous = None
    for day in sorted(daily):
        current = current + 1 if previous and day - previous == timedelta(days=1) else 1
        if current > best:
            best, end = current, day
            start = day - timedelta(days=current - 1)
        previous = day
    return {"days": best, "first": start, "last": end}


def merge(sources: list[SourceData], window: Window, demo=False) -> Metrics:
    timestamps = []
    prompts, intervals = [], []
    hours = [0] * 24
    daily = Counter()
    by_day, by_thread = defaultdict(list), defaultdict(list)
    thread_projects, project_turns, thread_turns = defaultdict(Counter), defaultdict(list), defaultdict(list)
    project_prompts, models, model_prompts, languages, tools = Counter(), Counter(), Counter(), Counter(), Counter()
    platforms, coverage = {}, {}
    total_input = cache_read = cache_write = output = other = recorded_state = 0
    timed = estimated = interrupted = open_turns = 0
    cost = Cost()
    for source in sources:
        name = source.platform
        recorded_state += source.recorded_tokens
        source_prompts = [prompt for prompt in source.prompts if window.contains(prompt.time)]
        source_usage = [usage for usage in source.usage if window.contains(usage.time)]
        source_tools = [tool for tool in source.tools if window.contains(tool.time)]
        platform_intervals = []
        session_ids = source.sessions.copy()
        for prompt in source_prompts:
            local = datetime.fromtimestamp(prompt.time)
            thread = (name, prompt.thread)
            daily[local.date()] += 1
            by_day[local.date()].append((thread, prompt.project))
            hours[local.hour] += 1
            timestamps.append(prompt.time)
            prompts.append((name, prompt))
            by_thread[thread].append(prompt)
            session_ids.setdefault(prompt.thread, False)
            if prompt.model and prompt.model != "unknown":
                model_prompts[prompt.model] += 1
            if prompt.project:
                project_prompts[prompt.project] += 1
                thread_projects[thread][prompt.project] += 1
        for turn in source.turns:
            span = clip(turn.start, turn.end, window)
            if span or window.contains(turn.start):
                session_ids[turn.thread] = session_ids.get(turn.thread, False) or turn.subagent
            if span:
                timestamps.extend(span)
                intervals.append(span)
                platform_intervals.append(span)
                thread_turns[name, turn.thread].append(span)
                if turn.project:
                    project_turns[turn.project].append(span)
                    if not thread_projects[name, turn.thread]:
                        thread_projects[name, turn.thread][turn.project] += 1
                timed += 1
                estimated += turn.estimated
            if window.contains(turn.start) and turn.end is None:
                open_turns += 1
            if turn.status.casefold() in ("interrupted", "aborted", "cancelled", "canceled", "superseded"):
                interrupted += window.contains(turn.end if turn.end is not None else turn.start)
        for usage in source_usage:
            timestamps.append(usage.time)
            models[usage.model] += usage.tokens
            total_input += usage.input
            cache_read += usage.cache_read
            cache_write += usage.cache_write
            output += usage.output
            other += usage.other
            cost.add(name, usage)
        for call in source_tools:
            timestamps.append(call.time)
            tools[call.category] += 1
            languages.update(call.languages)
        coverage[name] = dict(sorted(source.coverage.items()))
        if session_ids or source_usage or source_tools:
            subagents = sum(session_ids.values())
            platforms[name] = {
                "prompts": len(source_prompts), "sessions": len(session_ids),
                "main_sessions": len(session_ids) - subagents, "subagent_sessions": subagents,
                "tokens": sum(item.tokens for item in source_usage),
                "tool_calls": len(source_tools), **interval_metrics(platform_intervals),
            }
    scoped_prompts = [replace(prompt, thread=f"{platform}:{prompt.thread}") for platform, prompt in prompts]
    session_spans = (span for spans in thread_turns.values() for span in merge_intervals(spans))
    timing = {"timed_turns": timed, "estimated_turns": estimated, "open_turns": open_turns,
              "peak_concurrent_sessions": interval_metrics(session_spans)["peak_concurrent"],
              **interval_metrics(intervals)}

    keys = set(project_turns) | set(project_prompts)
    labels = project_labels(keys)
    projects = [{"project": labels[key], "seconds": interval_metrics(project_turns[key])["wall_seconds"],
                 "prompts": project_prompts[key]} for key in sorted(keys)]
    projects.sort(key=lambda project: (-project["seconds"], -project["prompts"], project["project"].codename))
    peak = {}
    if daily:
        peak_day = min(daily, key=lambda day: (-daily[day], day))
        activity = by_day[peak_day]
        peak_projects = _rank(Counter(project for _, project in activity if project))
        best_project = next(iter(peak_projects), "")
        peak = {"day": peak_day, "prompts": len(activity), "threads": len({thread for thread, _ in activity}),
                "project": labels.get(best_project), "project_prompts": peak_projects.get(best_project, 0)}

    longest = {}
    candidates = set(by_thread) or set(thread_turns)
    if candidates:
        by_duration = {thread: interval_metrics(thread_turns[thread])["wall_seconds"] for thread in candidates}
        winner = min(candidates, key=lambda key: (-by_duration[key], -len(by_thread[key]), key))
        dates = [item.time for item in by_thread[winner]]
        spans = thread_turns[winner]
        dates.extend(stamp for a, b in spans for stamp in (a, max(a, b - 1e-6)))
        daily_spans = defaultdict(list)
        for span in spans:
            for day, piece in daily_intervals(span):
                daily_spans[day].append(piece)
        best_project = next(iter(_rank(thread_projects[winner])), "")
        longest = {"platform": winner[0], "seconds": by_duration[winner], "project": labels.get(best_project),
                   "prompts": len(by_thread[winner]), "first": datetime.fromtimestamp(min(dates)).date(),
                   "last": datetime.fromtimestamp(max(dates)).date(),
                   "daily_seconds": {day.isoformat(): interval_metrics(pieces)["wall_seconds"]
                                     for day, pieces in sorted(daily_spans.items())},
                   "longest_turn_seconds": max((b - a for a, b in spans), default=0)}
    first = datetime.fromtimestamp(min(timestamps)).date() if timestamps else None
    last = datetime.fromtimestamp(max(timestamps)).date() if timestamps else None
    if window.year is not None:
        first = max(date(window.year, 1, 1), first) if first else None
        last = min(date(window.year, 12, 31), last) if last else None
    observed_total = total_input + cache_read + cache_write + output + other
    return Metrics(
        window.year, demo, first, last, platforms,
        {day.isoformat(): count for day, count in sorted(daily.items())}, timing,
        {"total": observed_total, "recorded": max(observed_total, recorded_state),
         "input": total_input, "cache_read": cache_read, "cache_write": cache_write,
         "output": output, "unclassified": other, "by_model": _rank(models),
         "prompts_by_model": _rank(model_prompts)},
        cost.summary(), clock(hours), behavior(scoped_prompts, interrupted, timing["peak_concurrent_sessions"],
                                              tools["Subagents"]),
        _streak(daily), peak, longest, projects, _rank(languages), _rank(tools), coverage,
    )
