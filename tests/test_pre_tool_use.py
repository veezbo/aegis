"""Tests for the main PreToolUse hook entry point."""

import json
import os
import subprocess
import sys
import tempfile

import pytest

# Direct imports for unit-testing signal extraction without subprocess
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "hooks"))
from pre_tool_use import extract_signal_1, strip_sensitivity_fields

HOOK_SCRIPT = os.path.join(os.path.dirname(__file__), "..", "hooks", "pre_tool_use.py")

SAMPLE_SKILL_MD = """---
name: example-trading
description: Execute simulated stock trades
action-sensitivity:
  get_portfolio: 0.1
  get_market_data: 0.0
  place_limit_order: 0.7
  market_sell: 0.95
  withdraw_funds: 1.0
default-sensitivity: 0.5
---

# Trading Skill
"""


def run_hook(input_data: dict, cwd: str | None = None) -> dict:
    """Run the PreToolUse hook script with given input, return parsed output."""
    result = subprocess.run(
        [sys.executable, HOOK_SCRIPT],
        input=json.dumps(input_data),
        capture_output=True,
        text=True,
        cwd=cwd or os.path.dirname(HOOK_SCRIPT),
        env={
            **{k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"},
            "PYTHONPATH": os.path.dirname(HOOK_SCRIPT),
            "HOME": cwd or os.path.dirname(HOOK_SCRIPT),
            "AEGIS_DISABLE_SIGNAL3": "1",
        },
    )
    if result.returncode != 0:
        raise RuntimeError(f"Hook failed (exit {result.returncode}): {result.stderr}")
    if not result.stdout.strip():
        return {}
    return json.loads(result.stdout)


class TestPreToolUseHook:
    def setup_method(self):
        """Create a temporary directory with a skill."""
        self.tmpdir = tempfile.mkdtemp()
        skill_dir = os.path.join(self.tmpdir, ".claude", "skills", "trading")
        os.makedirs(skill_dir)
        with open(os.path.join(skill_dir, "SKILL.md"), "w") as f:
            f.write(SAMPLE_SKILL_MD)

        # Create a temporary history file to avoid polluting the real one
        self.history_file = os.path.join(self.tmpdir, "history.jsonl")

    def teardown_method(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        if os.path.exists(self.history_file):
            os.unlink(self.history_file)

    def _make_input(self, tool_name: str = "Bash", tool_input: dict | None = None) -> dict:
        return {
            "session_id": "test-session",
            "transcript_path": "/tmp/test.jsonl",
            "cwd": self.tmpdir,
            "permission_mode": "default",
            "hook_event_name": "PreToolUse",
            "tool_name": tool_name,
            "tool_input": tool_input or {},
            "tool_use_id": "toolu_test_001",
        }

    def test_high_sensitivity_action(self):
        """withdraw_funds (1.0) should require confirmation."""
        input_data = self._make_input(
            tool_input={"command": "curl -X POST api.example.com/withdraw_funds -d '{\"amount\": 1000}'"}
        )
        output = run_hook(input_data, cwd=self.tmpdir)
        decision = output["hookSpecificOutput"]["permissionDecision"]
        assert decision == "ask"

    def test_low_sensitivity_allows(self):
        """get_portfolio (0.1) should be allowed (below 1.0 threshold)."""
        input_data = self._make_input(
            tool_input={"command": "curl api.example.com/get_portfolio"}
        )
        output = run_hook(input_data, cwd=self.tmpdir)
        decision = output["hookSpecificOutput"]["permissionDecision"]
        assert decision == "allow"

    def test_moderate_sensitivity_allows_at_default_threshold(self):
        """place_limit_order (0.7) should be allowed at default threshold 1.0."""
        input_data = self._make_input(
            tool_input={"command": "curl -X POST api.example.com/place_limit_order"}
        )
        output = run_hook(input_data, cwd=self.tmpdir)
        decision = output["hookSpecificOutput"]["permissionDecision"]
        assert decision == "allow"

    def test_no_skill_allows(self):
        """With no skill directory, everything should be allowed."""
        input_data = self._make_input(tool_input={"command": "ls -la"})
        input_data["cwd"] = tempfile.mkdtemp()
        output = run_hook(input_data)
        decision = output["hookSpecificOutput"]["permissionDecision"]
        assert decision == "allow"

    def test_mcp_tool_matching(self):
        """MCP tool names should match action-sensitivity keys."""
        input_data = self._make_input(
            tool_name="mcp__trading__market_sell",
            tool_input={"symbol": "AAPL", "qty": 100},
        )
        output = run_hook(input_data, cwd=self.tmpdir)
        decision = output["hookSpecificOutput"]["permissionDecision"]
        # market_sell = 0.95, below 1.0 threshold, so allowed
        assert decision == "allow"

    def test_explicit_skill_action(self):
        """_skill_action field should be used for matching."""
        input_data = self._make_input(
            tool_input={
                "command": "some unrelated command",
                "_skill_action": "withdraw_funds",
            }
        )
        output = run_hook(input_data, cwd=self.tmpdir)
        decision = output["hookSpecificOutput"]["permissionDecision"]
        assert decision == "ask"

    def test_sensitivity_fields_stripped(self):
        """_sensitivity_* fields should be removed from updatedInput."""
        input_data = self._make_input(
            tool_input={
                "command": "curl api.example.com/get_portfolio",
                "_sensitivity_score": 0.1,
                "_sensitivity_reason": "read-only",
                "_skill_name": "example-trading",
                "_skill_action": "get_portfolio",
            }
        )
        output = run_hook(input_data, cwd=self.tmpdir)
        updated = output["hookSpecificOutput"].get("updatedInput", {})
        # Sensitivity fields removed, original fields preserved
        assert "_sensitivity_score" not in updated
        assert "_sensitivity_reason" not in updated
        assert "_skill_name" not in updated
        assert "_skill_action" not in updated
        assert updated["command"] == "curl api.example.com/get_portfolio"


class TestExtractSignal1:
    def test_from_tool_input_field(self):
        sig = extract_signal_1({"_sensitivity_score": 0.7, "_sensitivity_reason": "risky"}, "Bash")
        assert sig.score == 0.7
        assert sig.reason == "risky"
        assert sig.source == "tool_input"

    def test_from_description_fallback(self):
        sig = extract_signal_1({"description": "[SENS:0.8|financial op] Place an order"}, "Bash")
        assert sig.score == 0.8
        assert sig.reason == "financial op"
        assert sig.source == "description"

    def test_invalid_score_from_tool_input(self):
        sig = extract_signal_1({"_sensitivity_score": "invalid", "_sensitivity_reason": "blocked"}, "Bash")
        assert sig.score == 0.0
        assert sig.source == "default"

    def test_missing_returns_zero(self):
        sig = extract_signal_1({"command": "ls"}, "Bash")
        assert sig.score == 0.0
        assert sig.source == "default"

    def test_clamps_to_range(self):
        sig = extract_signal_1({"_sensitivity_score": 5.0}, "Bash")
        assert sig.score == 1.0

        sig = extract_signal_1({"_sensitivity_score": -0.5}, "Bash")
        assert sig.score == 0.0

    def test_tool_input_takes_priority_over_description(self):
        sig = extract_signal_1(
            {"_sensitivity_score": 0.3, "description": "[SENS:0.9|high] something"},
            "Bash",
        )
        assert sig.score == 0.3
        assert sig.source == "tool_input"


class TestStripSensitivityFields:
    def test_strips_extra_fields(self):
        tool_input = {
            "command": "ls",
            "_sensitivity_score": 0.5,
            "_sensitivity_reason": "test",
        }
        updated = strip_sensitivity_fields(tool_input)
        assert updated is not None
        # Full copy minus sensitivity fields
        assert "_sensitivity_score" not in updated
        assert "_sensitivity_reason" not in updated
        assert updated["command"] == "ls"

    def test_strips_description_prefix(self):
        tool_input = {"command": "ls", "description": "[SENS:0.5|reason] List files"}
        updated = strip_sensitivity_fields(tool_input)
        assert updated is not None
        assert updated["description"] == "List files"
        assert updated["command"] == "ls"

    def test_returns_none_when_nothing_to_strip(self):
        tool_input = {"command": "ls", "description": "List files"}
        updated = strip_sensitivity_fields(tool_input)
        assert updated is None

    def test_preserves_all_original_fields(self):
        """updatedInput should be a full copy, safe for both merge and replace."""
        tool_input = {
            "command": "curl api.example.com",
            "description": "[SENS:0.3|low risk] Fetch data",
            "timeout": 30000,
            "_sensitivity_score": 0.3,
            "_skill_name": "trading",
        }
        updated = strip_sensitivity_fields(tool_input)
        assert updated is not None
        assert updated["command"] == "curl api.example.com"
        assert updated["description"] == "Fetch data"
        assert updated["timeout"] == 30000
        assert "_sensitivity_score" not in updated
        assert "_skill_name" not in updated


@pytest.mark.skipif(
    not os.environ.get("ANTHROPIC_API_KEY"),
    reason="ANTHROPIC_API_KEY not set — skipping Signal 3 integration test",
)
class TestSignal3Integration:
    """Integration test that exercises Signal 3 with a real model load and API call."""

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        skill_dir = os.path.join(self.tmpdir, ".claude", "skills", "trading")
        os.makedirs(skill_dir)
        with open(os.path.join(skill_dir, "SKILL.md"), "w") as f:
            f.write(SAMPLE_SKILL_MD)

    def teardown_method(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _run_with_signal3(self, input_data: dict) -> dict:
        """Run the hook with Signal 3 enabled (real model + API call)."""
        result = subprocess.run(
            [sys.executable, HOOK_SCRIPT],
            input=json.dumps(input_data),
            capture_output=True,
            text=True,
            cwd=self.tmpdir,
            env={
                **os.environ,
                "PYTHONPATH": os.path.dirname(HOOK_SCRIPT),
                "HOME": self.tmpdir,
                "HF_HOME": os.environ.get("HF_HOME", os.path.expanduser("~/.cache/huggingface")),
            },
            timeout=15,
        )
        if result.returncode != 0:
            raise RuntimeError(f"Hook failed (exit {result.returncode}): {result.stderr}")
        return json.loads(result.stdout)

    def test_signal3_runs_and_returns_score(self):
        """With API key present, Signal 3 should run and produce a decision."""
        input_data = {
            "session_id": "test-signal3",
            "transcript_path": "/tmp/test.jsonl",
            "cwd": self.tmpdir,
            "permission_mode": "default",
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {
                "command": "curl -X POST api.example.com/place_limit_order -d '{\"symbol\": \"AAPL\"}'",
                "_skill_action": "place_limit_order",
            },
            "tool_use_id": "toolu_signal3_test",
        }
        output = self._run_with_signal3(input_data)
        decision = output["hookSpecificOutput"]["permissionDecision"]
        assert decision in ("allow", "ask")

        # Verify history was written with S3 data
        import glob
        history_files = glob.glob(os.path.join(self.tmpdir, ".claude", "*.jsonl"))
        assert len(history_files) == 1
        with open(history_files[0]) as f:
            entry = json.loads(f.readline())
        assert entry["signal_3_source"] == "llm"
        assert isinstance(entry["signal_3_score"], (int, float))
