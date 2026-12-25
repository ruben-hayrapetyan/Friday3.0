#!/bin/bash
# Inside the systemd container (tests/linux/systemd.sh), as the person: Friday for Linux installed as their service,
# then updated, put back and taken off. Says OK or FAIL for each step.
set -uo pipefail
cd "$HOME" || exit 1
# files of a person's own named like Python's, where systemd starts Friday (23 Dec, the audit: they were run instead)
for name in random calendar; do echo 'raise SystemExit("a file of yours was run in place of Python'"'"'s")' > "$HOME/$name.py"; done
fail() {  # with what Settings → Updates says then: a look that never ended said nothing here (22 Dec)
  echo "FAIL $*"
  [ -d "$ROOT/current" ] && echo "     update_status: $(ask GET /api/q/update_status | cut -c1-600)"
  exit 1
}
ok() { echo "OK $*"; }
ROOT="$HOME/.local/share/friday-app"
FEED="$HOME/feed"
DATA="$HOME/.local/share/friday"
REAL="$(tar -tzf /tmp/friday.tar.gz | head -1 | cut -d/ -f1)"

# The same Friday under test numbers, each looking for updates in the feed served here: four numbers, as versions have
# been since 16 Dec (with three here, start.sh throwing every real update away went unseen until 22 Dec), ending in .0:
# those ending in .1 are offered only to someone the feed names as a test user.
make_version() {  # NUMBER [broken]
  rm -rf work && mkdir -p work "$FEED/test" && tar -xzf /tmp/friday.tar.gz -C work || return 1
  mv "work/$REAL" "work/friday-$1"
  echo "$1" > "work/friday-$1/VERSION"
  sed -i "s|^FRIDAY_APP_VERSION=.*|FRIDAY_APP_VERSION=$1|; s|^FRIDAY_UPDATE_FEED=.*|FRIDAY_UPDATE_FEED=http://127.0.0.1:9900/updates.json|" \
    "work/friday-$1/app.env"
  if [ "${2:-}" = broken ]; then  # it changes your data for itself, as a new version does, and gets no further
    cat > "work/friday-$1/run.sh" <<'EOF'
#!/bin/sh
echo "this version cannot start" >&2
cd "$(dirname "$0")" && friday/python/bin/python3.12 -P -c '
import os, sqlite3
conn = sqlite3.connect(os.path.expanduser("~/.local/share/friday/friday.db"))
conn.execute("UPDATE items SET title = title || ?", [" for the new version"])
conn.commit()'
exit 3
EOF
  fi
  tar -I 'gzip -1' -cf "$FEED/test/Friday-$1-linux-x86_64.tar.gz" -C work "friday-$1" && rm -rf work
}
PY() { "$ROOT/current/friday/python/bin/python3.12" -P "$@"; }
offer() {  # the feed offers these versions (newest first), each with its Linux download
  PY - "$FEED" "$@" <<'EOF'
import hashlib, json, sys
from pathlib import Path
feed, numbers = Path(sys.argv[1]), sys.argv[2:]
def entry(n):
    tar = feed / "test" / f"Friday-{n}-linux-x86_64.tar.gz"
    linux = {"url": f"http://127.0.0.1:9900/test/{tar.name}", "sha256": hashlib.sha256(tar.read_bytes()).hexdigest(),
             "bytes": tar.stat().st_size}
    return {"version": n, "released": "2026-12-06", "url": f"http://127.0.0.1:9900/downloads/Friday-{n}.dmg",
            "sha256": "0" * 64, "bytes": 1, "notes": {"summary": f"Friday {n}.", "new": [], "changed": [], "fixed": []},
            "linux": linux}
(feed / "updates.json").write_text(json.dumps({"current": numbers[0], "versions": [entry(n) for n in numbers]}))
EOF
}
ask() {  # METHOD PATH [JSON]: Friday's answer, as JSON
  PY - "$@" <<'EOF'
import json, sys, urllib.request
method, path = sys.argv[1], sys.argv[2]
body = sys.argv[3].encode() if len(sys.argv) > 3 else (b"{}" if method == "POST" else None)
req = urllib.request.Request(f"http://127.0.0.1:8765{path}", data=body, method=method,
                             headers={"Content-Type": "application/json"} if body else {})
try:
    with urllib.request.urlopen(req, timeout=60) as answer:
        print(answer.read().decode())
except urllib.error.HTTPError as refused:
    print(refused.read().decode())
except OSError:
    print("{}")
EOF
}
field() { PY -c "import json,sys; d=json.load(sys.stdin); print(eval(sys.argv[1], {'json': json}, {'d': d}))" "$1"; }
set_setting() {  # KEY JSON: one setting changed, the rest of its group as it was
  ask POST /api/c/settings_set "$(ask GET /api/q/settings | field "json.dumps({'key': '$1', 'value': {**d['$1'], **json.loads('$2')}})")"
}
until_() {  # SECONDS CONDITION...: waits until the condition holds
  local most=$1; shift
  for _ in $(seq 1 $((most * 2))); do "$@" && return 0; sleep 0.5; done
  return 1
}
have() { [ "$(ask GET /api/q/update_status | field "d.get('have')" 2>/dev/null)" = "$1" ]; }
offered() { [ "$(ask GET /api/q/update_status | field "[v['version'] for v in d.get('versions', [])]" 2>/dev/null)" = "$1" ]; }
state() { [ "$(ask GET /api/q/update_status | field "d.get('state')" 2>/dev/null)" = "$1" ]; }
looked() { ! state checking; }
look() {  # asked for while Friday is looking, a look isn't a second one: it had read the feed from before (24 Dec)
  until_ 60 looked && ask POST /api/c/update_check >/dev/null && until_ 60 looked
}
serve_feed() {  # with the unpacked download's Python, which stays whatever versions come and go
  (cd "$FEED" && nohup "$HOME/friday-9.0.0.0/friday/python/bin/python3.12" -m http.server 9900 --bind 127.0.0.1 \
    >"$HOME/feed.log" 2>&1 &)
}

