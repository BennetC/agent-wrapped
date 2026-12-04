"""Small, deterministic text heuristics. The returned observations contain no text."""

from collections import Counter
from datetime import datetime
import re
from statistics import median

from ..schema import Prompt

WORD = re.compile(r"[^\W_]+(?:[-'’][^\W_]+)*", re.UNICODE)
POLITE = re.compile(r"\b(?:please|thanks|thank[ -]you|sorry|appreciate|bitte|danke|entschuldigung)\b", re.I)
PUSHBACK = re.compile(
    r"\b(?:still broken|doesn['’]t work|wrong|revert|undo|nope|stop|"
    r"fuck(?:ing|ed)?|shit|damn(?:it)?|broken again|immer noch kaputt|"
    r"funktioniert nicht|falsch|stopp|rückgängig|scheiße|verdammt|noch mal)\b", re.I
)
REVIEW = re.compile(r"\b(?:tests?|testing|checks?|checking|verify|verification|validate|validation|"
                    r"audit|review|lint|assert|regressions?|prüfen|überprüfen)\b", re.I)
REVISION = re.compile(r"\b(?:change|fix|revise|redo|instead|adjust|ändern|korrigieren)\b", re.I)
CAPS = re.compile(r"(?<!\w)[A-ZÄÖÜ]{3,}(?!\w)")
ACRONYMS = {"API", "CLI", "CSS", "HTML", "HTTP", "HTTPS", "JSON", "JSONL", "MCP", "PNG", "SQL",
            "SVG", "TCP", "TLS", "URL", "URI", "UTF", "XML", "YAML", "UTC", "README", "TODO",
            "GPT", "CODEX", "GPU", "CPU", "UUID", "SDK", "DNS", "BPM", "MIT", "OFL", "LLM"}
INLINE = re.compile(r"(?P<fence>" + chr(96) + r"+).*?(?P=fence)")
URL = re.compile(r"\b(?:[a-z][a-z0-9+.-]*://|www\.)[^\s<>]+", re.I)
QUOTED_PATH = re.compile(r"""(?P<quote>['"])(?:[A-Za-z]:[\\/]|~[\\/]|\.{1,2}[\\/]|/)[^\n]*?(?P=quote)""")
PATH = re.compile(
    r"(?<![\w-])(?:[A-Za-z]:[\\/]|~[\\/]|\.{1,2}[\\/]|[\\/]{1,2})[^\s<>]+|"
    r"(?<![\w-])(?:[\w.-]+[\\/])+[\w.-]+|"
    r"\b[\w-]+\.(?:py|js|ts|tsx|jsx|html|css|jsonl?|md|sh|zsh|rs|go|java|cpp|rb|log)\b",
    re.I,
)
TRACE = re.compile(r"^\s*(?:Traceback\b|File [\"'].*[\"'], line \d+|at\s+[\w.$<>]+\s*\(|"
                   r"Caused by:|[\w.]+(?:Error|Exception):|During handling of the above exception|"
                   r"The above exception was the direct cause|goroutine \d+ \[|panic:|Error:)", re.I)
WRAPPER = re.compile(r"<(system-reminder|environment_context|external_codex_apps_open_page)\b[^>]*>"
                     r".*?</\1\s*>", re.I | re.S)
NON_PROMPT = re.compile(r"^\s*(?:# AGENTS\.md instructions\b|<user_action>|<task-notification\b|"
                        r"<teammate-message\b|<local-command-|<command-(?:name|message|args)>|"
                        r"<bash-(?:stdout|stderr)>|\[Request interrupted by user)", re.I)
FENCE = re.compile(r"^\s*(" + chr(96) + r"{3,}|~{3,})")


def authored_text(text: str) -> str | None:
    if NON_PROMPT.match(text):
        return None
    cleaned = WRAPPER.sub("", text).strip()
    if not cleaned and text.strip():
        return None
    return cleaned


def signal_text(text: str) -> str:
    lines = []
    fence = ""
    trace = False
    for line in text.splitlines():
        marker = FENCE.match(line)
        if marker:
            opened = marker[1]
            if not fence:
                fence = opened
            elif opened[0] == fence[0] and len(opened) >= len(fence):
                fence = ""
            continue
        if fence or len(line) > 200:
            continue
        if TRACE.match(line):
            trace = True
            continue
        if trace and (not line.strip() or line.startswith((" ", "\t"))):
            if not line.strip():
                trace = False
            continue
        trace = False
        line = INLINE.sub(" ", line)
        line = URL.sub(" ", line)
        line = QUOTED_PATH.sub(" ", line)
        lines.append(PATH.sub(" ", line))
    return "\n".join(lines)


