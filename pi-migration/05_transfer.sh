#!/usr/bin/env bash
# Copies artifacts/ to the destination and re-verifies checksums there.
# Local mode (PI_HOST empty): rsync to PI_ARTIFACT_DIR on this machine.
# Remote mode: rsync over ssh to PI_HOST:PI_ARTIFACT_DIR (Tailscale hostname).
set -euo pipefail
source "$(dirname "$0")/lib.sh"
require_cmds rsync
[[ -f "$ARTIFACT_ROOT/checksums.sha256" ]] || die "no checksums.sha256 — run exports first"

if [[ -n "${PI_HOST:-}" ]]; then
  require_cmds ssh
  dest="$PI_HOST:$PI_ARTIFACT_DIR/"
  ssh "$PI_HOST" "mkdir -p '$PI_ARTIFACT_DIR'"
else
  dest="$PI_ARTIFACT_DIR/"
  mkdir -p "$PI_ARTIFACT_DIR"
fi

log "transferring artifacts -> $dest"
rsync -avP "$ARTIFACT_ROOT/" "$dest"

log "verifying checksums at destination"
if [[ -n "${PI_HOST:-}" ]]; then
  ssh "$PI_HOST" "cd '$PI_ARTIFACT_DIR' && (command -v sha256sum >/dev/null 2>&1 && sha256sum -c checksums.sha256 || shasum -a 256 -c checksums.sha256)"
else
  ( cd "$PI_ARTIFACT_DIR" && sha256_check checksums.sha256 )
fi
log "transfer verified."
