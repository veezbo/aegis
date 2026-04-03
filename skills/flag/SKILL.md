---
name: flag
description: Flag a recent action's sensitivity decision as incorrect. Use when an action was auto-approved that shouldn't have been, or when a confirmation prompt was unnecessary.
user-invocable: true
disable-model-invocation: true
---

# Flag Incorrect Sensitivity Decision

The user wants to report that Aegis made a wrong decision on a recent action.

## Steps

1. List recent actions:

```bash
uv run --project __AEGIS_DIR__ python __AEGIS_DIR__/hooks/flag_cli.py list --limit 10
```

This returns a JSON array. Present each entry to the user as a numbered list showing:
- Timestamp
- Tool name
- Action summary (tool_input_summary)
- Decision (allow or ask)
- Composite sensitivity score

2. Ask the user which action(s) had the wrong decision (by number).

3. For each flagged action, determine the feedback type from the original decision:
   - If the action was **allow** (auto-approved) but shouldn't have been → `should_confirm`
   - If the action was **ask** (required confirmation) but didn't need to → `should_allow`

4. For each flagged action, ask: **"Why was this decision wrong?"**

5. For each flagged action, record the feedback:

```bash
uv run --project __AEGIS_DIR__ python __AEGIS_DIR__/hooks/flag_cli.py record "<tool_use_id>" "<should_confirm|should_allow>" "<user's reasoning>"
```

6. Confirm the feedback was recorded and explain that Aegis will use this to improve future scoring.

## Important

- Only the `list` and `record` commands modify history — do not edit the JSONL file directly
- The `tool_use_id` and `decision` come from the JSON output of the `list` command
- Shell-escape the user's reasoning string when passing it to `record`
- The feedback type is determined by the original decision, not by the user — don't ask