echo "== versions 9.0.0.0 (installed), 9.0.1.0, 9.0.2.0 (doesn't start) and 9.0.3.0"
for n in 9.0.0.0 9.0.1.0; do make_version "$n" || fail "making $n"; done
make_version 9.0.2.0 broken || fail "making 9.0.2.0"
make_version 9.0.3.0 || fail "making 9.0.3.0"
ok "made"

tar -xzf "$FEED/test/Friday-9.0.0.0-linux-x86_64.tar.gz" || fail "unpacking 9.0.0.0"
"$HOME/friday-9.0.0.0/setup.sh" --no-open || fail "setup.sh"
systemctl --user is-enabled friday.service >/dev/null || fail "the service isn't started at login"
systemctl --user is-active friday.service >/dev/null || fail "the service isn't running"
[ "$(ask GET /api/q/status | field "d['host']")" = linux ] || fail "status doesn't say linux"
ok "installed as the person's own service, started at login, answering"
[ "$(ask GET /api/q/status | field "d['ready']")" = True ] || fail "not set up for its first start (the Mac app's init)"
[ "$(ask GET /api/q/update_status | field "d['have']")" = 9.0.0.0 ] || fail "Settings → Updates doesn't answer: $(ask GET /api/q/update_status)"
ok "set up for its first start, as the Mac app does; Settings → Updates answers"
grep -q "Exec=\"$ROOT/friday-open\"" "$HOME/.local/share/applications/friday.desktop" || fail "no app-menu entry"
ok "in the app menu"

# 7 Dec, the user: "every time a user tries to kill the process it regenerates, the server should not be like that, it
# should be able to be killed and started"
echo "== killed, it stays stopped; started, it runs; a crash brings it back"
unit_says() { systemctl --user show friday.service -p "$1" --value; }
answers() { [ "$(ask GET /api/q/status | field "d.get('host')" 2>/dev/null)" = linux ]; }
stays_down() {  # past RestartSec, long enough to have come back if it would
  sleep 8
  ! systemctl --user is-active --quiet friday.service && ! answers
}
[ "$(unit_says Restart)" = on-failure ] || fail "the service starts Friday again on: $(unit_says Restart)"
for how in TERM INT KILL; do
  pid="$(unit_says MainPID)"
  [ "${pid:-0}" -gt 0 ] || fail "no Friday running before kill -$how"
  kill -"$how" "$pid"
  stays_down || fail "after kill -$how Friday came back ($(systemctl --user is-active friday.service))"
  systemctl --user start friday.service
  until_ 120 answers || fail "systemctl --user start didn't start it after kill -$how"
