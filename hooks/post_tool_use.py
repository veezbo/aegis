#!/usr/bin/env python3
"""
Aegis — PostToolUse Hook

Two responsibilities:
1. Borderline auto-approvals: inject additionalContext suggesting Claude check with user.
2. Just-prompted-and-approved actions: inject context asking Claude to ask why it was OK.
"""

from __future__ import annotations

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


def load_config() -> dict:
    defaults = {
        "gate": {"borderline_low": 0.7, "borderline_high": 0.99},
        "history": {"path": os.path.expanduser("~/.claude/aegis-history.jsonl")},
    }
    config_paths = [
        os.path.join(os.path.dirname(__file__), "..", "config", "default.toml"),
        os.path.expanduser("~/.claude/aegis.toml"),  # user override last (wins)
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
    return defaults


def main() -> None:
    try:
        input_data = json.load(sys.stdin)
    except json.JSONDecodeError:
        sys.exit(0)

    tool_use_id = input_data.get("tool_use_id", "")
    if not tool_use_id:
        sys.exit(0)

    config = load_config()
    history_path = os.path.expanduser(
        config.get("history", {}).get("path", "~/.claude/aegis-history.jsonl")
    )
    borderline_low = config.get("gate", {}).get("borderline_low", 0.7)
    borderline_high = config.get("gate", {}).get("borderline_high", 0.99)

    # Find the matching PreToolUse entry
    entries = load_recent(history_path, max_entries=50)
    entry = None
    for e in reversed(entries):
        if e.get("tool_use_id") == tool_use_id:
            entry = e
            break

    if entry is None:
        sys.exit(0)

    context_parts = []

    decision = entry.get("decision")
    composite = entry.get("composite_score", 0.0)

    if decision == "ask":
        # Tool executed → user must have approved. Record that.
        update_entry(tool_use_id, {"user_decision": "approved"}, history_path)

    # For both borderline auto-approvals and prompted actions, provide
    # context about /flag so Claude can mention it IF the user expresses
    # that the decision was wrong. Don't proactively ask.
    if decision == "ask" or (
        decision == "allow"
        and isinstance(composite, (int, float))
        and borderline_low <= composite <= borderline_high
    ):
        context_parts.append(
            f"[Aegis] Sensitivity composite for the previous action: {composite:.2f} "
            f"(decision: {decision}). Do NOT proactively ask the user about this. "
            f"However, if the user later indicates the action should or should not "
            f"have required confirmation, let them know they can use /flag to record "
            f"that feedback so Aegis learns from it."
        )

    if not context_parts:
        sys.exit(0)

    output = {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": "\n\n".join(context_parts),
        }
    }
    json.dump(output, sys.stdout)
    sys.exit(0)


if __name__ == "__main__":
    main()
