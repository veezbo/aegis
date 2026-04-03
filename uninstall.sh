#!/bin/bash
set -euo pipefail

# Aegis uninstaller
# Removes Aegis hooks from ~/.claude/settings.json

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SETTINGS_FILE="$HOME/.claude/settings.json"

echo "Aegis Uninstaller"
echo "======================"
echo ""

if [ ! -f "$SETTINGS_FILE" ]; then
    echo "No settings file found at $SETTINGS_FILE — nothing to remove."
    exit 0
fi

# Check if Aegis hooks are present
if ! grep -q "aegis" "$SETTINGS_FILE" 2>/dev/null; then
    echo "No Aegis hooks found in $SETTINGS_FILE — nothing to remove."
    exit 0
fi

# Use python to safely remove Aegis hooks from the JSON
python3 -c "
import json, sys

with open('$SETTINGS_FILE') as f:
    settings = json.load(f)

hooks = settings.get('hooks', {})
changed = False

for event in ['PreToolUse', 'PostToolUse']:
    if event not in hooks:
        continue
    original = hooks[event]
    filtered = []
    for matcher_block in original:
        hook_list = matcher_block.get('hooks', [])
        cleaned = [h for h in hook_list if 'aegis' not in h.get('command', '').lower()]
        if cleaned:
            matcher_block['hooks'] = cleaned
            filtered.append(matcher_block)
        elif cleaned != hook_list:
            changed = True
            # Drop the entire matcher block if no hooks remain
            continue
        else:
            filtered.append(matcher_block)
    if filtered != original:
        changed = True
    if filtered:
        hooks[event] = filtered
    else:
        del hooks[event]

if not hooks:
    del settings['hooks']

if not changed:
    print('No Aegis hooks found to remove.')
    sys.exit(0)

with open('$SETTINGS_FILE', 'w') as f:
    json.dump(settings, f, indent=2)
    f.write('\n')

print('Removed Aegis hooks from $SETTINGS_FILE')
"

# Remove /flag skill
if [ -d "$HOME/.claude/skills/flag" ]; then
    rm -rf "$HOME/.claude/skills/flag"
    echo "Removed /flag skill from ~/.claude/skills/flag/"
fi

echo ""
echo "Hooks removed. Optional cleanup:"
echo "  rm ~/.claude/aegis-history.jsonl   # decision history"
echo "  rm ~/.claude/aegis-embeddings.db    # embedding index"
echo "  rm ~/.claude/aegis.toml             # user config override (if created)"
echo ""
echo "Done."
