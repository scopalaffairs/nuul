#!/usr/bin/env bash
# Compares the TARGET against artifacts/manifest.json. Exit 0 iff everything matches.
# Override the manifest path via env: MANIFEST=/path/to/x.json bash 08_verify.sh
set -uo pipefail
source "$(dirname "$0")/lib.sh"
require_cmds docker curl jq
[[ -f "$MANIFEST" ]] || die "manifest not found: $MANIFEST"
fail=0
printf '%-6s %-40s %-10s %-10s %s\n' "STORE" "ITEM" "EXPECTED" "ACTUAL" "RESULT"

# --- Postgres: every table count ---
for t in $(jq -r '.postgres.tables | keys[]' "$MANIFEST"); do
  exp=$(jq -r --arg t "$t" '.postgres.tables[$t]' "$MANIFEST")
  act=$(tgt_psql "SELECT COUNT(*) FROM \"$t\";" 2>/dev/null || echo MISSING)
  if [[ "$act" == "$exp" ]]; then res=OK; else res=FAIL; fail=1; fi
  printf '%-6s %-40s %-10s %-10s %s\n' "PG" "$t" "$exp" "$act" "$res"
done

# --- pgvector version floor (>= 0.8.0) ---
floor="0.8.0"
vec=$(tgt_psql "SELECT extversion FROM pg_extension WHERE extname='vector';" 2>/dev/null || echo none)
if [[ "$vec" != "none" && "$(printf '%s\n%s\n' "$floor" "$vec" | sort -V | head -1)" == "$floor" ]]; then res=OK; else res=FAIL; fail=1; fi
printf '%-6s %-40s %-10s %-10s %s\n' "PG" "pgvector>=${floor}" "$floor" "$vec" "$res"

# --- Qdrant: per-collection points + dim ---
for c in $(jq -r '.qdrant.collections | keys[]' "$MANIFEST"); do
  exp_pts=$(jq -r --arg c "$c" '.qdrant.collections[$c].points' "$MANIFEST")
  exp_dim=$(jq -r --arg c "$c" '.qdrant.collections[$c].dim'    "$MANIFEST")
  info=$(curl -fsS "$TGT_QDRANT_URL/collections/$c" 2>/dev/null || echo '{}')
  act_pts=$(jq -r '.result.points_count // "MISSING"'           <<<"$info")
  act_dim=$(jq -r '.result.config.params.vectors.size // "MISSING"' <<<"$info")
  if [[ "$act_pts" == "$exp_pts" ]]; then res=OK; else res=FAIL; fail=1; fi
  printf '%-6s %-40s %-10s %-10s %s\n' "QDR" "$c points" "$exp_pts" "$act_pts" "$res"
  if [[ "$act_dim" == "$exp_dim" ]]; then res=OK; else res=FAIL; fail=1; fi
  printf '%-6s %-40s %-10s %-10s %s\n' "QDR" "$c dim" "$exp_dim" "$act_dim" "$res"
done

if [[ "$fail" -eq 0 ]]; then log "VERIFY: ALL GREEN"; else log "VERIFY: MISMATCHES FOUND — DO NOT CUT OVER"; fi
exit "$fail"
