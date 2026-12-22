#!/bin/bash
# Inside one desktop's container (tests/linux/calendars.sh), as root: a network that leads nowhere (the desktop takes
# itself for online, and nothing leaves the container; tests/linux/desktop.py takes it away and brings it back through
# /tmp/net), then, as a person: a CalDAV server, a calendar on it added to the desktop, Friday installed, and the test.
set -uo pipefail
net() {  # up|down
  if [ "$1" = up ]; then
    ip link add away type dummy 2>/dev/null
    ip addr replace 10.77.0.2/24 dev away && ip link set away up && ip route replace default via 10.77.0.1 dev away
  else
    ip route del default
  fi
}
net up || { echo "FAIL the container's own network"; exit 1; }
mkfifo -m 666 /tmp/net
(while true; do read -r want < /tmp/net && net "$want" && echo "$want" > /tmp/net-is; done) &

cat > /tmp/as-person.sh <<'EOS'
set -uo pipefail
cd "$HOME" || exit 1
mkdir -p "$HOME/dav" "$HOME/.config/evolution/sources"
printf '%s\n' "[server]" "hosts = 127.0.0.1:5232" "[auth]" "type = none" "[storage]" "filesystem_folder = $HOME/dav/kept" \
  "[rights]" "type = owner_only" "[logging]" "level = warning" > "$HOME/dav/config"
python3 -m radicale --config "$HOME/dav/config" >"$HOME/dav/log" 2>&1 &
for _ in $(seq 50); do curl -s -o /dev/null http://127.0.0.1:5232/ && break; sleep 0.2; done
for name in work family; do
  curl -s -o /dev/null -u person: -X MKCALENDAR "http://127.0.0.1:5232/person/$name/" || { echo "FAIL MKCALENDAR"; exit 1; }
  printf '%s\n' "[Data Source]" "DisplayName=${name^}" "Enabled=true" "Parent=caldav-stub" "" "[Calendar]" \
    "BackendName=caldav" "Color=#3584e4" "Selected=true" "" "[Authentication]" "Host=127.0.0.1" "Method=plain/password" \
    "Port=5232" "User=person" "" "[WebDAV Backend]" "EmailAddress=person@example.com" "ResourcePath=/person/$name/" "" \
    "[Security]" "Method=none" "" "[Offline]" "StaySynchronized=true" "" "[Refresh]" "Enabled=true" \
    "IntervalMinutes=1" > "$HOME/.config/evolution/sources/$name.source"
done
tar -xzf /tmp/friday.tar.gz || { echo "FAIL unpacking the download"; exit 1; }
FRIDAY_NO_SYSTEMD=1 "$(ls -d "$HOME"/friday-*/ | head -1)setup.sh" --no-open || { echo "FAIL setup.sh"; exit 1; }
[ -f "$HOME/.local/share/friday-app/current/calendars.py" ] || { echo "FAIL the download has no calendars.py"; exit 1; }
dbus-run-session -- python3 -u /tmp/desktop.py
status=$?
if [ $status -ne 0 ]; then echo "== Friday's output"; tail -60 "$HOME/server.log"; fi
exit $status
EOS
su person -c "bash /tmp/as-person.sh"
