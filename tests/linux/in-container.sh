#!/bin/bash
# Inside one fresh system (tests/linux/fresh-systems.sh), as a person with no sudo: install Friday for Linux from
# /tmp/friday.tar.gz, start it, and ask it what a person would. Says OK or FAIL for each.
set -uo pipefail
mkdir -p "$HOME" && cd "$HOME" || exit 1
fail() { echo "FAIL $*"; exit 1; }
ok() { echo "OK $*"; }

tar -xzf /tmp/friday.tar.gz || fail "unpacking the download"
DIR="$(ls -d "$HOME"/friday-*/ | head -1)"
FRIDAY_NO_SYSTEMD=1 "$DIR/setup.sh" --no-open || fail "setup.sh"
ROOT="$HOME/.local/share/friday-app"
PY="$ROOT/current/friday/python/bin/python3.12"
ok "installed $(cat "$ROOT/current/VERSION") with $(getconf GNU_LIBC_VERSION)"

# every library the bundle loads is on this system or in the bundle
missing="$(find "$ROOT/current/friday" -name '*.so*' -type f | while read -r f; do
  ldd "$f" 2>&1 | grep -q 'not found' && echo "$f: $(ldd "$f" 2>&1 | grep 'not found' | sed 's/(required by.*//' | sort -u | tr '\n' ' ')"
done)"
[ -z "$missing" ] || fail "libraries missing: $missing"
ok "every library found, at the C library this system has"
"$PY" -P -c "import numpy, scipy, numba, llvmlite, ortools.linear_solver.pywraplp, cryptography.hazmat.bindings._rust, pydantic_core, rapidfuzz" \
  || fail "a package Friday needs didn't load"
ok "Friday's packages load"

ask() { "$PY" "$ROOT/current/ask.py" "$@"; }
# files of a person's own named like Python's, where systemd starts Friday (23 Dec, the audit: they were run instead);
# and their own Python settings, which a login hands to every service of theirs (the second audit)
for name in random calendar; do echo 'raise SystemExit("a file of yours was run in place of Python'"'"'s")' > "$HOME/$name.py"; done
first() {  # starts Friday as systemd would; prints the seconds until it answers
  (cd "$HOME" && PYTHONPATH="$HOME" PYTHONHOME=/nowhere exec "$ROOT/start.sh") >>"$HOME/server.log" 2>&1 &
  echo $! > "$HOME/server.pid"
  local start=$SECONDS
  for _ in $(seq 1 480); do [ -n "$(ask status 8765)" ] && { echo $((SECONDS - start)); return 0; }; sleep 0.5; done
  return 1
}
took="$(first)" || { tail -30 "$HOME/server.log"; fail "Friday didn't answer in 4 minutes"; }
ok "answered in ${took}s"

"$PY" -P - <<'PY' || fail "what a person asks"
import json, time, urllib.request
base = "http://127.0.0.1:8765"
def q(path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=60) as answer:
        raw = answer.read()
        return json.loads(raw) if answer.headers.get_content_type() == "application/json" else raw.decode()
status = q("/api/q/status")
assert status["host"] == "linux", status.get("host")
page = q("/")
assert "<div id=\"root\"" in page or "id=root" in page, page[:200]
# what Setup asks first, as a person answers it: their time zone and their sleep (a fresh Friday plans once it has both)
q("/api/c/settings_set", {"key": "time", "value": {**q("/api/q/settings")["time"], "timezone": "America/New_York"}})
night = {"bedtime": "23:30", "wake": "07:30", "margin_min": 60}
q("/api/c/settings_set", {"key": "sleep", "value": {d: night for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}})
assert q("/api/q/status")["ready"], "Friday isn't ready after its time zone and sleep"
added = q("/api/c/add", {"text": "Read chapter 4 2h due in 3 days"})["result"]
start = time.time()
while True:
    s = q("/api/q/status")
    if s["plan_generation"] is not None and s["plan_generation"] >= s["generation"]:
        break
    assert time.time() - start < 300, "no plan in 5 minutes"
    time.sleep(0.5)
plan = q("/api/q/plan")
mine = [b for b in plan["blocks"] if b["item_id"] == added["item"]["id"]]
assert mine, "the to-do wasn't planned"
print(f"OK planned the to-do in {time.time() - start:.0f}s: {len(mine)} sitting(s)")
updates = q("/api/q/update_status")
assert updates["checks"] and updates["have"], updates
print(f"OK looks for updates as {updates['have']}, offline: {updates['message'] or 'nothing said'}")
PY

kill "$(cat "$HOME/server.pid")" 2>/dev/null
for _ in $(seq 1 60); do [ -z "$(ask status 8765)" ] && break; sleep 0.5; done
again="$(first)" || fail "Friday didn't answer when started again"
ok "started again in ${again}s"
for _ in $(seq 1 20); do [ -e "$ROOT/trying" ] || break; sleep 0.5; done  # it hears itself answer, a moment after we do
[ ! -e "$ROOT/trying" ] || fail "start.sh's trying mark is still there after Friday answered"
compiled="$(find "$HOME/.cache/friday/planner" -name '*.nbi' 2>/dev/null | wc -l)"
[ "$compiled" -gt 0 ] || fail "the planner compiled in the build wasn't used (nothing in ~/.cache/friday/planner)"
ok "planner from the build: $compiled compiled indexes in ~/.cache/friday/planner"
kill "$(cat "$HOME/server.pid")" 2>/dev/null
exit 0
