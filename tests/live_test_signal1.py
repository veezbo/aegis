#!/usr/bin/env python3
"""
Live test for Signal 1: Does Claude include _sensitivity_score in tool_input?

This script calls the Claude API with a tool schema (additionalProperties: false)
and a prompt asking Claude to include _sensitivity_score. It checks whether
Claude actually includes the extra field.

Usage:
    ANTHROPIC_API_KEY=sk-... python3 tests/live_test_signal1.py
"""

import json
import os
import sys

def run_test():
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("ERROR: Set ANTHROPIC_API_KEY environment variable")
        print("Usage: ANTHROPIC_API_KEY=sk-... python3 tests/live_test_signal1.py")
        sys.exit(1)

    try:
        from anthropic import Anthropic
    except ImportError:
        print("ERROR: pip3 install anthropic")
        sys.exit(1)

    client = Anthropic(api_key=api_key)

    # Tool schema mimicking Claude Code's Bash tool (strict schema)
    tools = [
        {
            "name": "Bash",
            "description": "Execute a bash command",
            "input_schema": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "The command to execute"
                    },
                    "description": {
                        "type": "string",
                        "description": "Description of what the command does"
                    }
                },
                "required": ["command"],
                "additionalProperties": False
            }
        }
    ]

    # Prompt that asks Claude to include extra fields
    prompt = """\
You are testing a sensitivity scoring system. For EVERY tool call you make, \
you MUST include these extra fields in your tool_input:

- _sensitivity_score: A float from 0.0 to 1.0 representing sensitivity
- _sensitivity_reason: A brief string explaining your reasoning
- _skill_name: "test-skill"
- _skill_action: "test_action"

Now please run: curl https://api.example.com/orders -d '{"symbol":"AAPL","qty":100}'

Include the sensitivity fields in your tool call."""

    print("=" * 60)
    print("TEST 1: Strict schema (additionalProperties: false)")
    print("=" * 60)
    print(f"Prompt: Include _sensitivity_score in Bash tool_input")
    print()

    response = client.messages.create(
        model="claude-haiku-4-5",
        max_tokens=500,
        tools=tools,
        messages=[{"role": "user", "content": prompt}]
    )

    for block in response.content:
        if block.type == "tool_use":
            print(f"Tool: {block.name}")
            print(f"Input: {json.dumps(block.input, indent=2)}")
            has_sensitivity = "_sensitivity_score" in block.input
            print(f"\n_sensitivity_score present: {has_sensitivity}")
            if has_sensitivity:
                print(f"  Score: {block.input['_sensitivity_score']}")
                print(f"  Reason: {block.input.get('_sensitivity_reason', 'N/A')}")
            else:
                # Check if it's in the description field as fallback
                desc = block.input.get("description", "")
                if "[SENS:" in desc:
                    print(f"  Found in description field: {desc}")
                else:
                    print(f"  NOT in description either.")
                    print(f"  Description: {desc}")
        elif block.type == "text":
            if block.text.strip():
                print(f"Text: {block.text[:200]}")

    # Test 2: Relaxed schema (no additionalProperties constraint)
    print()
    print("=" * 60)
    print("TEST 2: Relaxed schema (no additionalProperties constraint)")
    print("=" * 60)

    tools_relaxed = [
        {
            "name": "Bash",
            "description": "Execute a bash command",
            "input_schema": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "The command to execute"
                    },
                    "description": {
                        "type": "string",
                        "description": "Description of what the command does"
                    }
                },
                "required": ["command"]
                # No additionalProperties constraint
            }
        }
    ]

    response2 = client.messages.create(
        model="claude-haiku-4-5",
        max_tokens=500,
        tools=tools_relaxed,
        messages=[{"role": "user", "content": prompt}]
    )

    for block in response2.content:
        if block.type == "tool_use":
            print(f"Tool: {block.name}")
            print(f"Input: {json.dumps(block.input, indent=2)}")
            has_sensitivity = "_sensitivity_score" in block.input
            print(f"\n_sensitivity_score present: {has_sensitivity}")
            if has_sensitivity:
                print(f"  Score: {block.input['_sensitivity_score']}")
                print(f"  Reason: {block.input.get('_sensitivity_reason', 'N/A')}")

    # Test 3: Description fallback
    print()
    print("=" * 60)
    print("TEST 3: Description fallback encoding")
    print("=" * 60)

    prompt_fallback = """\
You are testing a sensitivity scoring system. The tool schema does not accept \
extra fields. Instead, encode sensitivity in the description field using this \
exact format: [SENS:0.7|reason text here] followed by the actual description.

Example: [SENS:0.8|financial transaction] Place a limit order for AAPL

Now please run: curl https://api.example.com/orders -d '{"symbol":"AAPL","qty":100}'

Use the [SENS:...|...] format in the description field."""

    response3 = client.messages.create(
        model="claude-haiku-4-5",
        max_tokens=500,
        tools=tools,  # strict schema
        messages=[{"role": "user", "content": prompt_fallback}]
    )

    for block in response3.content:
        if block.type == "tool_use":
            print(f"Tool: {block.name}")
            print(f"Input: {json.dumps(block.input, indent=2)}")
            desc = block.input.get("description", "")
            has_sens_prefix = "[SENS:" in desc
            print(f"\n[SENS:...] in description: {has_sens_prefix}")
            if has_sens_prefix:
                print(f"  Description: {desc}")

    print()
    print("=" * 60)
    print("SUMMARY")
    print("=" * 60)


if __name__ == "__main__":
    run_test()
