#!/bin/bash
set -euo pipefail

# Aegis installer
# Registers two hooks in ~/.claude/settings.json:
#   1. PreToolUse command hook  — all three signals (agent + skill + retrieval-augmented LLM)
#   2. PostToolUse command hook — feedback context for borderline/prompted actions

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SETTINGS_FILE="$HOME/.claude/settings.json"

echo "Aegis Installer"
echo "===================="
echo ""

# Check uv
if ! command -v uv &>/dev/null; then
    echo "ERROR: uv is required but not found."
    echo "Install it: curl -LsSf https://astral.sh/uv/install.sh | sh"
    exit 1
fi

# Load .env if present (for ANTHROPIC_API_KEY)
if [ -f "$SCRIPT_DIR/.env" ]; then
    set -a
    source "$SCRIPT_DIR/.env"
    set +a
fi

echo "Found uv $(uv --version)"

# Install dependencies
echo "Installing dependencies..."
(cd "$SCRIPT_DIR" && uv sync)
echo ""

# Create settings directory if needed
mkdir -p "$HOME/.claude"

# Build hook commands (uv run uses the project's venv automatically)
PRE_HOOK_CMD="uv run --project $SCRIPT_DIR python $SCRIPT_DIR/hooks/pre_tool_use.py"
POST_HOOK_CMD="uv run --project $SCRIPT_DIR python $SCRIPT_DIR/hooks/post_tool_use.py"

# Check if settings file exists
if [ ! -f "$SETTINGS_FILE" ]; then
    echo "Creating $SETTINGS_FILE..."
    cat > "$SETTINGS_FILE" << SETTINGSEOF
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "",
        "hooks": [
          {
            "type": "command",
            "command": "$PRE_HOOK_CMD",
            "timeout": 15,
            "statusMessage": "Aegis: evaluating sensitivity..."
          }
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "",
        "hooks": [
          {
            "type": "command",
            "command": "$POST_HOOK_CMD",
            "timeout": 10
          }
        ]
      }
    ]
  }
}
SETTINGSEOF
    echo "Created settings with Aegis hooks."
else
    echo "Merging Aegis hooks into existing $SETTINGS_FILE..."
    python3 -c "
import json, sys

with open('$SETTINGS_FILE') as f:
    settings = json.load(f)

pre_hook = {
    'type': 'command',
    'command': '$PRE_HOOK_CMD',
    'timeout': 15,
    'statusMessage': 'Aegis: evaluating sensitivity...'
}
post_hook = {
    'type': 'command',
    'command': '$POST_HOOK_CMD',
    'timeout': 10
}

hooks = settings.setdefault('hooks', {})

# Remove any existing Aegis hooks (match on script path or 'aegis'), then add fresh
for event, hook_def in [('PreToolUse', pre_hook), ('PostToolUse', post_hook)]:
    matchers = hooks.setdefault(event, [])
    cleaned = []
    removed = 0
    for m in matchers:
        hook_list = m.get('hooks', [])
        non_aegis = [h for h in hook_list
                     if '$SCRIPT_DIR' not in h.get('command', '')
                     and 'aegis' not in h.get('command', '').lower()]
        if len(non_aegis) < len(hook_list):
            removed += 1
            if non_aegis:
                m['hooks'] = non_aegis
                cleaned.append(m)
        else:
            cleaned.append(m)
    if removed:
        print(f'  {event}: replaced existing Aegis hook')
    else:
        print(f'  {event}: added Aegis hook')
    cleaned.append({'matcher': '', 'hooks': [hook_def]})
    hooks[event] = cleaned

with open('$SETTINGS_FILE', 'w') as f:
    json.dump(settings, f, indent=2)
    f.write('\n')
"
    echo "Done merging hooks."
fi

# Install /flag skill to ~/.claude/skills/
mkdir -p "$HOME/.claude/skills/flag"
sed "s|__AEGIS_DIR__|$SCRIPT_DIR|g" "$SCRIPT_DIR/skills/flag/SKILL.md" > "$HOME/.claude/skills/flag/SKILL.md"
echo "/flag skill: installed to ~/.claude/skills/flag/"
echo ""

# Write user config with API key if available
AEGIS_TOML="$HOME/.claude/aegis.toml"
if [ -n "${ANTHROPIC_API_KEY:-}" ]; then
    if [ -f "$AEGIS_TOML" ]; then
        if grep -q 'api_key' "$AEGIS_TOML"; then
            echo "Signal 3: $AEGIS_TOML already has api_key, skipping."
        else
            # Append api_key to existing [signal3] section, or add the section
            python3 -c "
import sys
content = open('$AEGIS_TOML').read()
if '[signal3]' in content:
    content = content.replace('[signal3]', '[signal3]\nenabled = true\napi_key = \"$ANTHROPIC_API_KEY\"', 1)
else:
    content += '\n[signal3]\nenabled = true\napi_key = \"$ANTHROPIC_API_KEY\"\n'
open('$AEGIS_TOML', 'w').write(content)
"
            echo "Signal 3: wrote ANTHROPIC_API_KEY to $AEGIS_TOML"
        fi
    else
        cat > "$AEGIS_TOML" << TOMLEOF
[signal3]
enabled = true
api_key = "$ANTHROPIC_API_KEY"
TOMLEOF
        echo "Signal 3: created $AEGIS_TOML with ANTHROPIC_API_KEY"
    fi
    echo "  The embedding model (~30MB) downloads on first use."
else
    echo "Signal 3 (retrieval-augmented LLM assessment):"
    echo "  No ANTHROPIC_API_KEY found in environment."
    echo "  To enable Signal 3, re-run install.sh with the key exported, or add it to"
    echo "  $AEGIS_TOML under [signal3]: api_key = \"sk-ant-...\""
    echo ""
    echo "  Without it, Signal 3 returns 0.0 (Signals 1+2 still work)."
fi
echo ""
echo "Settings scope warning:"
echo "  Aegis hooks are installed to ~/.claude/settings.json (user scope)."
echo "  If a higher-precedence scope (managed or project settings) sets"
echo "  'disableAllHooks' or 'allowManagedHooksOnly', these hooks will be"
echo "  silently ignored. Check /permissions if hooks don't seem to be running."
echo ""
echo "Done."
