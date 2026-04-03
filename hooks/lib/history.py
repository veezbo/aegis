"""JSONL history file management for sensitivity gate."""

from __future__ import annotations

import fcntl
import json
import os
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_HISTORY_PATH = os.path.expanduser("~/.claude/aegis-history.jsonl")


def append_entry(entry: dict, path: str = DEFAULT_HISTORY_PATH) -> None:
    """Append a history entry to the JSONL file. Uses file locking."""
    entry = {**entry, "timestamp": datetime.now(timezone.utc).isoformat()}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.write(json.dumps(entry) + "\n")
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def load_recent(
    path: str = DEFAULT_HISTORY_PATH,
    max_entries: int = 100,
) -> list[dict]:
    """Load the most recent entries from the history file."""
    if not os.path.exists(path):
        return []

    entries = []
    updates: dict[str, dict] = {}

    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue

            if entry.get("type") == "update":
                tool_use_id = entry.get("tool_use_id")
                if tool_use_id:
                    updates[tool_use_id] = entry
            else:
                entries.append(entry)

    # Merge updates into base entries
    for entry in entries:
        tool_use_id = entry.get("tool_use_id")
        if tool_use_id and tool_use_id in updates:
            update = updates[tool_use_id]
            for key in ("user_decision", "user_feedback", "user_reasoning"):
                if key in update:
                    entry[key] = update[key]

    return entries[-max_entries:]


def find_entry(tool_use_id: str, path: str = DEFAULT_HISTORY_PATH) -> dict | None:
    """Find a specific entry by tool_use_id."""
    entries = load_recent(path, max_entries=10000)
    for entry in reversed(entries):
        if entry.get("tool_use_id") == tool_use_id:
            return entry
    return None


def find_recent_auto_approved(
    path: str = DEFAULT_HISTORY_PATH,
    limit: int = 20,
) -> list[dict]:
    """Find recent entries where decision='allow' (auto-approved)."""
    entries = load_recent(path, max_entries=200)
    return [e for e in entries if e.get("decision") == "allow"][-limit:]


def update_entry(
    tool_use_id: str,
    updates: dict,
    path: str = DEFAULT_HISTORY_PATH,
) -> None:
    """
    Update an existing entry by appending an update record.
    JSONL is append-only; updates are merged on read.
    """
    update_record = {
        "type": "update",
        "tool_use_id": tool_use_id,
        **updates,
    }
    append_entry(update_record, path)


def check_cache(
    tool_name: str,
    tool_input_summary: str,
    cache_ttl: int = 300,
    path: str = DEFAULT_HISTORY_PATH,
) -> dict | None:
    """
    Check if an identical action was scored recently.
    Returns the cached entry if found within TTL, None otherwise.
    """
    entries = load_recent(path, max_entries=200)
    now = datetime.now(timezone.utc)

    for entry in reversed(entries):
        if entry.get("type") == "update":
            continue
        if entry.get("signal_3_source") not in ("llm", "cache"):
            continue
        if entry.get("tool_name") != tool_name:
            continue
        if entry.get("tool_input_summary") != tool_input_summary:
            continue

        ts_str = entry.get("timestamp", "")
        try:
            ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            if (now - ts).total_seconds() <= cache_ttl:
                return entry
        except (ValueError, TypeError):
            continue

    return None


def rotate_if_needed(
    path: str = DEFAULT_HISTORY_PATH,
    max_entries: int = 10000,
    rotate_at: int = 15000,
) -> None:
    """If file exceeds rotate_at entries, keep only the most recent max_entries."""
    if not os.path.exists(path):
        return

    lines = Path(path).read_text().strip().split("\n")
    if len(lines) <= rotate_at:
        return

    keep = lines[-max_entries:]
    tmp_path = path + ".tmp"
    Path(tmp_path).write_text("\n".join(keep) + "\n")
    os.replace(tmp_path, path)
