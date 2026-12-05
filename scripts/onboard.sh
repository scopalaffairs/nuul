#!/usr/bin/env bash
# First-run setup: OpenAI key, start services, backfill embeddings, build edges,
# print the agent-sync setup. Safe to re-run; every step is idempotent.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

SYNC_HOST=""
API_KEY=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --sync-host) SYNC_HOST="$2"; shift 2 ;;
    --api-key) API_KEY="$2"; shift 2 ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
done

compose() { docker compose "$@" 2>/dev/null || docker-compose "$@"; }

# --- 1. OpenAI key ------------------------------------------------------------
if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env from .env.example"
fi

if grep -q '^OPENAI_API_KEY=sk-\.\.\.$' .env || ! grep -q '^OPENAI_API_KEY=' .env; then
  if [[ -z "$API_KEY" ]]; then
    read -rsp "OpenAI API key (sk-...): " API_KEY
    echo
  fi
  [[ -z "$API_KEY" ]] && { echo "No key given, aborting." >&2; exit 1; }
  if grep -q '^OPENAI_API_KEY=' .env; then
    sed -i.bak "s|^OPENAI_API_KEY=.*|OPENAI_API_KEY=${API_KEY}|" .env && rm .env.bak
  else
    echo "OPENAI_API_KEY=${API_KEY}" >> .env
  fi
  echo "OpenAI key set in .env"
else
  echo "OpenAI key already set in .env"
fi

# --- 2. Start services ---------------------------------------------------------
echo "Starting services..."
compose up -d

echo -n "Waiting for API"
for _ in $(seq 1 30); do
  if curl -sf http://localhost:8000/health >/dev/null 2>&1; then
    echo " — up."
    break
  fi
  echo -n "."
  sleep 2
done
curl -sf http://localhost:8000/health >/dev/null || { echo; echo "API never became healthy, check 'docker compose logs api'." >&2; exit 1; }

# --- 3. Embeddings backfill -----------------------------------------------------
echo "Backfilling embeddings for any unembedded messages..."
compose exec -T api python scripts/embed_all_messages.py

# --- 4. Knowledge-graph edges ----------------------------------------------------
echo "Building knowledge-graph edges..."
compose exec -T api python apps/kb_edge_builder.py

# --- 5. Agent sync (optional, runs on THIS machine, not in the container) --------
cat <<'EOF'

Done: key set, services up, embeddings backed up, edges built.

Optional next step — sync local AI coding-agent transcripts (Claude Code, Codex,
Cowork) from this machine into nuul, every 15 minutes:
EOF

if [[ -n "$SYNC_HOST" ]]; then
  cat <<EOF
  Test run (reads local transcripts, sends nothing):
    python3 -m api.scripts.nuul_sync.client --state ~/.nuul_sync --host ${SYNC_HOST} --dry-run

  Once that looks right, drop the leading 'api.' guard in PYTHONPATH and schedule it
  every 15 min (macOS launchd shown; on Linux use a systemd user timer or cron with
  the same --state/--host arguments and interval):

    cat > ~/Library/LaunchAgents/com.nuul.sync.plist <<PLIST
    <?xml version="1.0" encoding="UTF-8"?>
    <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
    <plist version="1.0"><dict>
      <key>Label</key><string>com.nuul.sync</string>
      <key>ProgramArguments</key>
      <array>
        <string>python3</string><string>-m</string><string>scripts.nuul_sync.client</string>
        <string>--state</string><string>$HOME/.nuul_sync</string>
        <string>--host</string><string>${SYNC_HOST}</string>
      </array>
      <key>WorkingDirectory</key><string>$(pwd)/api</string>
      <key>RunAtLoad</key><true/>
      <key>StartInterval</key><integer>900</integer>
    </dict></plist>
    PLIST
    launchctl load ~/Library/LaunchAgents/com.nuul.sync.plist

  This needs: an SSH key already authorized for '${SYNC_HOST}', and that host running
  nuul's 'api' container reachable via 'docker exec' over that SSH session.
EOF
else
  cat <<'EOF'
  Re-run this script with --sync-host <your-ssh-host> to print the exact commands,
  e.g.: scripts/onboard.sh --sync-host myserver
EOF
fi
