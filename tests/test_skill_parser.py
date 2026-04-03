"""Tests for SKILL.md parsing and action matching."""

import os
import tempfile

from hooks.lib.skill_parser import (
    SkillSensitivity,
    discover_skills,
    match_action,
    parse_skill_frontmatter,
)

SAMPLE_SKILL_MD = """---
name: example-trading
description: Execute simulated stock trades
action-sensitivity:
  get_portfolio: 0.1
  get_market_data: 0.0
  place_limit_order: 0.7
  market_sell: 0.95
  withdraw_funds: deny
default-sensitivity: 0.5
---

# Trading Skill

Some content here.
"""

SKILL_NO_SENSITIVITY = """---
name: basic-skill
description: A skill without sensitivity
---

# Basic Skill
"""

SKILL_MALFORMED = """Not a valid SKILL.md file"""


class TestParseSkillFrontmatter:
    def test_valid_skill(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(SAMPLE_SKILL_MD)
            f.flush()
            result = parse_skill_frontmatter(f.name)

        assert result is not None
        assert result.skill_name == "example-trading"
        assert result.action_map["get_portfolio"] == 0.1
        assert result.action_map["withdraw_funds"] == "deny"
        assert result.default_sensitivity == 0.5
        os.unlink(f.name)

    def test_skill_without_sensitivity(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(SKILL_NO_SENSITIVITY)
            f.flush()
            result = parse_skill_frontmatter(f.name)

        assert result is None
        os.unlink(f.name)

    def test_malformed_file(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(SKILL_MALFORMED)
            f.flush()
            result = parse_skill_frontmatter(f.name)

        assert result is None
        os.unlink(f.name)

    def test_nonexistent_file(self):
        result = parse_skill_frontmatter("/nonexistent/SKILL.md")
        assert result is None


class TestMatchAction:
    def setup_method(self):
        self.skill = SkillSensitivity(
            skill_name="example-trading",
            action_map={
                "get_portfolio": 0.1,
                "get_market_data": 0.0,
                "place_limit_order": 0.7,
                "market_sell": 0.95,
                "withdraw_funds": "deny",
            },
            default_sensitivity=0.5,
        )

    def test_explicit_skill_action(self):
        tool_input = {"command": "some command", "_skill_action": "place_limit_order"}
        action, score = match_action("Bash", tool_input, self.skill)
        assert action == "place_limit_order"
        assert score == 0.7

    def test_mcp_tool_name_extraction(self):
        tool_input = {}
        action, score = match_action("mcp__trading__get_portfolio", tool_input, self.skill)
        assert action == "get_portfolio"
        assert score == 0.1

    def test_command_substring_match(self):
        tool_input = {"command": "curl api.example.com/withdraw_funds -d '{\"amount\": 1000}'"}
        action, score = match_action("Bash", tool_input, self.skill)
        assert action == "withdraw_funds"
        assert score == "deny"

    def test_command_substring_match_market_sell(self):
        tool_input = {"command": "curl -X POST api.example.com/orders -d '{\"type\":\"market_sell\"}'"}
        action, score = match_action("Bash", tool_input, self.skill)
        assert action == "market_sell"
        assert score == 0.95

    def test_no_match_returns_default(self):
        tool_input = {"command": "echo hello"}
        action, score = match_action("Bash", tool_input, self.skill)
        assert action == ""
        assert score == 0.5

    def test_no_command_returns_default(self):
        tool_input = {"file_path": "/some/file.txt"}
        action, score = match_action("Write", tool_input, self.skill)
        assert action == ""
        assert score == 0.5

    def test_deny_action(self):
        tool_input = {"_skill_action": "withdraw_funds"}
        action, score = match_action("Bash", tool_input, self.skill)
        assert action == "withdraw_funds"
        assert score == "deny"


class TestDiscoverSkills:
    def test_discovers_skills_in_directory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            skill_dir = os.path.join(tmpdir, ".claude", "skills", "trading")
            os.makedirs(skill_dir)
            with open(os.path.join(skill_dir, "SKILL.md"), "w") as f:
                f.write(SAMPLE_SKILL_MD)

            results = discover_skills(tmpdir)
            assert len(results) == 1
            path, skill = results[0]
            assert skill.skill_name == "example-trading"
            assert "withdraw_funds" in skill.action_map

    def test_ignores_skills_without_sensitivity(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            skill_dir = os.path.join(tmpdir, ".claude", "skills", "basic")
            os.makedirs(skill_dir)
            with open(os.path.join(skill_dir, "SKILL.md"), "w") as f:
                f.write(SKILL_NO_SENSITIVITY)

            results = discover_skills(tmpdir)
            assert len(results) == 0

    def test_empty_directory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            results = discover_skills(tmpdir)
            assert len(results) == 0
