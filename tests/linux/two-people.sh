#!/bin/bash
# Inside the systemd container (tests/linux/systemd.sh), as root, once the first test has taken Friday off: two people on
# one computer, each with a Friday of their own (22 Dec, the review: the second one's never answered, and their window
# showed the first one's). Both run at once, as with two people logged in. Says OK or FAIL for each step.
set -uo pipefail
fail() { echo "FAIL $*"; exit 1; }
ok() { echo "OK $*"; }
as() {  # PERSON COMMAND...: as them, in their own session
  local who=$1 uid; shift
  uid="$(id -u "$who")"
  runuser -u "$who" -- env -C "/home/$who" HOME="/home/$who" XDG_RUNTIME_DIR="/run/user/$uid" FRIDAY_NO_BROWSER=1 \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" "$@" </dev/null
}
app() { echo "/home/$1/.local/share/friday-app"; }
port() { cat "$(app "$1")/port"; }
titles() {  # PERSON: the to-dos in their Friday
  as "$1" "$(app "$1")/current/friday/python/bin/python3.12" -P -c 'import json, sys, urllib.request
items = json.load(urllib.request.urlopen(f"http://127.0.0.1:{sys.argv[1]}/api/q/items", timeout=30))
print([i["title"] for i in items])' "$(port "$1")"
}
server() { as "$1" systemctl --user show friday.service -p MainPID --value; }
theirs() {  # PERSON TITLE NOT_TITLE
  titles "$1" | grep -qF "$2" && ! titles "$1" | grep -qF "$3"
}

IT="$(tar -tzf /tmp/friday.tar.gz | head -1 | cut -d/ -f1)"  # the first test left folders like it
for who in tester other; do
  tar -xzf /tmp/friday.tar.gz -C "/home/$who" && chown -R "$who:" "/home/$who" || fail "unpacking for $who"
  as "$who" "./$IT/setup.sh" --no-open >"/tmp/setup-$who.txt" 2>&1 || { tail -5 "/tmp/setup-$who.txt"; fail "$who's setup.sh"; }
done
[ "$(port tester)" = 8765 ] && [ "$(port other)" = 8766 ] || fail "their ports: $(port tester) and $(port other)"
grep -q "http://127.0.0.1:8766" /tmp/setup-other.txt || fail "the second isn't told their address: $(tail -1 /tmp/setup-other.txt)"
ok "each has a Friday, the second on a port of its own, said when it's installed"

as tester "$(app tester)/friday-open" "friday://add?text=Essay%20draft%202h" || fail "the first person's link"
as other "$(app other)/friday-open" "friday://add?text=Lab%20report%201h" || fail "the second person's link"
theirs tester "Essay draft" "Lab report" || fail "the first person's to-dos: $(titles tester)"
theirs other "Lab report" "Essay draft" || fail "the second person's to-dos: $(titles other)"
ok "what each adds is in their own"

as other "$(app other)/current/friday/python/bin/python3.12" -P -c 'from friday.core.linux_app import port_beside
assert port_beside() == 8766, port_beside()' || fail "an assistant of the second person's asks another port"
ok "an assistant each connects reaches their own"

first="$(server tester)"
as other systemctl --user stop friday.service
as other "$(app other)/friday-open" "friday://add?text=Read%20chapter%201h" || fail "opening the second's, stopped"
theirs other "Read chapter" "Essay draft" || fail "after a start: $(titles other)"
titles tester | grep -qF "Read chapter" && fail "it went to the first person's"
[ "$(port other)" = 8766 ] && [ "$(server tester)" = "$first" ] || fail "opening the second's touched the first's"
ok "opened when it's stopped, the second starts their own, on its port"

as other "$(app other)/uninstall.sh" >/dev/null || fail "uninstalling the second's"
[ ! -e "$(app other)" ] && [ "$(server tester)" = "$first" ] && theirs tester "Essay draft" "Read chapter" || fail "the first's went too"
as tester "$(app tester)/uninstall.sh" >/dev/null || fail "uninstalling the first's"
ok "taking one off leaves the other's running"
