#!/usr/bin/env python3
"""
Aegis — PreToolUse Hook

Evaluates tool actions using three independent signals:

  Signal 1 — Agent self-assessment: extracted from _sensitivity_score in
             tool_input, or [SENS:...] in the description field.
  Signal 2 — Skill-declared sensitivity: looked up from action-sensitivity
             maps in SKILL.md frontmatter.
  Signal 3 — Retrieval-augmented LLM assessment: embeds the current action
             summary, retrieves the most similar past decisions from the
             embedding index (Model2Vec + sqlite-vec), and sends them to
             Haiku for a personalized sensitivity score.

All three signals are combined into a composite score. If the composite
meets the threshold, the action requires user confirmation.
"""

from __future__ import annotations

import json
import os
import sys

# Add parent directory to path so we can import lib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib.history import append_entry
from lib.scoring import Signal, compute_composite
from lib.skill_parser import discover_skills, identify_skill, match_action

try:
    import tomllib
except ImportError:
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ImportError:
        tomllib = None  # type: ignore[assignment]


def load_config() -> dict:
    """Load configuration: repo default, then user override merged on top."""
    defaults = {
        "gate": {
            "ask_threshold": 1.0,
            "borderline_low": 0.7,
            "borderline_high": 0.99,
        },
        "signal3": {
            "enabled": False,
        },
        "history": {
            "path": os.path.expanduser("~/.claude/aegis-history.jsonl"),
            "max_entries": 10000,
        },
        "embeddings": {
            "db_path": os.path.expanduser("~/.claude/aegis-embeddings.db"),
            "retrieval_k": 10,
        },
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


def extract_signal_1(tool_input: dict, tool_name: str) -> Signal:
    """
    Extract agent self-assessment from tool_input.

    Primary: reads _sensitivity_score field from tool_input.
    Fallback: parses [SENS:0.7|reason] from Bash description field.
    Default: 0.0 if neither is present.
    """
    import re

    # Primary: extra field in tool_input
    raw_score = tool_input.get("_sensitivity_score")
    if raw_score is not None:
        reason = tool_input.get("_sensitivity_reason", "")
        if raw_score == "deny":
            return Signal(score="deny", reason=reason, source="tool_input")
        try:
            score = float(raw_score)
            return Signal(score=max(0.0, min(1.0, score)), reason=reason, source="tool_input")
        except (ValueError, TypeError):
            pass

    # Fallback: parse [SENS:0.7|reason] or [SENS:0.7|action|reason] from description field
    description = tool_input.get("description", "")
    if description:
        # Try 3-part format: [SENS:score|action|reason]
        match3 = re.match(r"\[SENS:([\d.]+|deny)\|([^|]*)\|([^\]]*)\]\s*(.*)", description, re.DOTALL)
        # Try 2-part format: [SENS:score|reason]
        match2 = re.match(r"\[SENS:([\d.]+|deny)\|([^\]]*)\]\s*(.*)", description, re.DOTALL)
        match = match3 or match2
        if match:
            raw = match.group(1)
            reason = match.group(3) if match3 else match.group(2)
            if raw == "deny":
                return Signal(score="deny", reason=reason, source="description")
            try:
                score = float(raw)
                return Signal(score=max(0.0, min(1.0, score)), reason=reason, source="description")
            except ValueError:
                pass

    return Signal(score=0.0, reason="no agent assessment provided", source="default")


def extract_signal_2(tool_name: str, tool_input: dict, cwd: str) -> Signal:
    """Look up skill-declared sensitivity from SKILL.md frontmatter.

    Identifies which single skill (if any) is active for this tool call,
    then matches the action within that skill. If no skill is identified,
    returns 0.0 — unrelated skills never contribute.
    """
    skills = discover_skills(cwd)

    if not skills:
        return Signal(score=0.0, reason="no skills found", source="default")

    found = identify_skill(tool_name, tool_input, skills)
    if not found:
        return Signal(score=0.0, reason="no active skill identified", source="default")

    _path, skill = found
    action_name, score = match_action(tool_name, tool_input, skill)

    if score == "deny":
        return Signal(
            score="deny",
            reason=f"Action '{action_name}' denied by skill '{skill.skill_name}'",
            source=f"skill:{skill.skill_name}",
        )

    if action_name:
        return Signal(
            score=float(score),
            reason=f"Action '{action_name}' in skill '{skill.skill_name}'",
            source=f"skill:{skill.skill_name}",
        )

    return Signal(
        score=float(score),
        reason=f"Default sensitivity for skill '{skill.skill_name}'",
        source=f"skill:{skill.skill_name}",
    )


def extract_signal_3(
    tool_name: str,
    tool_input_summary: str,
    signal_1: Signal,
    signal_2: Signal,
    config: dict,
    db_path: str,
) -> Signal:
    """
    Retrieval-augmented LLM assessment.

    Embeds the current action summary, retrieves the most similar past
    decisions from the embedding index, and sends them to Haiku for a
    personalized sensitivity score.

    Short-circuits if Signal 3 is disabled, if Signals 1+2 already
    resolve the decision, or on any error (returns 0.0, never blocks).
    """
    s3_config = config.get("signal3", {})
    if not s3_config.get("enabled", False):
        return Signal(score=0.0, reason="signal3 disabled", source="skipped")

    retrieval_k = config.get("embeddings", {}).get("retrieval_k", 10)

    try:
        from lib.embeddings import search_similar
        from lib.llm_assessor import assess

        # Retrieve similar past actions
        similar = search_similar(tool_input_summary, k=retrieval_k, db_path=db_path)

        score, reason = assess(
            tool_name=tool_name,
            tool_input_summary=tool_input_summary,
            signal_1_score=signal_1.numeric_score if not signal_1.is_deny else 1.0,
            signal_1_reason=signal_1.reason,
            signal_2_score=signal_2.numeric_score if not signal_2.is_deny else 1.0,
            similar_entries=similar,
            config=s3_config,
        )

        if score == "deny":
            return Signal(score="deny", reason=reason, source="llm")

        return Signal(score=float(score), reason=reason, source="llm")

    except Exception as e:
        return Signal(score=0.0, reason=f"Signal 3 error: {e}", source="error")


def summarize_tool_input(tool_name: str, tool_input: dict) -> str:
    """
    Build an embedding-friendly summary of a tool call.

    Combines the concrete action (command, file path, etc.) with available
    semantic context: Claude's description of intent, sensitivity reasoning,
    and skill/action metadata.  The result is stored in JSONL history and
    will eventually be used for semantic similarity retrieval.
    """
    # Core action content — what is actually being done
    if tool_name == "Bash":
        core = tool_input.get("command", "")[:200]
    elif tool_name in ("Edit", "Write"):
        core = tool_input.get("file_path", "")
    elif tool_name == "Read":
        core = tool_input.get("file_path", "")
    elif tool_name.startswith("mcp__"):
        # Strip Aegis metadata from the serialized input
        clean = {k: v for k, v in tool_input.items()
                 if not k.startswith(("_sensitivity", "_skill", "_intent"))}
        core = f"{tool_name}({json.dumps(clean)[:150]})"
    else:
        clean = {k: v for k, v in tool_input.items()
                 if not k.startswith(("_sensitivity", "_skill", "_intent"))}
        core = f"{tool_name}({json.dumps(clean)[:150]})"

    parts = [core]

    # Claude's plaintext description of what it's trying to accomplish and why
    intent = tool_input.get("_intent", "")
    if intent:
        parts.append(intent[:200])

    # Claude's own description of what it's trying to do (Bash has this field)
    description = tool_input.get("description", "")
    if description:
        # Strip [SENS:...] prefix if present — that's metadata, not intent
        import re
        cleaned = re.sub(r"^\[SENS:[^\]]*\]\s*", "", description).strip()
        if cleaned and cleaned != core and cleaned != intent:
            parts.append(cleaned[:150])

    # Skill and action context
    skill_name = tool_input.get("_skill_name", "")
    skill_action = tool_input.get("_skill_action", "")
    if skill_name or skill_action:
        tag = f"skill:{skill_name}" if skill_name else ""
        if skill_action:
            tag = f"{tag}/{skill_action}" if tag else f"action:{skill_action}"
        parts.append(tag)

    # Sensitivity reasoning — why Claude thinks this is risky (or not)
    reason = tool_input.get("_sensitivity_reason", "")
    if reason:
        parts.append(f"reason: {reason[:100]}")

    return " | ".join(parts)


def strip_sensitivity_fields(tool_input: dict) -> dict | None:
    """
    Return updatedInput with sensitivity metadata removed and [SENS:...]
    cleaned from description.

    Returns a full copy of tool_input minus the sensitivity fields, which is
    safe regardless of whether updatedInput does a merge or full replacement
    (the docs don't specify). Returns None if nothing needs stripping.
    """
    import re

    sensitivity_fields = {"_sensitivity_score", "_sensitivity_reason", "_skill_name", "_skill_action", "_intent"}
    has_sensitivity_fields = bool(sensitivity_fields & set(tool_input.keys()))

    description = tool_input.get("description", "")
    cleaned_description = re.sub(r"^\[SENS:[^\]]*\]\s*", "", description) if description else description
    has_description_change = cleaned_description != description

    if not has_sensitivity_fields and not has_description_change:
        return None

    # Build full copy minus sensitivity fields (safe for both merge and replace)
    result = {k: v for k, v in tool_input.items() if k not in sensitivity_fields}
    if has_description_change:
        result["description"] = cleaned_description

    return result


def build_output(
    decision: str,
    reason: str,
    tool_input: dict,
    additional_context: str | None = None,
) -> dict:
    """Build the JSON output for Claude Code."""
    hook_output: dict = {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": reason,
    }

    updated = strip_sensitivity_fields(tool_input)
    if updated is not None:
        hook_output["updatedInput"] = updated

    if additional_context:
        hook_output["additionalContext"] = additional_context

    return {"hookSpecificOutput": hook_output}


def main() -> None:
    try:
        input_data = json.load(sys.stdin)
    except json.JSONDecodeError:
        # Can't parse input — allow by default (don't block on hook errors)
        sys.exit(0)

    tool_name = input_data.get("tool_name", "")
    tool_input = input_data.get("tool_input", {})
    cwd = input_data.get("cwd", os.getcwd())
    session_id = input_data.get("session_id", "")
    tool_use_id = input_data.get("tool_use_id", "")

    # Skip in plan mode — nothing executes, gating is unnecessary
    permission_mode = input_data.get("permission_mode", "")
    if permission_mode == "plan":
        output = build_output("allow", "Plan mode — no execution", tool_input)
        json.dump(output, sys.stdout)
        sys.exit(0)

    config = load_config()
    threshold = config.get("gate", {}).get("ask_threshold", 1.0)
    history_path = os.path.expanduser(
        config.get("history", {}).get("path", "~/.claude/aegis-history.jsonl")
    )
    db_path = os.path.expanduser(
        config.get("embeddings", {}).get("db_path", "~/.claude/aegis-embeddings.db")
    )

    # Extract action name from description [SENS:score|action|reason] if present,
    # so Signal 2 can use it for matching (since extra tool_input fields are rejected
    # by Claude Code, the description field is the only reliable delivery method).
    import re
    desc = tool_input.get("description", "")
    desc_match = re.match(r"\[SENS:[\d.]+(?:|deny)\|([^|]+)\|", desc)
    if desc_match and not tool_input.get("_skill_action"):
        tool_input["_skill_action"] = desc_match.group(1)

    # Signal 1: Agent self-assessment
    s1 = extract_signal_1(tool_input, tool_name)

    # Signal 2: Skill-declared sensitivity
    s2 = extract_signal_2(tool_name, tool_input, cwd)

    # Signal 3: Retrieval-augmented LLM assessment
    # Short-circuits if no skill is active, or if S1+S2 already resolve the decision.
    tool_summary = summarize_tool_input(tool_name, tool_input)
    no_skill_active = s2.source == "default"
    if no_skill_active:
        s3 = Signal(score=0.0, reason="no active skill", source="skipped")
    elif s1.is_deny or s2.is_deny or (s1.numeric_score + s2.numeric_score >= threshold):
        s3 = Signal(score=0.0, reason="short-circuited (s1+s2 resolved)", source="skipped")
    else:
        s3 = extract_signal_3(tool_name, tool_summary, s1, s2, config, db_path)

    # Compute composite from all three signals
    result = compute_composite(s1, s2, s3, ask_threshold=threshold)

    # Log to history
    log_entry = {
        "session_id": session_id,
        "tool_use_id": tool_use_id,
        "tool_name": tool_name,
        "tool_input_summary": tool_summary,
        "signal_1_score": s1.score,
        "signal_1_reason": s1.reason,
        "signal_1_source": s1.source,
        "signal_2_score": s2.score,
        "signal_2_reason": s2.reason,
        "signal_2_source": s2.source,
        "signal_3_score": s3.score,
        "signal_3_reason": s3.reason,
        "signal_3_source": s3.source,
        "composite_score": result.composite,
        "decision": result.decision,
        "decision_reason": result.decision_reason,
        "user_decision": None,
        "user_feedback": None,
        "user_reasoning": None,
    }

    try:
        append_entry(log_entry, history_path)
    except OSError:
        pass  # Don't block on logging failures

    # Index the entry for future semantic retrieval
    try:
        from lib.embeddings import index_entry
        index_entry(log_entry, db_path)
    except Exception:
        pass  # Don't block on indexing failures

    # Build and output the decision
    output = build_output(result.decision, result.decision_reason, tool_input)
    json.dump(output, sys.stdout)
    sys.exit(0)


if __name__ == "__main__":
    main()
