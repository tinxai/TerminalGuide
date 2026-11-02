#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
exec "$ROOT/test-native-apps-mcp-evidence.sh" "quicktime-player"
