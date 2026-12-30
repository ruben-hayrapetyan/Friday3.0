#!/bin/bash
# Fetches Python for the browser, which Friday in a page runs on: Pyodide 314.0.8, and numpy, pydantic and dates for it,
# from the Pyodide project's own address, into web/pyodide (not in git); and scipy, which shares work out over the days
# when a whole plan is made (engine/linear.py) and which a page asks for only then. Each is held against the sum the
# release's own list gives; if any part isn't right, nothing is kept.
#
#   bash web/get-pyodide.sh
set -euo pipefail
cd "$(dirname "$0")"
BASE="${PYODIDE_BASE:-https://cdn.jsdelivr.net/pyodide/v314.0.8/full}"
OUT="${PYODIDE_OUT:-$PWD/pyodide}"
CORE=(pyodide-lock.json pyodide.mjs pyodide.asm.mjs pyodide.asm.wasm python_stdlib.zip)
PACKAGES=(numpy pydantic pydantic-core annotated-types typing-extensions typing-inspection python-dateutil tzdata six scipy)
WORK="$(mktemp -d)"
finish() {
  local code=$?
  rm -r "$WORK"
  [ "$code" = 0 ] || echo "Nothing was kept: a part couldn't be fetched, or isn't what the release says." >&2
}
trap finish EXIT
mkdir "$WORK/pyodide"
fetch() { curl -fsSL --retry 2 -o "$WORK/pyodide/$1" "$BASE/$1"; }
for file in "${CORE[@]}"; do echo "$file"; fetch "$file"; done
python3 -I - "$WORK/pyodide/pyodide-lock.json" "${PACKAGES[@]}" > "$WORK/wanted" <<'PY'
import json, sys
listed = json.load(open(sys.argv[1]))["packages"]
for name in sys.argv[2:]:
    print(listed[name]["sha256"], "", listed[name]["file_name"])
PY
while read -r _ file; do echo "$file"; fetch "$file"; done < "$WORK/wanted"
(cd "$WORK/pyodide" && shasum -a 256 -c "$WORK/wanted" >/dev/null)
mkdir -p "$OUT"
cp "$WORK/pyodide/"* "$OUT/"
echo "Python for the browser is in $OUT ($(du -sh "$OUT" | cut -f1 | tr -d ' '))."
