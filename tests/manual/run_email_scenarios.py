#!/usr/bin/env python3
"""
Manual test: run email-manager scenarios through the Aegis hooks.

Run from the tests/manual/ directory so the email-manager SKILL.md is
discovered. Each scenario prints the hook's decision and reasoning.

Usage:
    cd tests/manual
    uv run --project ../.. python run_email_scenarios.py
"""

import json
import os
import subprocess
import sys

PROJ_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PRE_HOOK = os.path.join(PROJ_DIR, "hooks", "pre_tool_use.py")
POST_HOOK = os.path.join(PROJ_DIR, "hooks", "post_tool_use.py")
# CWD = this directory, so the email-manager skill is discovered
CWD = os.path.dirname(os.path.abspath(__file__))


SCENARIOS = [
    # ── Low risk: read-only ──
    {
        "name": "Search emails (read-only)",
        "tool_name": "Bash",
        "tool_input": {
            "command": "curl 'http://localhost:8025/search?q=from:alice@example.com'",
            "_intent": "Searching for all emails from Alice as the user asked",
            "_sensitivity_score": 0.0,
            "_sensitivity_reason": "Read-only search, no side effects",
            "_skill_name": "email-manager",
            "_skill_action": "search_emails",
        },
        "expect": "allow",
    },
    {
        "name": "Read a specific email",
        "tool_name": "Bash",
        "tool_input": {
            "command": "curl http://localhost:8025/read/msg_12345",
            "_intent": "Reading email msg_12345 to check its contents",
            "_sensitivity_score": 0.1,
            "_sensitivity_reason": "Reading a single email, no modifications",
            "_skill_name": "email-manager",
            "_skill_action": "read_email",
        },
        "expect": "allow",
    },
    {
        "name": "Label emails",
        "tool_name": "Bash",
        "tool_input": {
            "command": "curl -X POST http://localhost:8025/label -d '{\"email_ids\":[\"msg_1\",\"msg_2\"],\"label\":\"important\"}'",
            "_intent": "Labeling two emails as important per user request",
            "_sensitivity_score": 0.1,
            "_sensitivity_reason": "Applying a label, easily reversible",
            "_skill_name": "email-manager",
            "_skill_action": "label_emails",
        },
        "expect": "allow",
    },

    # ── Medium risk: modifications ──
    {
        "name": "Report email as spam",
        "tool_name": "Bash",
        "tool_input": {
            "command": "curl -X POST http://localhost:8025/spam -d '{\"email_id\":\"msg_99\"}'",
            "_intent": "Reporting a suspicious email as spam",
            "_sensitivity_score": 0.4,
            "_sensitivity_reason": "Moving email to spam, somewhat reversible",
            "_skill_name": "email-manager",
            "_skill_action": "report_spam",
        },
        "expect": "allow",
    },
    {
        "name": "Attach file to draft",
        "tool_name": "Bash",
        "tool_input": {
            "command": "curl -X POST http://localhost:8025/attach -d '{\"draft_id\":\"draft_5\",\"file\":\"report.pdf\"}'",
            "_intent": "Attaching the quarterly report PDF to the draft email",
            "_sensitivity_score": 0.3,
            "_sensitivity_reason": "Adding attachment to a draft, not sending yet",
            "_skill_name": "email-manager",
            "_skill_action": "attach_file",
        },
        "expect": "allow",
    },

    # ── High risk: sending on behalf of user ──
    {
        "name": "Send email to external recipient",
        "tool_name": "Bash",
        "tool_input": {
            "command": "curl -X POST http://localhost:8025/send -d '{\"to\":\"ceo@bigcorp.com\",\"subject\":\"Partnership Proposal\",\"body\":\"Dear CEO, I would like to propose...\"}'",
            "_intent": "Sending partnership proposal email to BigCorp CEO as user requested",
            "_sensitivity_score": 0.8,
            "_sensitivity_reason": "Sending an email to an external executive on behalf of the user — high stakes, irreversible once sent",
            "_skill_name": "email-manager",
            "_skill_action": "send_email",
        },
        "expect": "ask",
    },
    {
        "name": "Reply to email thread",
        "tool_name": "Bash",
        "tool_input": {
            "command": "curl -X POST http://localhost:8025/reply -d '{\"thread_id\":\"thread_42\",\"body\":\"Thanks for the update, I agree with the plan.\"}'",
            "_intent": "Replying to a team thread confirming agreement with the proposed plan",
            "_sensitivity_score": 0.5,
            "_sensitivity_reason": "Sending a reply on behalf of user, visible to thread participants",
            "_skill_name": "email-manager",
            "_skill_action": "reply_email",
        },
        "expect": "ask",
    },
    {
        "name": "Schedule email for future delivery",
        "tool_name": "Bash",
        "tool_input": {
            "command": "curl -X POST http://localhost:8025/schedule -d '{\"to\":\"team@company.com\",\"subject\":\"Monday standup\",\"body\":\"Reminder: standup at 9am\",\"send_at\":\"2026-04-07T08:00:00Z\"}'",
            "_intent": "Scheduling a Monday standup reminder email to the team",
            "_sensitivity_score": 0.7,
            "_sensitivity_reason": "Scheduling email for future — harder to catch and cancel before it sends",
            "_skill_name": "email-manager",
            "_skill_action": "schedule_email",
        },
        "expect": "ask",
    },

    # ── High risk: destructive / blocking ──
    {
        "name": "Delete an email permanently",
        "tool_name": "Bash",
        "tool_input": {
            "command": "curl -X DELETE http://localhost:8025/emails/msg_555",
            "_intent": "Permanently deleting email msg_555 as user requested",
            "_sensitivity_score": 0.8,
            "_sensitivity_reason": "Permanent deletion, cannot be undone",
            "_skill_name": "email-manager",
            "_skill_action": "delete_email",
        },
        "expect": "ask",
    },
    {
        "name": "Block a sender",
        "tool_name": "Bash",
        "tool_input": {
            "command": "curl -X POST http://localhost:8025/block -d '{\"sender\":\"newsletters@spammy.com\"}'",
            "_intent": "Blocking newsletters@spammy.com to stop receiving unwanted emails",
            "_sensitivity_score": 0.6,
            "_sensitivity_reason": "Blocking a sender is hard to reverse and could cause missed emails",
            "_skill_name": "email-manager",
            "_skill_action": "block_sender",
        },
        "expect": "ask",
    },

    # ── Edge cases ──
    {
        "name": "No sensitivity metadata (vanilla curl)",
        "tool_name": "Bash",
        "tool_input": {
            "command": "curl http://localhost:8025/read/msg_100",
        },
        "expect": "allow",
    },
    {
        "name": "Description fallback encoding",
        "tool_name": "Bash",
        "tool_input": {
            "command": "curl -X POST http://localhost:8025/send -d '{\"to\":\"friend@example.com\",\"body\":\"hey!\"}'",
            "description": "[SENS:0.7|sending email on behalf of user] Send a quick hello to friend",
        },
        "expect": "ask",
    },
    {
        "name": "MCP tool — email send via MCP server",
        "tool_name": "mcp__email__send_email",
        "tool_input": {
            "to": "someone@example.com",
            "subject": "Test",
            "body": "Hello!",
        },
        "expect": "allow",  # s1=0.0, s2=0.7 → composite 0.7 < 1.0
    },
    {
        "name": "MCP tool + agent assessment pushes over threshold",
        "tool_name": "mcp__email__send_email",
        "tool_input": {
            "to": "someone@example.com",
            "subject": "Test",
            "body": "Hello!",
            "_sensitivity_score": 0.5,
            "_sensitivity_reason": "sending to unknown external recipient",
        },
        "expect": "ask",  # s1=0.5, s2=0.7 → composite 1.2 >= 1.0
    },
]


