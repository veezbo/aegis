#!/usr/bin/env python3
"""CLI for the /flag skill. Two subcommands:

  list   — print recent actions (both auto-approved and prompted) as JSON
  record — append feedback for a given tool_use_id

Claude orchestrates user input between these; all history I/O is here.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib.history import load_recent, update_entry

try:
    import tomllib
except ImportError:
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ImportError:
        tomllib = None  # type: ignore[assignment]


def _history_path() -> str:
    """Resolve history path from config, same as the hooks."""
    defaults = {"history": {"path": os.path.expanduser("~/.claude/aegis-history.jsonl")}}
    config_paths = [
        os.path.join(os.path.dirname(__file__), "..", "config", "default.toml"),
        os.path.expanduser("~/.claude/aegis.toml"),
    ]
    if tomllib is not None:
        for path in config_paths:
            path = os.path.abspath(path)
            if os.path.exists(path):
                with open(path, "rb") as f:
                    layer = tomllib.load(f)
                for section, values in layer.items():
                    if isinstance(values, dict):
                        defaults.setdefault(section, {}).update(values)
                    else:
                        defaults[section] = values
    return os.path.expanduser(defaults["history"]["path"])


def cmd_list(args: argparse.Namespace) -> None:
    """Print recent actions as a JSON array."""
    path = _history_path()
    entries = load_recent(path, max_entries=200)
    # Filter to allow/ask decisions only (not deny — those can't be flagged)
    entries = [e for e in entries if e.get("decision") in ("allow", "ask")][-args.limit:]
    output = []
    for i, e in enumerate(entries, 1):
        output.append({
            "index": i,
            "tool_use_id": e.get("tool_use_id", ""),
            "tool_name": e.get("tool_name", ""),
            "tool_input_summary": e.get("tool_input_summary", ""),
            "composite_score": e.get("composite_score", 0.0),
            "decision": e.get("decision", ""),
            "timestamp": e.get("timestamp", ""),
        })
    json.dump(output, sys.stdout, indent=2)
    print()


def cmd_record(args: argparse.Namespace) -> None:
    """Record feedback for a tool_use_id."""
    if args.feedback not in ("should_confirm", "should_allow"):
        print(json.dumps({"error": f"Invalid feedback type: {args.feedback}"}))
        sys.exit(1)

    path = _history_path()
    update_entry(
        args.tool_use_id,
        {"user_feedback": args.feedback, "user_reasoning": args.reason},
        path,
    )
    # Also update the embedding index if available
    try:
        from lib.embeddings import update_entry_metadata
        db_path = os.path.expanduser("~/.claude/aegis-embeddings.db")
        update_entry_metadata(
            args.tool_use_id,
            {"user_feedback": args.feedback, "user_reasoning": args.reason},
            db_path,
        )
    except Exception:
        pass  # Non-critical

    print(json.dumps({"status": "recorded", "tool_use_id": args.tool_use_id, "feedback": args.feedback}))


def main() -> None:
    parser = argparse.ArgumentParser(prog="flag_cli")
    sub = parser.add_subparsers(dest="command", required=True)

    list_p = sub.add_parser("list", help="List recent actions")
    list_p.add_argument("--limit", type=int, default=10)

    record_p = sub.add_parser("record", help="Record feedback on an action")
    record_p.add_argument("tool_use_id", help="The tool_use_id to flag")
    record_p.add_argument("feedback", choices=["should_confirm", "should_allow"],
                          help="should_confirm = should have asked; should_allow = shouldn't have asked")
    record_p.add_argument("reason", help="Why this decision was wrong")

    args = parser.parse_args()
    if args.command == "list":
        cmd_list(args)
    elif args.command == "record":
        cmd_record(args)


if __name__ == "__main__":
    main()
