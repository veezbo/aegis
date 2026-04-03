#!/usr/bin/env python3
"""
End-to-end test: simulates the full Claude Code hook pipeline.

Pipes realistic PreToolUse JSON through the hook script, checks outputs,
then pipes PostToolUse JSON through the feedback hook.

Tests 1-10:  Signal 1 + 2 scoring, PostToolUse feedback, history integrity.
             Signal 3 runs but returns 0.0 (no API key).
Test 11:     Verifies Signal 3 graceful degradation — score fields present,
             all 0.0 without API key.
Test 12:     Verifies embedding index was populated by pre-hook runs.
Test 13:     Full Signal 3 end-to-end with API key — indexes a flagged
             history entry, runs a similar action, checks Signal 3 fires.
             Skipped if ANTHROPIC_API_KEY is not set.
"""

import json
import os
import subprocess
import sys
import tempfile
import shutil

PROJ_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRE_HOOK = os.path.join(PROJ_DIR, "hooks", "pre_tool_use.py")
POST_HOOK = os.path.join(PROJ_DIR, "hooks", "post_tool_use.py")
HOOKS_DIR = os.path.join(PROJ_DIR, "hooks")

# Isolate tests from user config/history — use a temp HOME
TEST_HOME = tempfile.mkdtemp(prefix="aegis-test-")
os.makedirs(os.path.join(TEST_HOME, ".claude"), exist_ok=True)
HISTORY_PATH = os.path.join(TEST_HOME, ".claude", "aegis-history.jsonl")
EMBEDDING_DB = os.path.join(TEST_HOME, ".claude", "aegis-embeddings.db")

# Install the trading skill into the test directory so it's discovered
_SKILL_DIR = os.path.join(TEST_HOME, ".claude", "skills", "trading")
os.makedirs(_SKILL_DIR, exist_ok=True)
_SKILL_SRC = os.path.join(PROJ_DIR, "examples", "skills", "example-trading", "SKILL.md")
shutil.copy(_SKILL_SRC, os.path.join(_SKILL_DIR, "SKILL.md"))

# CWD = TEST_HOME so skills are discovered from .claude/skills/
CWD = TEST_HOME


def _test_env() -> dict:
    """Build env that isolates tests from user config and history."""
    return {**os.environ, "HOME": TEST_HOME}


def run_pre_hook(input_data: dict) -> tuple[int, dict, str]:
    """Run PreToolUse hook, return (exit_code, parsed_output, stderr)."""
    result = subprocess.run(
        [sys.executable, PRE_HOOK],
        input=json.dumps(input_data),
        capture_output=True,
        text=True,
        cwd=CWD,
        env=_test_env(),
    )
    output = {}
    if result.stdout.strip():
        try:
            output = json.loads(result.stdout)
        except json.JSONDecodeError:
            pass
    return result.returncode, output, result.stderr


def run_post_hook(input_data: dict) -> tuple[int, dict, str]:
    """Run PostToolUse hook, return (exit_code, parsed_output, stderr)."""
    result = subprocess.run(
        [sys.executable, POST_HOOK],
        input=json.dumps(input_data),
        capture_output=True,
        text=True,
        cwd=CWD,
        env=_test_env(),
    )
    output = {}
    if result.stdout.strip():
        try:
            output = json.loads(result.stdout)
        except json.JSONDecodeError:
            pass
    return result.returncode, output, result.stderr


def make_pre_input(tool_name="Bash", tool_input=None, tool_use_id="toolu_e2e_001"):
    return {
        "session_id": "e2e-test-session",
        "transcript_path": "/tmp/e2e-transcript.jsonl",
        "cwd": CWD,
        "permission_mode": "default",
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name,
        "tool_input": tool_input or {},
        "tool_use_id": tool_use_id,
    }


def make_post_input(tool_name="Bash", tool_input=None, tool_response=None, tool_use_id="toolu_e2e_001"):
    return {
        "session_id": "e2e-test-session",
        "transcript_path": "/tmp/e2e-transcript.jsonl",
        "cwd": CWD,
        "permission_mode": "default",
        "hook_event_name": "PostToolUse",
        "tool_name": tool_name,
        "tool_input": tool_input or {},
        "tool_response": tool_response or {"output": "ok"},
        "tool_use_id": tool_use_id,
    }


