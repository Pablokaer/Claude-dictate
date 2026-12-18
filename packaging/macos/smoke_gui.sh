#!/bin/bash
# Start the packaged app as a user would (menu-bar icon + Settings window), check that it keeps
# running and logs no errors, take a screenshot, then quit it the way the installer would.
set -uo pipefail
cd "$(dirname "$0")/../.."
APP_BIN="dist/macos/Claude Dictate.app/Contents/MacOS/Claude Dictate"
OUT=${1:-dist/smoke}
mkdir -p "$OUT"

export CLAUDE_DICTATE_HOME
CLAUDE_DICTATE_HOME=$(mktemp -d)
echo '{"whisper_model": "tiny"}' > "$CLAUDE_DICTATE_HOME/config.json"   # small download on CI
LOG="$CLAUDE_DICTATE_HOME/claude_dictate.log"

"$APP_BIN" &
PID=$!
sleep 30
screencapture -x "$OUT/settings.png" 2>/dev/null || echo "(no screenshot)"
alive=0
kill -0 "$PID" 2>/dev/null && alive=1
"$APP_BIN" --quit || true
for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$PID" 2>/dev/null || break; sleep 1; done
quit_ok=1
if kill -0 "$PID" 2>/dev/null; then quit_ok=0; kill -9 "$PID"; fi

cp "$LOG" "$OUT/claude_dictate.log" 2>/dev/null || true
echo "----- log"
cat "$LOG" 2>/dev/null
echo "-----"
fail=0
[ "$alive" = 1 ] || { echo "FAIL: the app exited within 30 s"; fail=1; }
[ "$quit_ok" = 1 ] || { echo "FAIL: --quit did not close the app"; fail=1; }
grep -q "Claude Dictate .* started" "$LOG" || { echo "FAIL: no start line in the log"; fail=1; }
if grep -E "CRITICAL|Unhandled error|Traceback" "$LOG"; then echo "FAIL: errors in the log"; fail=1; fi
grep -q "Whisper\|model" "$LOG" && echo "Model loading was logged."
[ "$fail" = 0 ] && echo "GUI smoke test passed."
exit "$fail"
