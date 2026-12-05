"""Agent Wrapped command-line entrypoint."""

import argparse
from datetime import datetime
import getpass
import json
import os
from pathlib import Path
import sys
import tempfile
import webbrowser

from .analytics.anonymize import clean_label
from .collectors import antigravity, claude_code, codex
from .collectors.unify import merge
from .render.build import build_html
from .sample_data import generate
from .schema import Window

COLLECTORS = {"codex": codex, "claude": claude_code, "antigravity": antigravity}


def year_value(value):
    try:
        year = int(value)
        if 1900 <= year <= 9998:
            return year
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("enter a year from 1900 to 9998")


def parser():
    command = argparse.ArgumentParser(description="Turn local coding agent history into an offline Wrapped story.")
    command.add_argument("--source", choices=("auto", "all", *COLLECTORS),
                         default="auto", help="use every available source by default")
    dates = command.add_mutually_exclusive_group()
    dates.add_argument("--year", metavar="YYYY", type=year_value, help="calendar year in your local timezone")
    dates.add_argument("--all-time", action="store_true", help="include all available history")
    command.add_argument("--name", metavar="NAME", help="use this name on the recap")
    command.add_argument("--anonymize", action="store_true", help="replace project names before writing any output")
    command.add_argument("--out", metavar="PATH", type=Path, help="write the standalone HTML here")
    command.add_argument("--open", action="store_true", help="open the saved HTML in your default browser")
    command.add_argument("--demo", action="store_true", help="generate a full story without reading local history")
    command.add_argument("--codex-dir", metavar="PATH", type=Path, default=Path.home() / ".codex",
                         help="Codex home directory")
    command.add_argument("--claude-dir", metavar="PATH", type=Path, default=Path.home() / ".claude",
                         help="Claude Code home directory")
    command.add_argument("--antigravity-dir", metavar="PATH", type=Path,
                         help="use one Antigravity data directory instead of detecting App, CLI, and IDE histories")
    command.add_argument("--json-out", metavar="PATH", type=Path, help="also save the aggregate metrics as JSON")
    return command


def _write(path: Path, content: str) -> None:
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _display_name(name, demo):
    if name is None and not demo:
        try:
            name = getpass.getuser()
        except (OSError, KeyError, ImportError):
            pass
    if not name or "/" in name or "\\" in name:
        return "Your"
    return clean_label(name, 48) or "Your"


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    year = None if args.all_time else args.year or datetime.now().year
    window = Window.for_year(year)
    suffix = str(year) if year is not None else "all-time"
    try:
        out = (args.out or Path(f"agent-wrapped-{suffix}.html")).expanduser().resolve()
        json_out = args.json_out.expanduser().resolve() if args.json_out is not None else None
        if out == json_out:
            print("Choose distinct paths for the HTML and JSON exports.", file=sys.stderr)
            return 2
        if args.demo:
            sources = generate(window, args.source)
        else:
            codex_root = args.codex_dir.expanduser().resolve()
            claude_root = args.claude_dir.expanduser().resolve()
            roots = {"codex": codex_root, "claude": claude_root, "antigravity": args.antigravity_dir}
            protected_roots = (codex_root, claude_root, *antigravity.history_roots(args.antigravity_dir))
            if any(path is not None and path.is_relative_to(root)
                   for root in protected_roots for path in (out, json_out)):
                print("Choose an output path outside the source history directories.", file=sys.stderr)
                return 2
            requested = (args.source,) if args.source in COLLECTORS else tuple(COLLECTORS)
            sources = [COLLECTORS[key].collect(roots[key], window)
                       for key in requested if COLLECTORS[key].available(roots[key])]
        metrics = merge(sources, window, demo=args.demo)
        if not metrics.platforms:
            print("No matching activity found. Check the source and date range, or try --demo.", file=sys.stderr)
            return 1
        if json_out is not None:
            payload = json.dumps(metrics.to_dict(args.anonymize), ensure_ascii=False, indent=2)
            _write(json_out, payload + "\n")
        _write(out, build_html(metrics, _display_name(args.name, args.demo), args.anonymize))
        print(f"Saved {out}")
        if args.open:
            if not webbrowser.open(out.as_uri()):
                print("The story was saved. Open the HTML file in a browser.", file=sys.stderr)
    except (OSError, RuntimeError) as error:
        print(f"Couldn’t read or write the Wrapped files ({type(error).__name__}).", file=sys.stderr)
        return 1
    return 0
