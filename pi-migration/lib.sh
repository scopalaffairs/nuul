#!/usr/bin/env bash
# Shared config + helpers for the Pi migration toolkit.
# Source at the top of every step script: source "$(dirname "$0")/lib.sh"
set -euo pipefail

LIB_HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ -f "$LIB_HERE/config.env" ]]; then
  # shellcheck disable=SC1091
  source "$LIB_HERE/config.env"
else
  echo "[FATAL] $LIB_HERE/config.env not found. Copy config.env.example -> config.env and edit." >&2
  exit 1
fi

ARTIFACT_ROOT="${ARTIFACT_ROOT:-$LIB_HERE/artifacts}"
QDRANT_DIR="$ARTIFACT_ROOT/qdrant"
# Honor a pre-set MANIFEST (e.g. 08_verify.sh's documented `MANIFEST=... bash 08_verify.sh`
# override) the same way ARTIFACT_ROOT is honored above.
MANIFEST="${MANIFEST:-$ARTIFACT_ROOT/manifest.json}"

log() { printf '[%s] %s\n' "$(date +%H:%M:%S 2>/dev/null || echo --:--:--)" "$*" >&2; }
die() { printf '[FATAL] %s\n' "$*" >&2; exit 1; }

require_cmds() {
  local c missing=()
  for c in "$@"; do command -v "$c" >/dev/null 2>&1 || missing+=("$c"); done
  [[ ${#missing[@]} -eq 0 ]] || die "missing required commands: ${missing[*]}"
}

# Portable sha256 (Linux: sha256sum, macOS: shasum -a 256)
sha256_file()  { if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1"; else shasum -a 256 "$1"; fi; }
sha256_check() { if command -v sha256sum >/dev/null 2>&1; then sha256sum -c "$1"; else shasum -a 256 -c "$1"; fi; }

reset_checksums() { mkdir -p "$ARTIFACT_ROOT"; : > "$ARTIFACT_ROOT/checksums.sha256"; }
record_checksum() { # $1 = path relative to ARTIFACT_ROOT
  local f="$ARTIFACT_ROOT/checksums.sha256" rel="$1"
  if [[ -f "$f" ]]; then
    grep -vF "  $rel" "$f" > "$f.tmp" || true
    mv "$f.tmp" "$f"
  fi
  ( cd "$ARTIFACT_ROOT" && sha256_file "$rel" ) >> "$f"
}

src_psql() { docker exec "$SRC_PG_CONTAINER" psql -U "$PGUSER" -d "$PGDATABASE" -tAc "$1"; }
tgt_psql() { docker exec "$TGT_PG_CONTAINER" psql -U "$PGUSER" -d "$PGDATABASE" -tAc "$1"; }

mkdir -p "$ARTIFACT_ROOT" "$QDRANT_DIR"
