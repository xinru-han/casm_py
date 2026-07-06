#!/bin/bash
# Auto-commit and push changes to GitHub
# Usage: ./auto_push.sh "commit message" or ./auto_push.sh (auto-generates message)

set -e

# Get current date and time
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')

# Default commit message
if [ -z "$1" ]; then
    MSG="Auto-update: $TIMESTAMP"
else
    MSG="$1"
fi

echo "[$(date '+%H:%M:%S')] Checking for changes..."
if ! git diff --quiet; then
    echo "[$(date '+%H:%M:%S')] Changes detected. Committing and pushing..."
    git add -A
    git commit -m "$MSG"
    git push origin main
    echo "[$(date '+%H:%M:%S')] ✓ Changes pushed to GitHub"
elif ! git diff --cached --quiet; then
    echo "[$(date '+%H:%M:%S')] Staged changes detected. Pushing..."
    git commit -m "$MSG"
    git push origin main
    echo "[$(date '+%H:%M:%S')] ✓ Changes pushed to GitHub"
else
    echo "[$(date '+%H:%M:%S')] No changes to commit."
fi
