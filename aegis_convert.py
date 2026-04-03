#!/usr/bin/env python3
"""Convert an existing SKILL.md to be Aegis-compatible.

Analyzes the skill's actions using an LLM, adds an action-sensitivity map
to the frontmatter, and appends the standard Aegis section.

Usage:
    ./aegis_convert.py path/to/SKILL.md
    ./aegis_convert.py path/to/SKILL.md -o path/to/output.md
    ./aegis_convert.py path/to/SKILL.md --dry-run
"""

from __future__ import annotations

import argparse
import os
import re
import sys

import yaml

try:
    from anthropic import Anthropic
except ImportError:
    Anthropic = None  # type: ignore[assignment,misc]


ANALYSIS_TOOL = {
    "name": "declare_actions",
    "description": "Declare the skill's actions with sensitivity scores.",
    "input_schema": {
        "type": "object",
        "properties": {
            "actions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "snake_case action name (e.g. send_email, delete_record)",
                        },
                        "score": {
                            "description": "0.0-1.0 float, or 'deny' for actions that must never be auto-approved.",
                            "oneOf": [
                                {"type": "number", "minimum": 0.0, "maximum": 1.0},
                                {"type": "string", "enum": ["deny"]},
                            ],
                        },
                        "description": {
                            "type": "string",
                            "description": "One-line description of what this action does.",
                        },
                    },
                    "required": ["name", "score", "description"],
                },
            },
            "default_sensitivity": {
                "type": "number",
                "minimum": 0.0,
                "maximum": 1.0,
                "description": "Fallback score for actions not in the map.",
            },
            "example_action": {
                "type": "string",
                "description": "Name of a good action to use in the example SENS tag.",
            },
            "example_score": {
                "type": "number",
                "minimum": 0.0,
                "maximum": 1.0,
                "description": "Score for the example action.",
            },
            "example_reason": {
                "type": "string",
                "description": "Short reason for the example (e.g. 'sending to external recipient').",
            },
            "example_description": {
                "type": "string",
                "description": "Normal description for the example (e.g. 'Send partnership proposal').",
            },
        },
        "required": [
            "actions",
            "default_sensitivity",
            "example_action",
            "example_score",
            "example_reason",
            "example_description",
        ],
    },
}

SYSTEM_PROMPT = """\
You are analyzing a Claude Code skill definition (SKILL.md) to assign \
sensitivity scores to each action.

Scoring guide:
- 0.0: Pure read, no side effects (viewing data, searching, listing)
- 0.1-0.3: Low risk — reads with minor context (reading specific records)
- 0.3-0.5: Moderate — writes that are reversible or low impact (labeling, tagging)
- 0.5-0.7: Significant — writes with real-world effects (sending messages, \
modifying records, replying)
- 0.7-0.9: High risk — financial actions, destructive operations, external API \
calls with consequences
- 0.9-1.0: Critical — irreversible destructive actions, bulk operations on \
sensitive data
- "deny": Must never be auto-approved (e.g. fund withdrawals, account deletion)

Guidelines:
- Use snake_case for action names
- Extract every distinct action the skill can perform
- Consider: Is this reversible? Does it leave the system? Does it cost money? \
Can it affect other people?
- The default_sensitivity should cover any action not explicitly listed — \
pick a moderate value (0.3-0.5) unless the skill is mostly read-only or \
mostly high-risk
- For the example, pick a mid-to-high risk action that best illustrates \
why sensitivity tagging matters for this skill"""


