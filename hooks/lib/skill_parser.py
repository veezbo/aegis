"""Parse SKILL.md files for action-sensitivity declarations.

NOTE: `action-sensitivity` and `default-sensitivity` are custom frontmatter
fields introduced by Aegis — they are NOT official Claude Code fields.
Claude Code's skill loader ignores unknown frontmatter fields, so adding them
to SKILL.md is safe. This module reads the raw YAML directly rather than
relying on Claude Code to interpret these fields.

Official SKILL.md frontmatter fields (per Claude Code docs):
  name, description, argument-hint, disable-model-invocation, user-invocable,
  allowed-tools, model, context, agent, hooks, paths, effort, shell
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class SkillSensitivity:
    skill_name: str
    action_map: dict[str, float | str] = field(default_factory=dict)
    default_sensitivity: float = 0.0


def parse_skill_frontmatter(skill_md_path: str) -> SkillSensitivity | None:
    """
    Parse YAML frontmatter from a SKILL.md file.

    Returns None if file has no action-sensitivity declaration.
    """
    try:
        content = Path(skill_md_path).read_text()
    except (OSError, IOError):
        return None

    match = re.match(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
    if not match:
        return None

    try:
        frontmatter = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        return None

    if not isinstance(frontmatter, dict) or "action-sensitivity" not in frontmatter:
        return None

    return SkillSensitivity(
        skill_name=frontmatter.get("name", ""),
        action_map=frontmatter["action-sensitivity"],
        default_sensitivity=float(frontmatter.get("default-sensitivity", 0.0)),
    )


def discover_skills(cwd: str) -> list[tuple[str, SkillSensitivity]]:
    """
    Find all SKILL.md files with action-sensitivity declarations.

    Searches:
    1. {cwd}/.claude/skills/*/SKILL.md
    2. ~/.claude/skills/*/SKILL.md

    Returns list of (path, SkillSensitivity) tuples.
    """
    results = []
    seen_paths: set[str] = set()
    search_dirs = [
        os.path.join(cwd, ".claude", "skills"),
        os.path.expanduser("~/.claude/skills"),
    ]

    for base_dir in search_dirs:
        if not os.path.isdir(base_dir):
            continue
        for entry in os.listdir(base_dir):
            skill_md = os.path.realpath(os.path.join(base_dir, entry, "SKILL.md"))
            if skill_md in seen_paths:
                continue
            if os.path.isfile(skill_md):
                parsed = parse_skill_frontmatter(skill_md)
                if parsed is not None:
                    seen_paths.add(skill_md)
                    results.append((skill_md, parsed))

    return results


def match_action(
    tool_name: str,
    tool_input: dict,
    skill: SkillSensitivity,
) -> tuple[str, float | str]:
    """
    Match a tool call to an action within a single skill.

    Only called after the caller has already identified this as the active
    skill. Tries to find the specific action; falls back to
    default-sensitivity if no action matches (since we know the skill is
    active, its default applies).

    Returns (action_name, score).
    """
    action_map = skill.action_map

    # Explicit action name
    explicit_action = tool_input.get("_skill_action")
    if explicit_action and explicit_action in action_map:
        return explicit_action, action_map[explicit_action]

    # MCP tool name extraction
    if tool_name.startswith("mcp__"):
        parts = tool_name.split("__")
        if len(parts) >= 3:
            mcp_tool = parts[-1]
            if mcp_tool in action_map:
                return mcp_tool, action_map[mcp_tool]

    # Match against command string
    command = tool_input.get("command", "")
    if command:
        for action_name in action_map:
            if action_name == command:
                return action_name, action_map[action_name]
        for action_name in action_map:
            if action_name in command:
                return action_name, action_map[action_name]

    # No action matched, but we know this skill is active
    return "", skill.default_sensitivity


def identify_skill(
    tool_name: str,
    tool_input: dict,
    skills: list[tuple[str, SkillSensitivity]],
) -> tuple[str, SkillSensitivity] | None:
    """
    Determine which single skill (if any) is active for this tool call.

    Returns (path, skill) or None. At most one skill is returned.

    Identification strategy:
    1. _skill_name in tool_input → exact match on skill name
    2. _skill_action in tool_input → find the skill that declares it
    3. MCP tool name → find the skill that declares it
    4. Action name substring in command → only if exactly one skill matches

    If none of these identify a skill, returns None (Signal 2 = 0.0).
    """
    # Strategy 1: explicit skill name
    explicit_name = tool_input.get("_skill_name", "")
    if explicit_name:
        for path, skill in skills:
            if skill.skill_name == explicit_name:
                return path, skill
        return None

    # Strategy 2: explicit action name → find which skill owns it
    explicit_action = tool_input.get("_skill_action", "")
    if explicit_action:
        for path, skill in skills:
            if explicit_action in skill.action_map:
                return path, skill
        return None

    # Strategy 3: MCP tool name
    if tool_name.startswith("mcp__"):
        parts = tool_name.split("__")
        if len(parts) >= 3:
            mcp_tool = parts[-1]
            for path, skill in skills:
                if mcp_tool in skill.action_map:
                    return path, skill

    # Strategy 4: substring match in command — only if unambiguous
    command = tool_input.get("command", "")
    if command:
        matched = []
        for path, skill in skills:
            for action_name in skill.action_map:
                if action_name in command:
                    matched.append((path, skill))
                    break
        if len(matched) == 1:
            return matched[0]

    return None
