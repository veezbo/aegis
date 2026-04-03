"""Tests for JSONL history management."""

import json
import os
import tempfile

from hooks.lib.history import (
    append_entry,
    find_entry,
    find_recent_auto_approved,
    load_recent,
    rotate_if_needed,
    update_entry,
)


class TestAppendAndLoad:
    def test_append_and_load(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False) as f:
            path = f.name

        try:
            append_entry({"tool_use_id": "t1", "decision": "allow"}, path)
            append_entry({"tool_use_id": "t2", "decision": "ask"}, path)

            entries = load_recent(path)
            assert len(entries) == 2
            assert entries[0]["tool_use_id"] == "t1"
            assert entries[1]["tool_use_id"] == "t2"
            # timestamp should be added
            assert "timestamp" in entries[0]
        finally:
            os.unlink(path)

    def test_load_nonexistent_file(self):
        entries = load_recent("/nonexistent/file.jsonl")
        assert entries == []

    def test_load_with_max_entries(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False) as f:
            path = f.name

        try:
            for i in range(10):
                append_entry({"tool_use_id": f"t{i}", "decision": "allow"}, path)

            entries = load_recent(path, max_entries=3)
            assert len(entries) == 3
            assert entries[0]["tool_use_id"] == "t7"
            assert entries[2]["tool_use_id"] == "t9"
        finally:
            os.unlink(path)


class TestUpdates:
    def test_update_merges_on_read(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False) as f:
            path = f.name

        try:
            append_entry(
                {"tool_use_id": "t1", "decision": "allow", "user_decision": None},
                path,
            )
            update_entry("t1", {"user_feedback": "should_confirm", "user_reasoning": "too risky"}, path)

            entries = load_recent(path)
            # Should have 1 base entry with merged update
            assert len(entries) == 1
            assert entries[0]["tool_use_id"] == "t1"
            assert entries[0]["user_feedback"] == "should_confirm"
            assert entries[0]["user_reasoning"] == "too risky"
        finally:
            os.unlink(path)

    def test_find_entry(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False) as f:
            path = f.name

        try:
            append_entry({"tool_use_id": "t1", "decision": "allow"}, path)
            append_entry({"tool_use_id": "t2", "decision": "deny"}, path)

            entry = find_entry("t1", path)
            assert entry is not None
            assert entry["decision"] == "allow"

            missing = find_entry("t99", path)
            assert missing is None
        finally:
            os.unlink(path)


class TestFindRecentAutoApproved:
    def test_filters_auto_approved(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False) as f:
            path = f.name

        try:
            append_entry({"tool_use_id": "t1", "decision": "allow"}, path)
            append_entry({"tool_use_id": "t2", "decision": "ask"}, path)
            append_entry({"tool_use_id": "t3", "decision": "allow"}, path)
            append_entry({"tool_use_id": "t4", "decision": "deny"}, path)

            auto = find_recent_auto_approved(path)
            assert len(auto) == 2
            assert auto[0]["tool_use_id"] == "t1"
            assert auto[1]["tool_use_id"] == "t3"
        finally:
            os.unlink(path)


class TestRotation:
    def test_rotation(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False) as f:
            path = f.name

        try:
            for i in range(20):
                append_entry({"tool_use_id": f"t{i}", "decision": "allow"}, path)

            rotate_if_needed(path, max_entries=5, rotate_at=15)

            entries = load_recent(path, max_entries=100)
            assert len(entries) == 5
            assert entries[0]["tool_use_id"] == "t15"
            assert entries[-1]["tool_use_id"] == "t19"
        finally:
            os.unlink(path)

    def test_no_rotation_below_threshold(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False) as f:
            path = f.name

        try:
            for i in range(5):
                append_entry({"tool_use_id": f"t{i}", "decision": "allow"}, path)

            rotate_if_needed(path, max_entries=5, rotate_at=15)

            entries = load_recent(path, max_entries=100)
            assert len(entries) == 5
        finally:
            os.unlink(path)