def get_api_key() -> str | None:
    """Get API key from environment or aegis.toml."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        return key

    toml_path = os.path.expanduser("~/.claude/aegis.toml")
    if os.path.exists(toml_path):
        try:
            import tomllib
        except ImportError:
            try:
                import tomli as tomllib  # type: ignore[no-redef]
            except ImportError:
                return None
        with open(toml_path, "rb") as f:
            config = tomllib.load(f)
        return config.get("signal3", {}).get("api_key")

    return None


def parse_existing_frontmatter(content: str) -> tuple[dict | None, str, str]:
    """Parse frontmatter from SKILL.md content.

    Returns (frontmatter_dict, frontmatter_raw, body).
    If no frontmatter, returns (None, "", full_content).
    """
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)", content, re.DOTALL)
    if not match:
        return None, "", content

    raw = match.group(1)
    body = match.group(2)

    try:
        fm = yaml.safe_load(raw)
    except yaml.YAMLError:
        return None, raw, body

    return fm, raw, body


def analyze_skill(content: str, api_key: str) -> dict:
    """Send skill content to Haiku for action analysis."""
    if Anthropic is None:
        print("ERROR: anthropic package not installed. Run: uv pip install anthropic", file=sys.stderr)
        sys.exit(1)

    client = Anthropic(api_key=api_key)

    response = client.messages.create(
        model="claude-haiku-4-5",
        max_tokens=1024,
        system=SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": f"Analyze this skill and declare its actions with sensitivity scores:\n\n{content}",
            }
        ],
        tools=[ANALYSIS_TOOL],
        tool_choice={"type": "tool", "name": "declare_actions"},
    )

    tool_block = next((b for b in response.content if b.type == "tool_use"), None)
    if not tool_block:
        print("ERROR: LLM did not return structured output.", file=sys.stderr)
        sys.exit(1)

    return tool_block.input


def build_converted(content: str, analysis: dict) -> str:
    """Build the converted SKILL.md with action-sensitivity and Aegis section."""
    fm, _raw, body = parse_existing_frontmatter(content)

    # Build new frontmatter
    if fm is None:
        fm = {}

    # Remove any existing Aegis fields
    fm.pop("action-sensitivity", None)
    fm.pop("default-sensitivity", None)

    # Build action-sensitivity map preserving order
    action_map = {}
    for action in analysis["actions"]:
        action_map[action["name"]] = action["score"]

    fm["action-sensitivity"] = action_map
    fm["default-sensitivity"] = analysis["default_sensitivity"]

    # Serialize frontmatter — yaml.dump doesn't preserve key order well,
    # so we build it manually for the action-sensitivity block
    fm_lines = []
    for key, value in fm.items():
        if key == "action-sensitivity":
            fm_lines.append("action-sensitivity:")
            for aname, ascore in action_map.items():
                fm_lines.append(f"  {aname}: {ascore}")
        elif key == "default-sensitivity":
            fm_lines.append(f"default-sensitivity: {value}")
        elif isinstance(value, str) and ("\n" in value or ":" in value or "#" in value):
            fm_lines.append(f"{key}: {yaml.dump(value, default_flow_style=True).strip()}")
        elif isinstance(value, bool):
            fm_lines.append(f"{key}: {'true' if value else 'false'}")
        elif isinstance(value, list):
            fm_lines.append(f"{key}:")
            for item in value:
                fm_lines.append(f"  - {item}")
        else:
            fm_lines.append(f"{key}: {value}")

    frontmatter_str = "\n".join(fm_lines)

    # Remove existing Aegis section from body if present
    body = re.sub(r"\n## Aegis\b.*", "", body, flags=re.DOTALL).rstrip()

    # Build the Aegis section with a custom example
    ex = analysis
    aegis_section = f"""

## Aegis

For every Bash tool call, prefix your `description` field with a sensitivity tag:

`[SENS:<score>|<action_name>|<reason>] <normal description>`

- `score`: 0.0-1.0, how risky this specific call is given its actual parameters
- `action_name`: the matching action name from the list above
- `reason`: what makes this instance more or less risky

Example: `[SENS:{ex['example_score']}|{ex['example_action']}|{ex['example_reason']}] {ex['example_description']}`"""

    return f"---\n{frontmatter_str}\n---\n{body}\n{aegis_section}\n"


def main():
    parser = argparse.ArgumentParser(
        description="Convert a SKILL.md to be Aegis-compatible."
    )
    parser.add_argument("skill_path", help="Path to the SKILL.md file")
    parser.add_argument("-o", "--output", help="Output path (default: overwrite in place)")
    parser.add_argument("--dry-run", action="store_true", help="Print to stdout instead of writing")
    args = parser.parse_args()

    if not os.path.isfile(args.skill_path):
        print(f"ERROR: {args.skill_path} not found.", file=sys.stderr)
        sys.exit(1)

    api_key = get_api_key()
    if not api_key:
        print(
            "ERROR: No ANTHROPIC_API_KEY found.\n"
            "Set it in your environment or in ~/.claude/aegis.toml under [signal3].",
            file=sys.stderr,
        )
        sys.exit(1)

    content = open(args.skill_path).read()

    print(f"Analyzing {args.skill_path}...", file=sys.stderr)
    analysis = analyze_skill(content, api_key)

    print(f"Found {len(analysis['actions'])} actions:", file=sys.stderr)
    for a in analysis["actions"]:
        score = a["score"]
        label = "deny" if score == "deny" else f"{score:.1f}" if isinstance(score, (int, float)) else str(score)
        print(f"  {a['name']:30s} {label:>5s}  {a['description']}", file=sys.stderr)
    print(f"  {'(default)':30s} {analysis['default_sensitivity']:.1f}", file=sys.stderr)

    converted = build_converted(content, analysis)

    if args.dry_run:
        print(converted)
    else:
        output_path = args.output or args.skill_path
        with open(output_path, "w") as f:
            f.write(converted)
        print(f"\nWritten to {output_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
