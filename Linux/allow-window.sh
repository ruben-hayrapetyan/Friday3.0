#!/bin/bash
# Friday's window on Ubuntu 23.10 and newer. The window is Chrome's engine, which shuts each page in a sandbox made of
# the kernel's user namespaces; those Ubuntus allow them only to programs with an AppArmor profile that says so, as
# their own Chrome and Firefox have. This adds Friday's, once, with sudo. Friday never turns the sandbox off instead.
#
#   allow-window.sh --allowed   exits 0 where the window can have its sandbox (nothing to do, or done already)
#   allow-window.sh             adds the profile, asking for the password
#   allow-window.sh --profile   prints it (the .deb puts it in itself)
set -u
PROFILE="${FRIDAY_APPARMOR:-/etc/apparmor.d}/friday-window"
KERNEL="${FRIDAY_PROC:-/proc}/sys"

profile() {
  cat <<'EOF'
# Friday's window (friday-scheduler.com): Chrome's engine, whose sandbox is made of user namespaces.
abi <abi/4.0>,
include <tunables/global>

profile friday-window @{HOME}/.local/share/friday-app/versions/*/window/friday-window flags=(unconfined) {
  userns,
  include if exists <local/friday-window>
}
EOF
}
says() { [ "$(cat "$KERNEL/$1" 2>/dev/null)" = "$2" ]; }
allowed() {
  says kernel/unprivileged_userns_clone 0 && return 1  # off for everyone: a profile changes nothing
  says user/max_user_namespaces 0 && return 1
  says kernel/apparmor_restrict_unprivileged_userns 1 || return 0
  [ -f "$PROFILE" ]
}

case "${1:-}" in
  --allowed) allowed; exit ;;
  --profile) profile; exit ;;
  "") ;;
  *) echo "usage: $0 [--allowed | --profile]" >&2; exit 2 ;;
esac
allowed && exit 0
if ! says kernel/apparmor_restrict_unprivileged_userns 1; then
  echo "This Linux doesn't allow apps a sandbox of their own, so Friday opens in your browser." >&2
  exit 1
fi
echo "==> Friday's own window needs this Ubuntu's OK, once"
echo "    It adds one file, $PROFILE. Without it, Friday opens in your browser."
if ! command -v sudo >/dev/null || ! { profile | sudo -p "    Your password (or Ctrl+C to skip): " tee "$PROFILE" >/dev/null; } \
  || ! sudo apparmor_parser -r "$PROFILE"; then
  echo "    Skipped: Friday opens in your browser. For the window later: $(cd "$(dirname "$0")" && pwd -P)/allow-window.sh" >&2
  exit 1
fi
echo "    Done."