done
ok "kill, Ctrl-C and kill -9 each leave it stopped, and systemctl --user start starts it again"
kill "$(unit_says MainPID)"
stays_down || fail "kill: Friday came back"
FRIDAY_NO_BROWSER=1 "$ROOT/friday-open" || fail "friday-open after a kill"
answers || fail "the app menu's Friday didn't start a killed one"
ok "the app menu's Friday starts a killed one"
pid="$(unit_says MainPID)"
kill -SEGV "$pid"
until_ 120 answers || fail "a crash (SIGSEGV) left Friday stopped"
[ "$(unit_says MainPID)" != "$pid" ] || fail "the same process after a crash"
ok "a crash still brings it back"

echo "== an install from before: its service comes up to date at its next start"
UNITFILE="$HOME/.config/systemd/user/friday.service"
cat > "$UNITFILE" <<EOF
[Unit]
Description=Friday, your week planned

[Service]
ExecStart="$ROOT/start.sh"
Environment=FRIDAY_UNIT=friday

# Friday's updater stops the server once a new version waits: start.sh puts it in on the way back up.
Restart=always
RestartSec=2

[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
systemctl --user restart friday.service
until_ 120 answers || fail "Friday didn't start with the service from before"
until_ 30 grep -qx "Restart=on-failure" "$UNITFILE" || fail "the service from before wasn't brought up to date"
[ "$(unit_says Restart)" = on-failure ] || fail "systemd still starts it again on: $(unit_says Restart)"
kill "$(unit_says MainPID)"
stays_down || fail "killed once up to date, Friday came back"
systemctl --user start friday.service
until_ 120 answers || fail "Friday didn't start again"
ok "an install from before has its service brought up to date, and then stays stopped when killed"

serve_feed
set_setting time '{"timezone": "America/New_York"}' >/dev/null
item="$(ask POST /api/c/add '{"text": "Essay draft 2h due in 4 days"}' | field "d['result']['item']['id']")"
[ -n "$item" ] || fail "adding a to-do"
ok "your to-do $item"
kept() { [ "$(ask GET /api/q/items | field "[i['title'] for i in d if i['id'] == $item]")" = "['Essay draft']" ]; }

echo "== an update, right away"
offer 9.0.1.0 9.0.0.0
look || fail "Friday is still looking for an update: $(ask GET /api/q/update_status)"
until_ 60 offered "['9.0.1.0']" || fail "9.0.1.0 wasn't offered: $(ask GET /api/q/update_status)"
ask POST /api/c/update_start >/dev/null
# from here it does the rest by itself: no page is open to hand it over (23 Dec, the second audit)
until_ 540 have 9.0.1.0 || fail "9.0.1.0 didn't go in by itself: $(ask GET /api/q/update_status)"
[ "$(readlink "$ROOT/current")" = versions/9.0.1.0 ] && [ "$(readlink "$ROOT/previous")" = versions/9.0.0.0 ] \
  || fail "current $(readlink "$ROOT/current"), previous $(readlink "$ROOT/previous")"
until_ 30 test ! -e "$ROOT/trying" || fail "trying wasn't cleared"
until_ 30 test ! -e "$DATA/before-update" || fail "the copy of your data stayed though 9.0.1.0 came up"
[ ! -e "$DATA/put-back" ] || fail "your data was put back though 9.0.1.0 came up"
kept || fail "your to-do is gone after updating"
ok "updated to 9.0.1.0 right away; 9.0.0.0 kept as previous; your to-do kept"

echo "== an update that doesn't start"
offer 9.0.2.0 9.0.1.0 9.0.0.0
look || fail "Friday is still looking for an update: $(ask GET /api/q/update_status)"
until_ 60 offered "['9.0.2.0']" || fail "9.0.2.0 wasn't offered"
ask POST /api/c/update_start >/dev/null
until_ 540 test -e "$ROOT/failed" || fail "9.0.2.0 wasn't put back: $(ask GET /api/q/update_status)"
until_ 240 have 9.0.1.0 || fail "Friday didn't come back as 9.0.1.0 after 9.0.2.0 didn't start"
[ "$(cat "$ROOT/failed")" = 9.0.2.0 ] || fail "failed says $(cat "$ROOT/failed")"
told() { ask GET /api/q/update_status | field "d['message']" | grep -qF "Friday 9.0.2 didn't start on this computer"; }
until_ 60 told || fail "Settings says: $(ask GET /api/q/update_status | field "d['message']")"
look || fail "Friday is still looking for an update: $(ask GET /api/q/update_status)"
until_ 60 offered "[]" || fail "9.0.2.0 is offered again: $(ask GET /api/q/update_status)"
# 24 Dec, the user's answer: your data goes back with the version, and Settings says what that means
kept || fail "your data isn't as it was before 9.0.2.0: $(ask GET /api/q/items | cut -c1-300)"
ask GET /api/q/update_status | field "d['message']" | grep -q "Your data is back too, as it was just before that update (.*): what you did" \
  || fail "Settings doesn't say your data went back: $(ask GET /api/q/update_status | field "d['message']")"
[ -f "$DATA/put-back/newer/friday.db" ] || fail "what 9.0.2.0 left of your data wasn't set aside: $(ls -la "$DATA")"
[ ! -e "$DATA/before-update" ] || fail "the copy from before 9.0.2.0 is still there"
journalctl --user -u friday --no-pager 2>/dev/null | grep -q "9.0.2.0 didn't start twice: back to 9.0.1.0" \
  && echo "OK the journal says 9.0.2.0 didn't start" || echo "NOTE this container keeps no journal for the person"
ok "9.0.2.0 didn't start, 9.0.1.0 and your data from before it put back, said in Settings and not offered again"

echo "== an update when Friday next starts"
offer 9.0.3.0 9.0.2.0 9.0.1.0 9.0.0.0
set_setting updates '{"restart": "quit"}' >/dev/null
look || fail "Friday is still looking for an update: $(ask GET /api/q/update_status)"
until_ 60 offered "['9.0.3.0']" || fail "9.0.3.0 wasn't offered"
ask POST /api/c/update_start >/dev/null
until_ 300 state ready || fail "9.0.3.0 didn't download"
sleep 5
have 9.0.1.0 || fail "Friday restarted though it was to wait"
[ -f "$ROOT/pending" ] || fail "nothing waits for the next start"
systemctl --user restart friday.service  # the next login
until_ 240 have 9.0.3.0 || fail "9.0.3.0 didn't go in at the next start"
[ ! -e "$ROOT/failed" ] || fail "9.0.2.0's failure is still said after 9.0.3.0 went in"
kept || fail "your to-do is gone after 9.0.3.0"
until_ 30 test ! -e "$DATA/before-update" || fail "the copy of your data stayed though 9.0.3.0 came up"
ls "$ROOT/versions" | sort | tr '\n' ' ' | grep -qx "9.0.1.0 9.0.3.0 " || fail "versions kept: $(ls "$ROOT/versions")"
ok "9.0.3.0 went in at the next start; only 9.0.1.0 and 9.0.3.0 kept; your to-do kept"

echo "== the app menu's Friday starts a stopped Friday"
systemctl --user stop friday.service
FRIDAY_NO_BROWSER=1 "$ROOT/friday-open" || fail "friday-open"
have 9.0.3.0 || fail "Friday isn't running after friday-open"
ok "friday-open started it"

echo "== uninstalling"
"$ROOT/uninstall.sh" || fail "uninstall.sh"
systemctl --user cat friday.service >/dev/null 2>&1 && fail "the service is still there"
[ ! -e "$ROOT" ] && [ ! -e "$HOME/.local/share/applications/friday.desktop" ] || fail "files left behind"
[ -f "$DATA/friday.db" ] || fail "your data went with it"
ok "uninstalled; your data stays"