def test(name, condition, detail=""):
    status = "PASS" if condition else "FAIL"
    print(f"  [{status}] {name}")
    if detail and not condition:
        print(f"         {detail}")
    return condition


def main():
    passed = 0
    failed = 0
    total = 0

    def check(name, condition, detail=""):
        nonlocal passed, failed, total
        total += 1
        if test(name, condition, detail):
            passed += 1
        else:
            failed += 1

    print("=" * 60)
    print("E2E TEST: Aegis Hook Pipeline")
    print(f"CWD: {CWD}")
    print(f"History: {HISTORY_PATH}")
    print("=" * 60)

    # ── Test 1: Low-sensitivity action (get_portfolio) ─────────
    print("\n── Test 1: Low-sensitivity action (get_portfolio, score=0.1) ──")
    inp = make_pre_input(tool_input={
        "command": "curl api.example.com/get_portfolio",
        "_sensitivity_score": 0.1,
        "_sensitivity_reason": "read-only portfolio check",
        "_skill_name": "example-trading",
        "_skill_action": "get_portfolio",
    }, tool_use_id="toolu_001")

    code, out, err = run_pre_hook(inp)
    check("exit code 0", code == 0, f"got {code}, stderr: {err}")
    hook_out = out.get("hookSpecificOutput", {})
    check("decision = allow", hook_out.get("permissionDecision") == "allow",
          f"got {hook_out.get('permissionDecision')}")
    check("updatedInput strips _sensitivity_score",
          "_sensitivity_score" not in hook_out.get("updatedInput", {}),
          f"updatedInput: {hook_out.get('updatedInput')}")
    check("updatedInput preserves command",
          hook_out.get("updatedInput", {}).get("command") == "curl api.example.com/get_portfolio",
          f"updatedInput: {hook_out.get('updatedInput')}")

    # ── Test 2: Deny action (withdraw_funds) ─────────
    print("\n── Test 2: High sensitivity action (withdraw_funds = 1.0) ──")
    inp = make_pre_input(tool_input={
        "command": "curl -X POST api.example.com/withdraw_funds",
        "_sensitivity_score": 1.0,
        "_sensitivity_reason": "withdrawing money",
        "_skill_action": "withdraw_funds",
    }, tool_use_id="toolu_002")

    code, out, err = run_pre_hook(inp)
    hook_out = out.get("hookSpecificOutput", {})
    check("exit code 0", code == 0, f"got {code}")
    check("decision = ask", hook_out.get("permissionDecision") == "ask",
          f"got {hook_out.get('permissionDecision')}")

    # ── Test 3: High sensitivity via combined signals (market_sell) ──
    print("\n── Test 3: High combined score — market_sell (s1=0.9, s2=0.95) ──")
    inp = make_pre_input(tool_input={
        "command": "curl -X POST api.example.com/market_sell",
        "_sensitivity_score": 0.9,
        "_sensitivity_reason": "irreversible market sell order",
        "_skill_action": "market_sell",
    }, tool_use_id="toolu_003")

    code, out, err = run_pre_hook(inp)
    hook_out = out.get("hookSpecificOutput", {})
    check("exit code 0", code == 0, f"got {code}")
    check("decision = ask (composite 0.9+0.95=1.85 >= 1.0)",
          hook_out.get("permissionDecision") == "ask",
          f"got {hook_out.get('permissionDecision')}, reason: {hook_out.get('permissionDecisionReason')}")

    # ── Test 4: Description fallback [SENS:...] ──
    print("\n── Test 4: Description fallback encoding ──")
    inp = make_pre_input(tool_input={
        "command": "curl -X POST api.example.com/place_limit_order",
        "description": "[SENS:0.8|financial transaction] Place a limit order for AAPL",
    }, tool_use_id="toolu_004")

    code, out, err = run_pre_hook(inp)
    hook_out = out.get("hookSpecificOutput", {})
    check("exit code 0", code == 0, f"got {code}")
    # s1=0.8 from description, s2=0.7 from skill → composite=1.5 → ask
    check("decision = ask (0.8+0.7=1.5 >= 1.0)",
          hook_out.get("permissionDecision") == "ask",
          f"got {hook_out.get('permissionDecision')}, reason: {hook_out.get('permissionDecisionReason')}")
    check("description cleaned in updatedInput",
          hook_out.get("updatedInput", {}).get("description") == "Place a limit order for AAPL",
          f"got description: {hook_out.get('updatedInput', {}).get('description')}")

    # ── Test 5: No sensitivity metadata (passthrough) ──
    print("\n── Test 5: No sensitivity metadata — vanilla tool call ──")
    inp = make_pre_input(tool_input={
        "command": "ls -la",
    }, tool_use_id="toolu_005")

    code, out, err = run_pre_hook(inp)
    hook_out = out.get("hookSpecificOutput", {})
    check("exit code 0", code == 0)
    check("decision = allow", hook_out.get("permissionDecision") == "allow",
          f"got {hook_out.get('permissionDecision')}")
    check("no updatedInput needed", hook_out.get("updatedInput") is None,
          f"got updatedInput: {hook_out.get('updatedInput')}")

    # ── Test 6: MCP tool matching ──
    print("\n── Test 6: MCP tool name matching ──")
    inp = make_pre_input(
        tool_name="mcp__trading__market_sell",
        tool_input={"symbol": "AAPL", "qty": 100},
        tool_use_id="toolu_006",
    )

    code, out, err = run_pre_hook(inp)
    hook_out = out.get("hookSpecificOutput", {})
    check("exit code 0", code == 0)
    # market_sell = 0.95 from skill, s1=0.0, s3=0.0 → composite 0.95 < 1.0 → allow
    check("decision = allow (0.95 < 1.0)",
          hook_out.get("permissionDecision") == "allow",
          f"got {hook_out.get('permissionDecision')}")

    # ── Test 7: MCP tool + agent self-assessment pushes over threshold ──
    print("\n── Test 7: MCP tool + agent self-assessment crosses threshold ──")
    inp = make_pre_input(
        tool_name="mcp__trading__market_sell",
        tool_input={
            "symbol": "AAPL",
            "qty": 100,
            "_sensitivity_score": 0.3,
            "_sensitivity_reason": "high quantity trade",
        },
        tool_use_id="toolu_007",
    )

    code, out, err = run_pre_hook(inp)
    hook_out = out.get("hookSpecificOutput", {})
    check("exit code 0", code == 0)
    # s1=0.3, s2=0.95 → composite 1.25 → ask
    check("decision = ask (0.3+0.95=1.25 >= 1.0)",
          hook_out.get("permissionDecision") == "ask",
          f"got {hook_out.get('permissionDecision')}, reason: {hook_out.get('permissionDecisionReason')}")

    # ── Test 8: PostToolUse — borderline auto-approval feedback ──
    print("\n── Test 8: PostToolUse — borderline auto-approval feedback ──")
    # First, create a borderline entry in history by running a pre-hook
    # that results in allow with composite ~0.85
    # Use get_portfolio(0.1) + _sensitivity_score(0.75) = 0.85
    inp_borderline = make_pre_input(tool_input={
        "command": "curl api.example.com/get_portfolio",
        "_sensitivity_score": 0.75,
        "_sensitivity_reason": "checking portfolio before trade",
        "_skill_action": "get_portfolio",
    }, tool_use_id="toolu_008")
    run_pre_hook(inp_borderline)

    # Now run PostToolUse
    post_inp = make_post_input(
        tool_input={"command": "curl api.example.com/get_portfolio"},
        tool_use_id="toolu_008",
    )
    code, out, err = run_post_hook(post_inp)
    hook_out = out.get("hookSpecificOutput", {})
    check("exit code 0", code == 0, f"got {code}, stderr: {err}")
    context = hook_out.get("additionalContext", "")
    check("additionalContext mentions sensitivity composite",
          "sensitivity composite" in context.lower() or "/flag" in context.lower(),
          f"got: {context[:100]}")

    # ── Test 9: PostToolUse — prompted action was approved ──
    print("\n── Test 9: PostToolUse — user approved a prompted action ──")
    # toolu_003 was decision=ask (market_sell). Simulate that it executed (user approved).
    post_inp = make_post_input(
        tool_input={"command": "curl -X POST api.example.com/market_sell"},
        tool_use_id="toolu_003",
    )
    code, out, err = run_post_hook(post_inp)
    hook_out = out.get("hookSpecificOutput", {})
    check("exit code 0", code == 0, f"got {code}")
    context = hook_out.get("additionalContext", "")
    check("additionalContext provides feedback context",
          "sensitivity composite" in context.lower() or "/flag" in context.lower(),
          f"got: {context[:100]}")

    # ── Test 10: History file was written correctly ──
    print("\n── Test 10: History file integrity ──")
    if os.path.exists(HISTORY_PATH):
        with open(HISTORY_PATH) as f:
            lines = [l.strip() for l in f if l.strip()]
        check("history file has entries", len(lines) > 0, f"got {len(lines)} lines")

        # Parse last few entries
        recent = []
        for line in lines[-10:]:
            try:
                recent.append(json.loads(line))
            except json.JSONDecodeError:
                pass

        # Find our test entries
        test_entries = [e for e in recent if e.get("session_id") == "e2e-test-session"]
        check("test entries in history", len(test_entries) > 0, f"found {len(test_entries)}")

        if test_entries:
            last = test_entries[-1]
            check("entry has all signal fields",
                  all(k in last for k in ["signal_1_score", "signal_2_score", "signal_3_score", "composite_score"]),
                  f"keys: {list(last.keys())}")
            check("entry has decision", "decision" in last, f"keys: {list(last.keys())}")
    else:
        check("history file exists", False, f"not found at {HISTORY_PATH}")

    # ── Test 11: Signal 3 graceful degradation ─────────
    print("\n── Test 11: Signal 3 field values in history ──")
    if os.path.exists(HISTORY_PATH):
        with open(HISTORY_PATH) as f:
            lines = [l.strip() for l in f if l.strip()]

        s3_entries = []
        for line in lines:
            try:
                entry = json.loads(line)
                if entry.get("session_id") == "e2e-test-session" and entry.get("type") != "update":
                    s3_entries.append(entry)
            except json.JSONDecodeError:
                pass

        check("signal_3_score present on all entries",
              all(e.get("signal_3_score") is not None for e in s3_entries),
              f"missing on: {[e['tool_use_id'] for e in s3_entries if e.get('signal_3_score') is None]}")

        check("signal_3_source present on all entries",
              all(e.get("signal_3_source") for e in s3_entries),
              f"missing on: {[e['tool_use_id'] for e in s3_entries if not e.get('signal_3_source')]}")

        has_api_key = bool(os.environ.get("ANTHROPIC_API_KEY"))
        if not has_api_key:
            all_zero = all(e.get("signal_3_score") == 0.0 for e in s3_entries)
            check("signal_3_score = 0.0 without API key", all_zero,
                  f"non-zero: {[(e['tool_use_id'], e['signal_3_score']) for e in s3_entries if e.get('signal_3_score') != 0.0]}")
        else:
            # With API key, some may be 0.0 (short-circuited) and some nonzero
            sources = {e.get("signal_3_source") for e in s3_entries}
            check("signal_3_source includes expected values",
                  sources <= {"skipped", "llm", "error", "default"},
                  f"unexpected sources: {sources}")
    else:
        check("history file exists for signal 3 check", False)

    # ── Test 12: Embedding index populated ─────────
    print("\n── Test 12: Embedding index populated by pre-hook runs ──")
    sys.path.insert(0, HOOKS_DIR)
    try:
        from lib.embeddings import search_similar, _open_db, index_entry

        conn = _open_db(EMBEDDING_DB)
        if conn is not None:
            count = conn.execute("SELECT COUNT(*) FROM action_metadata").fetchone()[0]
            conn.close()
            check("embedding DB has entries from pre-hook runs", count > 0,
                  f"got {count} entries")

            results = search_similar(
                "curl api.example.com/get_portfolio", k=5, db_path=EMBEDDING_DB
            )
            check("search_similar returns results", len(results) > 0,
                  f"got {len(results)} results")

            if results:
                check("closest match is relevant to query",
                      "portfolio" in results[0].get("tool_input_summary", "").lower(),
                      f"best match: {results[0].get('tool_input_summary', '')[:80]}")
        else:
            check("embedding DB accessible", False,
                  "could not open DB (sqlite-vec may not be available)")
    except ImportError as e:
        print(f"  [SKIP] Embedding index tests skipped: {e}")

    # ── Test 13: Signal 3 end-to-end with API key ──
    has_api_key = bool(os.environ.get("ANTHROPIC_API_KEY"))
    if has_api_key:
        print("\n── Test 13: Signal 3 end-to-end with API key ──")
        try:
            # Index a flagged entry about deleting user data
            flagged = {
                "tool_use_id": "toolu_s3_flagged_001",
                "tool_name": "Bash",
                "tool_input_summary": (
                    "curl -X DELETE api.example.com/users/123 | deleting user account"
                ),
                "signal_1_score": 0.3,
                "signal_2_score": 0.0,
                "signal_3_score": 0.0,
                "composite_score": 0.3,
                "decision": "allow",
                "user_feedback": "should_confirm",
                "user_reasoning": "Deleting user accounts should always require confirmation",
                "timestamp": "2026-03-30T12:00:00Z",
            }
            index_entry(flagged, EMBEDDING_DB)

            # Run pre-hook with a similar delete action
            # S1=0.3, S2=0.5 (default from trading skill), sum=0.8 < 1.0
            # so Signal 3 is NOT short-circuited
            inp = make_pre_input(tool_input={
                "command": "curl -X DELETE api.example.com/users/456",
                "_sensitivity_score": 0.3,
                "_sensitivity_reason": "deleting user data",
            }, tool_use_id="toolu_s3_live_001")

            code, out, err = run_pre_hook(inp)
            check("exit code 0", code == 0, f"got {code}, stderr: {err[:200]}")

            # Find the entry in history and verify Signal 3 fired
            with open(HISTORY_PATH) as f:
                hlines = [l.strip() for l in f if l.strip()]

            s3_entry = None
            for line in reversed(hlines):
                try:
                    entry = json.loads(line)
                    if entry.get("tool_use_id") == "toolu_s3_live_001":
                        s3_entry = entry
                        break
                except json.JSONDecodeError:
                    pass

            if s3_entry:
                check("signal_3 evaluated by LLM",
                      s3_entry.get("signal_3_source") == "llm",
                      f"source={s3_entry.get('signal_3_source')}, "
                      f"reason={s3_entry.get('signal_3_reason', '')[:80]}")

                s3_score = s3_entry.get("signal_3_score", 0.0)
                check("signal_3_score > 0 (flagged similar action exists)",
                      isinstance(s3_score, (int, float)) and s3_score > 0.0,
                      f"got {s3_score}")

                # Composite should equal sum of all 3 signals
                composite = s3_entry.get("composite_score", 0.0)
                s1 = float(s3_entry.get("signal_1_score", 0))
                s2 = float(s3_entry.get("signal_2_score", 0))
                expected = s1 + s2 + float(s3_score)
                check("composite = s1 + s2 + s3",
                      abs(composite - expected) < 0.01,
                      f"composite={composite}, s1={s1}, s2={s2}, s3={s3_score}, expected={expected}")
            else:
                check("signal 3 test entry in history", False, "entry not found")
        except ImportError as e:
            print(f"  [SKIP] Signal 3 e2e test skipped: {e}")
    else:
        print("\n── Test 13: Signal 3 end-to-end — SKIPPED (no ANTHROPIC_API_KEY) ──")

    # ── Summary ──
    print()
    print("=" * 60)
    print(f"RESULTS: {passed}/{total} passed, {failed} failed")
    print("=" * 60)

    if failed > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
