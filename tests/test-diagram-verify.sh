#!/usr/bin/env bash
# Structural verify pass (oracle) for source-linked diagrams.
# Checks that authored edges are backed by the cited source, that --strict fails
# the build, and that a planted bogus cross-file edge is caught.
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

PYTHON=${PYTHON:-python3}
MANIFEST="examples/diagram-connection/workspace.json"
SCRIPTS="skills/pageguide/scripts"
CLI="$SCRIPTS/pageguide.py"

if ! "$PYTHON" -c 'import sys; raise SystemExit(sys.version_info < (3,9))'; then
  echo "Python 3.9+ is required." >&2
  exit 2
fi

echo "==> 1. Baseline verify (warnings only, exit 0)"
OUT=$("$PYTHON" "$CLI" workspace "$MANIFEST" --verify --json)
"$PYTHON" - "$OUT" <<'PY'
import json, sys
d = json.loads(sys.argv[1])
s = d["summary"]
assert s["components"] == 16, s
assert s["edges"] == 21, s
assert s["cross_file_edges"] + s["intra_file_edges"] == 21, s
assert s["errors"] == 0, s
assert s["warnings"] >= 1, s
assert any(f["code"] == "edge-unsupported" for f in d["findings"]), "expected soundness findings"
print(f"   OK: {s['components']} components, {s['cross_file_edges']} cross-file edges, "
      f"{s['warnings']} warnings, {s['errors']} errors")
PY

echo "==> 2. --strict promotes unsupported edges to errors (exit 1)"
set +e
"$PYTHON" "$CLI" workspace "$MANIFEST" --verify --strict >/dev/null 2>&1
CODE=$?
set -e
[ "$CODE" -eq 1 ] || { echo "   FAIL: expected exit 1 under --strict, got $CODE" >&2; exit 1; }
echo "   OK: --strict exits 1"

echo "==> 3. A planted bogus cross-file edge is caught"
# Write the temp manifest beside the real one so relative source paths resolve.
BOGUS_MANIFEST="examples/diagram-connection/.verify-bogus.json"
trap 'rm -f "$BOGUS_MANIFEST"' EXIT
"$PYTHON" - "$MANIFEST" "$BOGUS_MANIFEST" <<'PY'
import json, sys
m = json.load(open(sys.argv[1]))
# ingestion's collector -> serving's generator: ingestion.py has no reference to serving.
m["edges"].append({"from": "collector", "to": "generator", "label": "bogus link"})
json.dump(m, open(sys.argv[2], "w"))
PY
BOGUS=$("$PYTHON" "$CLI" workspace "$BOGUS_MANIFEST" --verify --json)
"$PYTHON" - "$BOGUS" <<'PY'
import json, sys
d = json.loads(sys.argv[1])
hit = [f for f in d["findings"]
       if f["code"] == "edge-unsupported" and f.get("from") == "collector" and f.get("to") == "generator"]
assert hit, "verify did not catch the planted bogus edge"
print("   OK: caught planted edge -> " + hit[0]["message"])
PY

echo
echo "Verify-pass checks passed."
