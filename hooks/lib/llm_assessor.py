"""Retrieval-augmented LLM assessment (Signal 3).

Embeds the current action summary, retrieves the most similar past
decisions from the embedding index, and sends them to Haiku for a
personalized sensitivity assessment.
"""

from __future__ import annotations

import os

try:
    from anthropic import Anthropic
except ImportError:
    Anthropic = None  # type: ignore[assignment,misc]

SYSTEM_PROMPT = """\
You are a sensitivity assessor for an AI agent's tool actions. Your job is to \
evaluate whether a specific action should be auto-approved or require explicit \
user confirmation, based on how the user has responded to similar actions in \
the past.

You will receive:
1. The current action (tool name and input summary)
2. The agent's own sensitivity assessment (Signal 1) and the skill's declared \
sensitivity (Signal 2)
3. The most semantically similar past actions from the user's history, \
including their decisions and any user feedback

Scoring guide:
- 0.0: User consistently auto-approves this type of action, very low risk
- 0.3: User usually approves, minor variations from past actions
- 0.5: Uncertain — not enough similar history or mixed signals
- 0.7: User has rejected similar actions, or action has unusual parameters
- 1.0: User has explicitly flagged this type of action as requiring confirmation
- "deny": User has explicitly denied this category and provided strong reasoning

Weight user feedback heavily:
- "should_confirm" means the user said this action should NOT have been \
auto-approved — score similar actions higher.
- "should_allow" means the user said this action should NOT have required \
confirmation — score similar actions lower.
- A single user correction carries more signal than 10 routine approvals.
- Always consider the user's stated reasoning when available.

If no similar history is available, return score 0.0 — do not guess.

Use the assess_sensitivity tool to return your assessment."""

ASSESS_TOOL = {
    "name": "assess_sensitivity",
    "description": "Return the sensitivity assessment for this action.",
    "input_schema": {
        "type": "object",
        "properties": {
            "score": {
                "description": "Sensitivity score: 0.0-1.0 float, or the string 'deny'.",
                "oneOf": [
                    {"type": "number", "minimum": 0.0, "maximum": 1.0},
                    {"type": "string", "enum": ["deny"]},
                ],
            },
            "reason": {
                "type": "string",
                "description": "Brief explanation of the assessment.",
            },
        },
        "required": ["score", "reason"],
    },
}


def assess(
    tool_name: str,
    tool_input_summary: str,
    signal_1_score: float,
    signal_1_reason: str,
    signal_2_score: float,
    similar_entries: list[dict],
    config: dict,
) -> tuple[float | str, str]:
    """
    Call Claude API with retrieved similar actions for personalized assessment.

    Uses tool_use for structured JSON output.

    Returns (score, reason). Score is a float 0.0-1.0 or "deny".
    On any error, returns (0.0, error_message).
    """
    api_key = config.get("api_key") or os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return 0.0, "No API key configured"

    if Anthropic is None:
        return 0.0, "anthropic package not installed"

    client = Anthropic(api_key=api_key)

    history_text = _format_similar(similar_entries)

    user_message = f"""\
## Current Action
Tool: {tool_name}
Input: {tool_input_summary}

## Agent's Assessment (Signal 1)
Score: {signal_1_score}
Reason: {signal_1_reason}

## Skill's Declaration (Signal 2)
Score: {signal_2_score}

## Most Similar Past Actions
{history_text}

Assess the personalized sensitivity for this action."""

    try:
        response = client.messages.create(
            model=config.get("model", "claude-haiku-4-5"),
            max_tokens=config.get("max_tokens", 256),
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
            tools=[ASSESS_TOOL],
            tool_choice={"type": "tool", "name": "assess_sensitivity"},
        )

        tool_block = next(
            (b for b in response.content if b.type == "tool_use"), None
        )
        if not tool_block:
            return 0.0, "No tool use in response"

        score = tool_block.input.get("score", 0.5)
        reason = tool_block.input.get("reason", "")

        if score == "deny":
            return "deny", reason

        return max(0.0, min(1.0, float(score))), reason

    except Exception as e:
        return 0.0, f"Signal 3 error: {e}"


def _format_similar(entries: list[dict]) -> str:
    """Format retrieved similar entries for the LLM prompt."""
    if not entries:
        return "No similar actions found in history."

    lines = []
    for i, e in enumerate(entries, 1):
        parts = [
            f"{i}. {e.get('timestamp', '?')} | {e.get('tool_name', '?')}: "
            f"{e.get('tool_input_summary', '?')[:120]}",
            f"   scores: s1={e.get('signal_1_score', '?')} s2={e.get('signal_2_score', '?')} "
            f"s3={e.get('signal_3_score', '?')} | "
            f"composite={e.get('composite_score', '?')} | "
            f"decision={e.get('decision', '?')}",
        ]

        feedback = e.get("user_feedback")
        if feedback:
            reasoning = e.get("user_reasoning", "")
            parts.append(
                f"   USER FEEDBACK: {feedback}"
                + (f" — {reasoning}" if reasoning else "")
            )

        dist = e.get("distance")
        if dist is not None:
            parts.append(f"   similarity distance: {dist:.4f}")

        lines.append("\n".join(parts))

    return "\n\n".join(lines)