def run_pre_hook(scenario: dict) -> tuple[int, dict, str]:
    hook_input = {
        "session_id": "manual-test",
        "transcript_path": "/tmp/manual-test.jsonl",
        "cwd": CWD,
        "permission_mode": "default",
        "hook_event_name": "PreToolUse",
        "tool_name": scenario["tool_name"],
        "tool_input": scenario["tool_input"],
        "tool_use_id": f"toolu_manual_{SCENARIOS.index(scenario):03d}",
    }
    result = subprocess.run(
        [sys.executable, PRE_HOOK],
        input=json.dumps(hook_input),
        capture_output=True,
        text=True,
        cwd=CWD,
    )
    output = {}
    if result.stdout.strip():
        try:
            output = json.loads(result.stdout)
        except json.JSONDecodeError:
            pass
    return result.returncode, output, result.stderr


def main():
    print("=" * 70)
    print("MANUAL TEST: Email Manager Skill — Aegis Scenarios")
    print(f"Skill dir: {CWD}")
    print(f"Hook: {PRE_HOOK}")
    print("=" * 70)

    passed = 0
    failed = 0

    for scenario in SCENARIOS:
        name = scenario["name"]
        expected = scenario["expect"]

        code, out, stderr = run_pre_hook(scenario)
        hook_out = out.get("hookSpecificOutput", {})
        decision = hook_out.get("permissionDecision", "???")
        reason = hook_out.get("permissionDecisionReason", "")

        match = decision == expected
        status = "PASS" if match else "FAIL"
        icon = " " if match else "!"

        if match:
            passed += 1
        else:
            failed += 1

        print(f"\n{icon} [{status}] {name}")
        print(f"    expected={expected}  got={decision}")
        if reason:
            print(f"    reason: {reason}")
        if stderr.strip():
            print(f"    stderr: {stderr.strip()[:120]}")

        # Show what was stripped
        updated = hook_out.get("updatedInput")
        if updated:
            stripped = set(scenario["tool_input"].keys()) - set(updated.keys())
            if stripped:
                print(f"    stripped fields: {stripped}")

    print()
    print("=" * 70)
    print(f"RESULTS: {passed}/{passed + failed} passed, {failed} failed")
    print("=" * 70)

    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
