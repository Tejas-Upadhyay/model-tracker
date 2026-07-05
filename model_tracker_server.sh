#!/usr/bin/env bash
set -euo pipefail

# === CONFIG ===
# Change these for your SSH server
TO_EMAIL="you@example.com"
FROM_EMAIL="model-tracker@$(hostname)"
PYTHON=python3
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$SCRIPT_DIR/model_tracker.py"
STATE_FILE="$SCRIPT_DIR/.model_tracker_state.json"

# === CHECK FEEDS ===
if [ ! -f "$SCRIPT" ]; then
    echo "Script not found: $SCRIPT"
    exit 1
fi

# Run tracker - it outputs "X new, Y total tracked" on last line
OUTPUT=$($PYTHON "$SCRIPT" 2>&1)
echo "$OUTPUT"

# Parse the "Done!" line
NEW_COUNT=$(echo "$OUTPUT" | grep "^Done!" | grep -oP '\d+(?= new)' || echo "0")
TOTAL_COUNT=$(echo "$OUTPUT" | grep "^Done!" | grep -oP '\d+(?= total)' || echo "0")

if [ "$NEW_COUNT" -gt 0 ]; then
    # Build email body
    SUBJ="[Model Tracker] $NEW_COUNT new model release(s) ($TOTAL_COUNT total tracked)"
    BODY="New AI model releases detected on $(date '+%Y-%m-%d %H:%M UTC').

$NEW_COUNT new entries — $TOTAL_COUNT total tracked.

See the tracker note for details:
https://raw.githubusercontent.com/alan-turing-institute/ai-rss-feeds/main/feeds/

Tracked feeds:
- Hugging Face
- OpenAI
- Google AI
- Meta AI
- Mistral AI
- Anthropic
- Anthropic Research
- DeepMind

---"
    echo "$BODY" | mail -s "$SUBJ" -r "$FROM_EMAIL" "$TO_EMAIL"
    echo "Email sent to $TO_EMAIL"
else
    echo "No new entries. No email sent."
fi
