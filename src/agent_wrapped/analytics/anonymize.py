"""Reduce workspaces to display names and stable, memorable aliases."""

import hashlib
import ntpath
import os
import re
from collections import Counter
from pathlib import Path

from ..schema import ProjectLabel

COLORS = (
    "Amber", "Azure", "Cobalt", "Coral", "Indigo", "Ivory", "Jade", "Violet",
    "Silver", "Saffron", "Copper", "Teal", "Onyx", "Ochre", "Crimson", "Lilac",
    "Cedar", "Quartz", "Obsidian", "Citrine", "Scarlet", "Topaz", "Garnet", "Slate",
)
NAMES = (
    "Helios", "Kestrel", "Atlas", "Orion", "Lynx", "Juniper", "Harbor", "Falcon",
    "Nimbus", "Aster", "Meridian", "Prism", "Comet", "Solstice", "Iris", "Heron",
    "Vega", "Zephyr", "Beacon", "Summit", "Cinder", "Polestar", "Tundra", "Mirage",
)
DRIVE = re.compile(r"^[A-Za-z]:")
PROJECT_PREFIX = "project:"


def workspace_key(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    if value.startswith(PROJECT_PREFIX):
        cleaned = clean_label(value[len(PROJECT_PREFIX):])
        return f"{PROJECT_PREFIX}{cleaned}" if cleaned else ""
    normalized = value.replace("\\", "/").rstrip("/")
    if not normalized or normalized == "~":
        return ""
    if DRIVE.match(normalized) or normalized.startswith("//"):
        normalized = ntpath.normpath(normalized).replace("\\", "/").casefold()
        if re.fullmatch(r"[a-z]:/?", normalized):
            return ""
    else:
        normalized = os.path.normpath(normalized)
    return "" if normalized in (".", str(Path.home())) else normalized


def clean_label(value: str, limit: int = 48) -> str:
    visible = " ".join("".join(char for char in value if char.isprintable()).split())
    return visible[:limit].strip()


def _display_for(key: str) -> str:
    if key.startswith(PROJECT_PREFIX):
        return clean_label(key[len(PROJECT_PREFIX):]) or "Workspace"
    return clean_label(key.rsplit("/", 1)[-1]) or "Workspace"


def project_labels(keys: set[str]) -> dict[str, ProjectLabel]:
    keys = sorted(key for key in keys if key)
    names = {key: _display_for(key) for key in keys}
    repeats = Counter(names.values())
    instances: Counter[str] = Counter()
    labels = {}
    reserved = set(names.values())
    used = set()
    total_pairs = len(COLORS) * len(NAMES)
    for key in keys:
        digest = hashlib.sha256(key.encode("utf-8", errors="replace")).digest()
        start = (digest[0] % len(COLORS)) * len(NAMES) + (digest[1] % len(NAMES))
        alias = ""
        for offset in range(total_pairs):
            slot = (start + offset) % total_pairs
            candidate = f"Project {COLORS[slot // len(NAMES)]} {NAMES[slot % len(NAMES)]}"
            if candidate not in used and candidate not in reserved:
                alias = candidate
                break
        if not alias:
            base = f"Project {COLORS[start // len(NAMES)]} {NAMES[start % len(NAMES)]}"
            serial = 2
            while f"{base} {serial}" in used or f"{base} {serial}" in reserved:
                serial += 1
            alias = f"{base} {serial}"
        used.add(alias)
        name = names[key]
        instances[name] += 1
        visible = f"{name} ({instances[name]})" if repeats[name] > 1 else name
        labels[key] = ProjectLabel(visible, alias)
    return labels
