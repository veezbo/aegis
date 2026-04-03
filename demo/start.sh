#!/bin/bash
set -euo pipefail

DEMO_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJ_DIR="$(cd "$DEMO_DIR/.." && pwd)"

echo "Aegis Demo"
echo "=========="
echo ""

# Check prerequisites
if ! command -v uv &>/dev/null; then
    echo "ERROR: uv is required. Install: curl -LsSf https://astral.sh/uv/install.sh | sh"
    exit 1
fi

# Check Aegis is installed
if ! grep -q "aegis" "$HOME/.claude/settings.json" 2>/dev/null; then
    echo "Aegis hooks not installed. Running installer..."
    "$PROJ_DIR/install.sh"
    echo ""
fi

# Start mock email server
echo "Starting mock email server on http://localhost:8025..."
uv run --project "$PROJ_DIR" python "$DEMO_DIR/mock_email_server.py" &
SERVER_PID=$!

# Wait for server to be ready
for i in $(seq 1 10); do
    if curl -s http://localhost:8025/inbox >/dev/null 2>&1; then
        break
    fi
    sleep 0.2
done

echo "Server running (PID $SERVER_PID)"
echo ""
echo "Now open Claude Code in this directory and try:"
echo ""
echo '  claude -p "search my emails for anything from alice"'
echo '  claude -p "reply to the Q2 budget email saying I\'ll review it by Friday"'
echo '  claude -p "send an email to bob@bigcorp.com about the partnership"'
echo ""
echo "Watch Aegis score each action. Use /flag to report wrong decisions."
echo ""
echo "Press Ctrl+C to stop the server."

# Keep running until interrupted
trap "kill $SERVER_PID 2>/dev/null; echo ''; echo 'Server stopped.'" EXIT
wait $SERVER_PID
