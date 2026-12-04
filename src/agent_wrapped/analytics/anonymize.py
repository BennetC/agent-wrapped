"""Reduce workspaces to display names and stable, memorable aliases."""

import hashlib
import ntpath
import os
import re
from collections import Counter
from pathlib import Path

from ..schema import ProjectLabel

COLORS = ("Amber", "Azure", "Cobalt", "Coral", "Indigo", "Ivory", "Jade", "Violet",
          "Silver", "Saffron", "Copper", "Teal", "Onyx", "Ochre", "Crimson", "Lilac")
NAMES = ("Helios", "Kestrel", "Atlas", "Orion", "Lynx", "Juniper", "Harbor", "Falcon",
         "Nimbus", "Aster", "Meridian", "Cedar", "Comet", "Solstice", "Iris", "Heron")
DRIVE = re.compile(r"^[A-Za-z]:")


def workspace_key(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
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


def project_labels(keys: set[str]) -> dict[str, ProjectLabel]:
    keys = sorted(key for key in keys if key)
    names = {key: clean_label(key.rsplit("/", 1)[-1]) or "Workspace" for key in keys}
    repeats = Counter(names.values())
    instances: Counter[str] = Counter()
    labels = {}
    reserved = set(names.values())
    used = set()
    for key in keys:
        digest = hashlib.sha256(key.encode("utf-8", errors="replace")).digest()
        color = COLORS[digest[0] % len(COLORS)]
        name = NAMES[digest[1] % len(NAMES)]
        code = f"Project {color} {name} {digest[2:4].hex().upper()}"
        alias = code
        serial = 1
        while alias in used or alias in reserved:
            serial += 1
            alias = f"{code} {serial}"
        used.add(alias)
        name = names[key]
        instances[name] += 1
        visible = f"{name} ({instances[name]})" if repeats[name] > 1 else name
        labels[key] = ProjectLabel(visible, alias)
    return labels
