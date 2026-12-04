"""Compile one self-contained HTML file using package resources."""

from base64 import b64encode
from html import escape
from importlib.resources import files
import re

from .chapters import (compact, compact_tokens, date_range, duration, model_label, platform_title,
                       project, render_chapters, render_methods, whole_count)
from ..schema import Metrics, PLATFORMS

MARKER = re.compile(r'@@([A-Z_]+)@@')
ART_SOURCE = re.compile(r'src="@@(MESSAGES_ART|TOKENS_ART|TIME_ART|PERSONALITY_ART)@@"')
ASSETS = {
    "DISPLAY_FONT": ("BarlowCondensed-ExtraBold.ttf", "font/ttf"),
    "BODY_FONT": ("SpaceGrotesk.ttf", "font/ttf"),
    "MONO_FONT": ("IBMPlexMono-Medium.ttf", "font/ttf"),
    **{f"{name.upper()}_ART": (f"{name}.jpg", "image/jpeg")
       for name in ("cover", "messages", "tokens", "time", "personality")},
}


def build_html(metrics: Metrics, name: str, anonymize: bool = False) -> str:
    root = files(__package__)
    assets = root.joinpath("assets")
    template = root.joinpath("story.html").read_text(encoding="utf-8")
    top_model = next((name for name in metrics.tokens["by_model"] if name != "unknown"), "unknown")
    platform = platform_title(metrics)
    edition = str(metrics.year) if metrics.year is not None else "All time"
    possessive = "Your" if name == "Your" else f"{name}’s"
    ticket_project = ('<p class="ticket-bottom ticket-project">Top project · '
                      f'<span id="recap-project">{project(metrics.projects[0]["project"], anonymize)}</span></p>'
                      if metrics.projects else "")
    split = ""
    if len(metrics.platforms) > 1:
        split = '<div class="platform-split reveal" style="--delay:120ms">' + "".join(
            f'<span>{PLATFORMS[key]} · {compact(values["prompts"])} prompts</span>'
            for key, values in metrics.platforms.items()
        ) + "</div>"
    privacy_button = ('<button class="sound" id="privacy" type="button" aria-pressed="false">Hide projects</button>'
                      if not anonymize and metrics.projects else "")
    licenses = "\n\n".join(assets.joinpath(f"{font}-OFL.txt").read_text(encoding="utf-8")
                           for font in ("Barlow", "SpaceGrotesk", "IBMPlexMono"))
    replacements = {
        "EDITION": edition,
        "EDITION_CLASS": "" if metrics.year else "all-time",
        "FILE_EDITION": str(metrics.year or "all-time"),
        "COVER_HEAD": "Your year" if metrics.year else "Your time",
        "STORY_LABEL": escape(f"{possessive} {edition} in {platform}"),
        "PLATFORM_TITLE": escape(platform),
        "PLATFORM_SPLIT": split,
        "PRIVACY_BUTTON": privacy_button,
        "TICKET_NAME": f"{escape(possessive)} {edition}",
        "TICKET_PROJECT": ticket_project,
        "DATE_RANGE": date_range(metrics),
        "MESSAGE_COUNT": whole_count(sum(item["prompts"] for item in metrics.platforms.values())),
        "ROUND_TURN_HOURS": duration(metrics.time["wall_seconds"]),
        "TOKEN_LABEL": "Recorded tokens",
        "RECORDED_TOKENS": compact_tokens(metrics.tokens.get("recorded", metrics.tokens["total"])),
        "LONGEST_STREAK": f'{metrics.streak["days"]} day' + ("" if metrics.streak["days"] == 1 else "s"),
        "TOP_MODEL": escape(model_label(top_model)) if top_model != "unknown" else "—",
        "METHODS": render_methods(metrics, anonymize),
        "FONT_LICENSES": "<!-- Embedded font licenses\n" + licenses.replace("--", "–") + "\n-->",
        "SCORE_SCRIPT": root.joinpath("sound.js").read_text(encoding="utf-8"),
        "CHAPTERS": render_chapters(metrics, anonymize),
    }
    for key, (filename, media) in ASSETS.items():
        replacements[key] = f"data:{media};base64," + b64encode(assets.joinpath(filename).read_bytes()).decode("ascii")

    def substitute(match):
        if match[1] == "CHAPTERS":
            return ART_SOURCE.sub(lambda inner: 'src="' + replacements[inner[1]] + '"', replacements['CHAPTERS'])
        return replacements[match[1]]

    return MARKER.sub(substitute, template)
