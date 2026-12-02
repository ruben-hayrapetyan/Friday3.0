#!/bin/bash
# Checks that Siri and Shortcuts can run Friday's actions on this Mac, the way you use them (2 Dec, the user: "the
# shortcuts and siri doesn't work at all. why don't the tests catch this": the tests checked Siri's sentences and that
# the build wrote the actions' metadata, and nothing asked macOS to run an action). In order:
#   1. /Applications/Friday.app is signed with a Team ID: signed ad hoc, macOS's linkd can't make the app's identity
#      ("Unable to get teamId") and won't run its actions;
#   2. macOS knows one copy of Friday, that one (scripts/mac_apps.py): it took the actions from a stale copy before;
#   3. linkd hasn't said "Unable to get teamId" for Friday since it was installed;
#   4. the shortcut "Friday check" (made once in Shortcuts: Friday's "What's Next in Friday", nothing else) runs and
#      answers with Friday's plan, not "Friday isn't answering", within a minute. It only reads.
# Exits 1 when a check fails, saying which. scripts/deploy.sh runs it after installing.
#
#   scripts/siri-check.sh [--no-shortcut]
set -uo pipefail
cd "$(dirname "$0")/.."
APP="/Applications/Friday.app"
ID="com.rubenhayrapetyan.friday.web"
SHORTCUT="Friday check"
failed=0
fail() { echo "✗ $1" >&2; failed=1; }
ok() { echo "✓ $1"; }

[ -d "$APP" ] || { echo "✗ no $APP: deploy Friday first" >&2; exit 1; }

team="$(codesign -dv "$APP" 2>&1 | sed -n 's/^TeamIdentifier=//p')"
if [ -z "$team" ] || [ "$team" = "not set" ]; then
  fail "Friday is signed without a Team ID (ad hoc): macOS won't run its Siri and Shortcuts actions. Mac/build.sh signs with your Apple Development certificate when the keychain has one."
else
  ok "signed with Team ID $team"
fi

copies="$(/usr/bin/python3 scripts/mac_apps.py list | awk -F'\t' -v id="$ID" '$1 == id {print $2}')"
if [ "$copies" = "$APP" ]; then
  ok "macOS knows one Friday: $APP"
else
  fail "macOS knows these copies of Friday, not only $APP:"$'\n'"$copies"
fi

since="$(stat -f '%Sm' -t '%Y-%m-%d %H:%M:%S' "$APP")"
said="$(/usr/bin/log show --start "$since" --style compact \
  --predicate "process == \"linkd\" AND eventMessage CONTAINS \"teamId from $ID\"" 2>/dev/null | grep -c "Unable to get teamId")"
if [ "${said:-0}" -gt 0 ]; then
  fail "since Friday was installed ($since), macOS said $said times it can't get Friday's Team ID"
else
  ok "macOS hasn't refused Friday's identity since it was installed ($since)"
fi

# macOS drops an app's actions when any copy of it goes, and takes them up again only when a copy is registered (2 Dec:
# gone 28 hours after a test's copy went on 30 Nov): its last word on Friday must be that it registered it
last="$(/usr/bin/log show --last 7d --style compact \
  --predicate "process == \"linkd\" AND eventMessage CONTAINS \"\\\"$ID\\\"\" AND (eventMessage CONTAINS \"Registering\" OR eventMessage CONTAINS \"unregister\")" \
  2>/dev/null | grep -E '^[0-9]{4}' | tail -1)"
if printf '%s' "$last" | grep -q "unregister"; then
  fail "macOS dropped Friday's actions (${last:0:19}) and hasn't taken them up again: Mac/build.sh --install registers Friday"
elif [ -n "$last" ]; then
  ok "macOS lists Friday's actions (since ${last:0:19})"
else
  ok "macOS said nothing about Friday's actions this week"
fi

if [ "${1:-}" != "--no-shortcut" ]; then
  if ! shortcuts list 2>/dev/null | grep -qx "$SHORTCUT"; then
    fail "no shortcut \"$SHORTCUT\": make it once in Shortcuts (a new shortcut, add Friday's \"What's Next in Friday\", name it $SHORTCUT)"
  else
    out="$(mktemp -d)/answer.txt"
    shortcuts run "$SHORTCUT" --output-path "$out" >/dev/null 2>&1 &
    runner=$!
    for _ in $(seq 1 60); do kill -0 "$runner" 2>/dev/null || break; sleep 1; done
    if kill -0 "$runner" 2>/dev/null; then
      kill "$runner" 2>/dev/null
      fail "\"$SHORTCUT\" didn't finish in a minute"
    else
      wait "$runner"; code=$?
      answer="$(cat "$out" 2>/dev/null)"
      if [ "$code" -ne 0 ]; then
        fail "\"$SHORTCUT\" failed (exit $code)"
      elif [ -z "$answer" ]; then
        fail "\"$SHORTCUT\" ran but Friday's action answered nothing"
      elif printf '%s' "$answer" | grep -q "Friday isn't answering"; then
        fail "\"$SHORTCUT\" reached the action, but it couldn't reach Friday's server: $answer"
      else
        ok "\"$SHORTCUT\" answered: $answer"
      fi
    fi
  fi
fi
exit $failed
