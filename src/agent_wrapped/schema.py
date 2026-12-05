"""Shared observations and the versioned, aggregate-only export contract."""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from math import isfinite
from typing import Literal

Platform = Literal["codex", "claude", "antigravity"]
PLATFORMS = {"codex": "Codex", "claude": "Claude Code", "antigravity": "Antigravity"}
SCHEMA_VERSION = 1


def epoch(value: object) -> float | None:
    """Parse log timestamps and SQLite epochs into absolute seconds."""
    if value is None or isinstance(value, bool):
        return None
    try:
        if isinstance(value, str) and ("T" in value or ":" in value):
            seconds = datetime.fromisoformat(value.removesuffix("Z") + (
                "+00:00" if value.endswith("Z") else ""
            )).timestamp()
        else:
            seconds = float(value)
            if abs(seconds) >= 100_000_000_000:
                seconds /= 1000
        if isfinite(seconds) and -62_135_596_800 < seconds < 253_402_214_400:
            return seconds
    except (ValueError, OverflowError, TypeError, OSError):
        pass
    return None


@dataclass(frozen=True)
class Window:
    year: int | None
    start: float
    end: float

    @classmethod
    def for_year(cls, year: int | None) -> "Window":
        if year is None:
            return cls(None, float("-inf"), float("inf"))
        return cls(year, datetime(year, 1, 1).timestamp(), datetime(year + 1, 1, 1).timestamp())

    def contains(self, timestamp: float) -> bool:
        return self.start <= timestamp < self.end


@dataclass(frozen=True)
class Prompt:
    thread: str
    time: float
    project: str
    words: int
    polite: bool = False
    pushback: bool = False
    emphatic: bool = False
    review: bool = False
    revision: bool = False
    model: str = ""


@dataclass(frozen=True)
class Turn:
    thread: str
    start: float
    end: float | None
    project: str
    status: str
    estimated: bool = False
    subagent: bool = False


@dataclass(frozen=True)
class Usage:
    time: float
    model: str
    input: int = 0  # Uncached input. Each token belongs to exactly one billing bucket.
    cache_read: int = 0
    cache_write: int = 0
    output: int = 0
    long_cache_write: int = 0
    other: int = 0  # Observed total-only tokens, with no priceable breakdown.

    @property
    def tokens(self) -> int:
        return self.input + self.cache_read + self.cache_write + self.output + self.other


@dataclass(frozen=True)
class ToolCall:
    time: float
    category: str
    languages: tuple[str, ...] = ()


@dataclass
class SourceData:
    platform: Platform
    prompts: list[Prompt] = field(default_factory=list)
    turns: list[Turn] = field(default_factory=list)
    usage: list[Usage] = field(default_factory=list)
    tools: list[ToolCall] = field(default_factory=list)
    coverage: Counter[str] = field(default_factory=Counter)
    sessions: dict[str, bool] = field(default_factory=dict)  # Session ID → subagent.
    recorded_tokens: int = 0


@dataclass(frozen=True)
class ProjectLabel:
    name: str
    codename: str

    def export(self, anonymize: bool) -> str:
        return self.codename if anonymize else self.name


@dataclass
class Metrics:
    """Public v1 metrics. Collectors' paths, event IDs, and text stop before this boundary."""

    year: int | None
    demo: bool
    first: date | None
    last: date | None
    platforms: dict
    daily: dict
    time: dict
    tokens: dict
    cost: dict
    clock: dict
    behavior: dict
    streak: dict
    peak: dict
    longest: dict
    projects: list
    languages: dict
    tools: dict
    coverage: dict

    def to_dict(self, anonymize: bool = False) -> dict:
        def convert(value):
            if isinstance(value, ProjectLabel):
                return value.export(anonymize)
            if isinstance(value, date):
                return value.isoformat()
            if isinstance(value, dict):
                return {key: convert(item) for key, item in value.items()}
            if isinstance(value, (tuple, list)):
                return [convert(item) for item in value]
            return value

        payload = convert(vars(self))
        return {"schema_version": SCHEMA_VERSION, "anonymized": anonymize, **payload}
