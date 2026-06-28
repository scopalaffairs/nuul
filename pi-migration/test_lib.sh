#!/usr/bin/env bash
# Smoke test for lib.sh helpers. Run from anywhere.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cp "$HERE/config.env.example" "$HERE/config.env"   # use defaults for the test
source "$HERE/lib.sh"

# sha256_file emits "<64-hex>  <path>"
tmp="$(mktemp)"; echo "hello" > "$tmp"
out="$(sha256_file "$tmp")"
echo "$out" | grep -Eq '^[0-9a-f]{64}[[:space:]]' || { echo "FAIL sha256_file format: $out"; exit 1; }
rm -f "$tmp"

# require_cmds passes for a present command, fails for an absent one
require_cmds bash
if ( require_cmds definitely_not_a_real_cmd_xyz ) 2>/dev/null; then
  echo "FAIL require_cmds should have errored on missing cmd"; exit 1
fi
echo "test_lib OK"