def inspect_prompt(thread: str, stamp: float, project: str, text: str, model: str = "") -> Prompt | None:
    authored = authored_text(text)
    if authored is None:
        return None
    filtered = signal_text(authored)
    words = len(WORD.findall(filtered))
    caps = any(word not in ACRONYMS for word in CAPS.findall(filtered))
    return Prompt(thread, stamp, project, words, bool(POLITE.search(filtered)),
                  bool(PUSHBACK.search(filtered)), caps or bool(re.search(r"[!?]{3,}", filtered)),
                  bool(REVIEW.search(filtered)), bool(REVISION.search(filtered)), model)


def clock(hours: list[int]) -> dict:
    total = sum(hours)
    late = sum(hours[22:]) + sum(hours[:5])
    return {
        "hours": hours,
        "peak_hour": hours.index(max(hours)) if total else None,
        "late_night_share": round(late / total, 4) if total else 0,
        "morning": sum(hours[5:12]),
        "afternoon": sum(hours[12:18]),
        "night": sum(hours[18:]) + sum(hours[:5]),
    }


def _month_span_label(months: list[tuple[int, int]]) -> str:
    first = datetime(months[0][0], months[0][1], 1).strftime("%b")
    last = datetime(months[-1][0], months[-1][1], 1).strftime("%b")
    return first if len(months) == 1 else f"{first}–{last}"


def _evolution(ordered: list[Prompt]) -> dict | None:
    by_month: dict[tuple[int, int], list[Prompt]] = {}
    for prompt in ordered:
        if not prompt.words:
            continue
        local = datetime.fromtimestamp(prompt.time)
        by_month.setdefault((local.year, local.month), []).append(prompt)
    months = sorted(by_month)
    if len(months) < 2:
        return None
    half = max(1, len(months) // 2)
    early_months = months[:half]
    late_months = months[-half:]
    if early_months == late_months:
        return None
    early = [p for m in early_months for p in by_month[m]]
    late = [p for m in late_months for p in by_month[m]]
    if len(early) < 10 or len(late) < 10:
        return None
    return {
        "early_label": _month_span_label(early_months),
        "late_label": _month_span_label(late_months),
        "early_median_words": median(p.words for p in early),
        "late_median_words": median(p.words for p in late),
        "early_review_rate": round(sum(p.review for p in early) / len(early), 4),
        "late_review_rate": round(sum(p.review for p in late) / len(late), 4),
        "early_count": len(early),
        "late_count": len(late),
    }


def behavior(prompts: list[Prompt], interruptions: int, concurrency: int, subagents: int) -> dict:
    ordered = sorted(prompts, key=lambda prompt: (prompt.thread, prompt.time))
    lengths = [prompt.words for prompt in ordered if prompt.words]
    polite = pushback = emphatic = retry = followups = revisions = review = 0
    spicy_days: Counter[str] = Counter()
    prior = None
    in_burst = False
    for prompt in ordered:
        same_thread = prior is not None and prior.thread == prompt.thread
        followups += same_thread
        revisions += same_thread and prompt.revision
        short_pair = (same_thread and 0 < prior.words <= 18 and 0 < prompt.words <= 18
                      and 0 < prompt.time - prior.time <= 90)
        retry += short_pair and not in_burst
        in_burst = short_pair
        polite += prompt.polite
        pushback += prompt.pushback
        emphatic += prompt.emphatic
        review += prompt.review
        if prompt.pushback or prompt.emphatic:
            spicy_days[datetime.fromtimestamp(prompt.time).date().isoformat()] += 1
        prior = prompt

    count = len(lengths)
    typical = median(lengths) if count else None
    long_prompts = sum(length >= 40 for length in lengths)
    age = None
    if typical is not None:
        age = 3 + round(30 * min(typical / 60, 1)
                        + 45 * min(review / count / 0.4, 1)
                        + 15 * min(long_prompts / count / 0.6, 1))
    if not count:
        personality = None
    elif (concurrency >= 3 and followups >= len(ordered) / 2) or subagents >= max(3, count / 10):
        personality = "Producer"
    elif review / count >= 0.18:
        personality = "Inspector"
    elif typical >= 18:
        personality = "Architect"
    else:
        personality = "Improviser"

    return {
        "polite": polite, "pushback": pushback, "emphatic": emphatic,
        "retry_bursts": retry, "interruptions": interruptions,
        "spiciest_day": min(spicy_days, key=lambda day: (-spicy_days[day], day)) if spicy_days else None,
        "text_prompts": count, "median_words": typical, "long_prompts": long_prompts,
        "review_prompts": review, "followups": followups,
        "followup_rate": round(followups / len(ordered), 4) if ordered else 0,
        "revisions": revisions, "prompting_age": age, "personality": personality,
        "evolution": _evolution(ordered),
    }
