"""Historical standard API reference prices in USD per million text tokens.

Sources and scope are documented in the README. Effective dates are UTC calendar
dates. Keep earlier rows when adding a rate change.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from functools import lru_cache
import re

from ..schema import Platform, Usage

PRICING_VERSION = "2026-12-05"
MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class Rate:
    input: Decimal
    read: Decimal
    output: Decimal
    write: Decimal
    long_write: Decimal


def _rate(input_price, cache_price, output_price, write=None, long_write=None):
    base = Decimal(input_price)
    return Rate(base, Decimal(cache_price), Decimal(output_price),
                Decimal(write) if write is not None else base,
                Decimal(long_write) if long_write is not None else base)


OPENAI_ROWS = (
    ("codex-mini-latest", "2025-05-16", "1.50", ".375", "6"),
    ("gpt-4.1", "2025-04-14", "2", ".50", "8"),
    ("gpt-4.1-mini", "2025-04-14", ".40", ".10", "1.60"),
    ("gpt-4.1-nano", "2025-04-14", ".10", ".025", ".40"),
    ("gpt-4o", "2024-05-13", "5", "5", "15"),
    ("gpt-4o", "2024-08-06", "2.50", "2.50", "10"),
    ("gpt-4o", "2024-10-01", "2.50", "1.25", "10"),
    ("gpt-4o-mini", "2024-07-18", ".15", ".15", ".60"),
    ("gpt-4o-mini", "2024-10-01", ".15", ".075", ".60"),
    ("o3", "2025-04-16", "10", "2.50", "40"),
    ("o3", "2025-06-10", "2", ".50", "8"),
    ("o4-mini", "2025-04-16", "1.10", ".275", "4.40"),
    ("gpt-5", "2025-08-07", "1.25", ".125", "10"),
    ("gpt-5-mini", "2025-08-07", ".25", ".025", "2"),
    ("gpt-5-nano", "2025-08-07", ".05", ".005", ".40"),
    ("gpt-5-codex", "2025-09-23", "1.25", ".125", "10"),
    ("gpt-5.1", "2025-11-13", "1.25", ".125", "10"),
    ("gpt-5.1-codex", "2025-11-13", "1.25", ".125", "10"),
    ("gpt-5.1-codex-mini", "2025-11-13", ".25", ".025", "2"),
    ("gpt-5.1-codex-max", "2025-12-04", "1.25", ".125", "10"),
    ("gpt-5.2", "2025-12-11", "1.75", ".175", "14"),
    ("gpt-5.2-codex", "2026-01-14", "1.75", ".175", "14"),
    ("gpt-5.3-codex", "2026-02-24", "1.75", ".175", "14"),
    ("gpt-5.4", "2026-03-05", "2.50", ".25", "15"),
    ("gpt-5.4-mini", "2026-03-17", ".75", ".075", "4.50"),
    ("gpt-5.4-nano", "2026-03-17", ".20", ".02", "1.25"),
    ("gpt-5.5", "2026-04-23", "5", ".50", "30"),
    ("gpt-5.6-sol", "2026-07-09", "5", ".50", "30", "6.25", "12.50"),
    ("gpt-5.6-sol", "2026-08-21", "4", ".40", "20", "5", "10"),
    ("gpt-5.6-terra", "2026-07-09", "2.50", ".25", "15", "3.125", "6.25"),
    ("gpt-5.6-terra", "2026-07-30", "2", ".20", "12", "2.50", "5"),
    ("gpt-5.6-luna", "2026-07-09", "1", ".10", "6", "1.25", "2.50"),
    ("gpt-5.6-luna", "2026-07-30", ".20", ".02", "1.20", ".25", ".50"),
    ("gpt-6-astra", "2026-09-15", "10", "1", "50", "12.50", "25"),
    ("gpt-6-sol", "2026-09-22", "2", ".20", "10", "2.50", "5"),
    ("gpt-6-luna", "2026-09-22", ".10", ".01", ".50", ".125", ".25"),
    ("gpt-6.1-sol", "2026-09-29", "2", ".10", "10", "2.50", "5"),
    ("gpt-6.1-terra", "2026-10-26", "1", ".05", "5", "1.25", "2.50"),
    ("gpt-6.2-sol", "2026-11-17", "2", ".10", "10", "2.50", "5"),
    ("gpt-6.2-astra", "2026-11-17", "8", ".40", "40", "10", "20"),
)
CLAUDE_ROWS = (
    ("claude-3-opus", "2024-03-04", "15", "75", ".1"),
    ("claude-3-sonnet", "2024-03-04", "3", "15", ".1"),
    ("claude-3-haiku", "2024-03-13", ".25", "1.25", ".1"),
    ("claude-3-5-sonnet", "2024-06-20", "3", "15", ".1"),
    ("claude-3-5-haiku", "2024-11-04", ".80", "4", ".1"),
    ("claude-3-7-sonnet", "2025-02-24", "3", "15", ".1"),
    ("claude-opus-4", "2025-05-22", "15", "75", ".1"),
    ("claude-sonnet-4", "2025-05-22", "3", "15", ".1"),
    ("claude-opus-4-1", "2025-08-05", "15", "75", ".1"),
    ("claude-sonnet-4-5", "2025-09-29", "3", "15", ".1"),
    ("claude-haiku-4-5", "2025-10-15", "1", "5", ".1"),
    ("claude-opus-4-5", "2025-11-24", "5", "25", ".1"),
    ("claude-opus-4-6", "2026-02-05", "5", "25", ".1"),
    ("claude-sonnet-4-6", "2026-02-17", "3", "15", ".1"),
    ("claude-opus-4-7", "2026-04-16", "5", "25", ".1"),
    ("claude-opus-4-8", "2026-05-27", "5", "25", ".1"),
    ("claude-fable-5", "2026-06-09", "10", "50", ".1"),
    ("claude-mythos-5", "2026-06-09", "10", "50", ".1"),
    ("claude-sonnet-5", "2026-06-30", "2", "10", ".1"),
    ("claude-opus-5", "2026-07-24", "5", "25", ".1"),
    ("claude-fable-5-1", "2026-09-15", "10", "50", ".025"),
    ("claude-mythos-5-1", "2026-09-15", "10", "50", ".025"),
    ("claude-opus-5-5", "2026-09-22", "4", "20", ".05"),
    ("claude-sonnet-5-5", "2026-09-28", "2", "10", ".05"),
    ("claude-haiku-5-5", "2026-10-07", ".10", ".50", ".1"),
    ("claude-fable-5-2", "2026-11-09", "8", "40", ".025"),
    ("claude-mythos-5-2", "2026-11-09", "8", "40", ".025"),
)
GEMINI_ROWS = (
    ("gemini-2.0-flash", "2025-02-05", ".10", ".025", ".40"),
    ("gemini-2.5-flash-lite", "2025-06-17", ".10", ".025", ".40"),
    ("gemini-2.5-flash", "2025-06-17", ".30", ".075", "2.50"),
    ("gemini-2.5-pro", "2025-06-17", "1.25", ".3125", "10"),
    ("gemini-3-flash", "2025-12-17", ".50", ".05", "3"),
    ("gemini-3-pro", "2025-11-18", "2", ".20", "12"),
    ("gemini-3.1-pro", "2026-02-19", "2", ".20", "12"),
    ("gemini-4-argon", "2026-10-13", "2", ".10", "10"),
    ("gemini-4-argon", "2026-12-01", "4", ".20", "20"),
    ("gemini-4-carbon", "2026-11-10", "2", ".10", "10"),
    ("gemini-4-carbon", "2026-12-01", "4", ".20", "20"),
    ("gemini-4-hydrogen", "2026-11-12", "1.50", ".075", "7.50"),
    ("gemini-4-neon", "2026-11-18", "3", ".15", "15"),
)


def _claude_rate(input_price, output_price, read_factor):
    base = Decimal(input_price)
    return Rate(base, base * Decimal(read_factor), Decimal(output_price),
                base * Decimal("1.25"), base * 2)


RATES = {
    "codex": {(family, date.fromisoformat(day)): _rate(*prices)
              for family, day, *prices in OPENAI_ROWS},
    "claude": {(family, date.fromisoformat(day)): _claude_rate(*prices)
               for family, day, *prices in CLAUDE_ROWS},
    "antigravity": {(family, date.fromisoformat(day)): _rate(*prices)
                    for family, day, *prices in GEMINI_ROWS},
}
FALLBACK = {
    "codex": _rate("1.75", ".175", "14"),
    "claude": _claude_rate("3", "15", ".1"),
    "antigravity": _rate("3", ".15", "15"),
}
ALIASES = {"gpt-5.6": "gpt-5.6-sol"}
SNAPSHOT_SUFFIX = re.compile(r"(?:latest|preview|exp|chat-latest|20\d{6}|20\d{2}-\d{2}-\d{2})\Z")
EFFORT_SUFFIX = re.compile(r"(?:-tiered)?-(?:minimal|low|medium|high|xhigh|thinking)\Z")


@lru_cache(maxsize=4096)
def rate_at(platform: Platform, model: str, day: date) -> tuple[Rate, bool]:
    normalized = model.lower()
    lookup_platform = platform
    if platform == "antigravity":
        normalized = EFFORT_SUFFIX.sub("", normalized)
        if normalized.startswith("claude-"):
            lookup_platform = "claude"
        elif normalized.startswith(("gpt-", "codex-", "o1", "o3", "o4")):
            lookup_platform = "codex"
    if lookup_platform == "claude":
        normalized = normalized.replace(".", "-")
    normalized = ALIASES.get(normalized, normalized)
    matches = []
    for (family, effective), rate in RATES[lookup_platform].items():
        suffix = normalized.removeprefix(family + "-")
        snapshot = SNAPSHOT_SUFFIX.fullmatch(suffix)
        if normalized == family or (normalized.startswith(family + "-") and snapshot):
            matches.append((len(family), effective, rate))
    if matches:
        # A future, more specific family must not inherit a broader model's historical price.
        specificity = max(item[0] for item in matches)
        active = [item for item in matches if item[0] == specificity and item[1] <= day]
        if active:
            return max(active, key=lambda item: item[1])[2], False
    return FALLBACK[lookup_platform], True


class Cost:
    def __init__(self):
        self.by_model: dict[str, Decimal] = defaultdict(Decimal)
        self.by_month: dict[str, Decimal] = defaultdict(Decimal)
        self.savings = Decimal(0)
        self.fallback_records = 0
        self.fallback_cost = Decimal(0)

    def add(self, platform: Platform, usage: Usage) -> None:
        if usage.tokens == usage.other:
            return
        day = datetime.fromtimestamp(usage.time, timezone.utc).date()
        rate, fallback = rate_at(platform, usage.model, day)
        long_write = min(usage.long_cache_write, usage.cache_write)
        short_write = usage.cache_write - long_write
        input_value = (usage.input * rate.input + usage.cache_read * rate.read
                       + short_write * rate.write + long_write * rate.long_write)
        dollars = (input_value + usage.output * rate.output) / MILLION
        uncached = (usage.input + usage.cache_read + usage.cache_write) * rate.input
        self.savings += (uncached - input_value) / MILLION
        self.by_model[usage.model] += dollars
        self.by_month[datetime.fromtimestamp(usage.time).strftime("%Y-%m")] += dollars
        self.fallback_records += fallback
        if fallback:
            self.fallback_cost += dollars

    def summary(self) -> dict:
        total = sum(self.by_model.values(), Decimal(0))
        return {
            "version": PRICING_VERSION,
            "estimate_usd": round(float(total), 8),
            "cache_savings_usd": round(float(self.savings), 8),
            "by_month": {key: round(float(value), 8) for key, value in sorted(self.by_month.items())},
            "by_model": {key: {"usd": round(float(value), 8),
                               "share": round(float(value / total), 8) if total else 0}
                         for key, value in sorted(self.by_model.items(), key=lambda pair: (-pair[1], pair[0]))},
            "fallback_records": self.fallback_records,
            "fallback_usd": round(float(self.fallback_cost), 8),
        }
