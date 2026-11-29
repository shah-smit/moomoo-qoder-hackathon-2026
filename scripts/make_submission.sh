#!/usr/bin/env bash
# Builds a clean submission zip from this folder: code, agent prompts, configs, docs, tests and the final
# evidence bundle. Leaves out every secret file and refuses to finish if a token pattern is found anywhere.
# Usage (from the alpha-pulse folder):  bash scripts/make_submission.sh [export-folder]
set -euo pipefail
cd "$(dirname "$0")/.."
FINAL="${1:-export/2026-11-28-final}"
OUT="$HOME/Desktop/alpha-pulse-submission.zip"
STAGE="$(mktemp -d)/alpha-pulse"
rm -f "$OUT"                     # Never leave an older zip behind if this run stops.

[ -f alpha_pulse/engine.py ] || { echo "STOP: alpha_pulse/ (the code) is missing from this folder."; exit 1; }
[ -f "$FINAL/manifest.json" ] || { echo "STOP: $FINAL/manifest.json not found. Run the final export first."; exit 1; }

mkdir -p "$STAGE"
# tar, not rsync: present on every Mac and Linux. Each --exclude matches that name at any depth.
tar -cf - \
  --exclude='.git' --exclude='.env' --exclude='.env.tunnel' --exclude='.env.local' \
  --exclude='data' --exclude='secrets' --exclude='export' --exclude='inbox' \
  --exclude='node_modules' --exclude='.sessions.json' --exclude='__pycache__' --exclude='*.pyc' \
  --exclude='.pytest_cache' --exclude='.DS_Store' --exclude='agent_ids.json' --exclude='*.pem' --exclude='*.properties' \
  . | (cd "$STAGE" && tar -xf -)
mkdir -p "$STAGE/evidence"
cp -R "$FINAL" "$STAGE/evidence/final-export"
for f in export/backtest-*.json export/autopilot-*.log; do [ -f "$f" ] && cp "$f" "$STAGE/evidence/"; done

# Refuse to ship anything that looks like a credential.
PATTERNS='xox[abpr]-[0-9]{6,}-|xapp-1-[A-Z0-9]{8,}-|(^|[=": ])pt-[A-Za-z0-9_-]{24,}|BEGIN [A-Z ]*PRIVATE KEY|NGROK_AUTHTOKEN=[0-9A-Za-z_]{20,}|(AP_MCP_TOKEN|AP_ADMIN_TOKEN|QODER_PAT|SLACK_BOT_TOKEN|TELEGRAM_BOT_TOKEN)=[^R#[:space:]][^[:space:]]{15,}'
HITS=$(grep -rIE "$PATTERNS" "$STAGE" 2>/dev/null | grep -v 'REPLACE' | cut -d: -f1 | sort -u || true)
if [ -n "$HITS" ]; then
  echo "STOP: possible secrets in these files (nothing was zipped):"
  echo "$HITS" | sed "s#$STAGE/##"
  echo "Replace the values with placeholders such as REPLACE-ME, rotate the real tokens, then run this again."
  exit 1
fi

(cd "$(dirname "$STAGE")" && zip -qr "$OUT" alpha-pulse)
echo "Built $OUT ($(du -h "$OUT" | cut -f1)). Secret scan: clean."
echo "Ledger and file checksums for the evidence: evidence/final-export/manifest.json"