#!/bin/bash
# Prepares a version of Friday for release: sets the version (VERSION and the
# same number in pyproject.toml, web/package.json and uv.lock) and commits it, builds the Mac app (without Google's
# client, C77), signs it with your Developer ID, makes the disk image, tries the app in it here (25 Dec: one that doesn't
# start is never sent; Mac/try.sh), has Apple notarize it and staples the ticket
# to it (C88), and uploads it with its draft notes to the laptop. There it waits in
# the admin hub for you to edit and approve the notes and press
# Release to test users or Release to everyone (H224–H227). Nothing is released here.
#
#   scripts/prepare-release.sh VERSION NOTES.json [--with EVERYONES_VERSION] [--no-linux]   (0.8.0.0 on main, 0.9.0.1
#                                                                                              on test users' line)
#   scripts/prepare-release.sh VERSION --train TEST_USERS_VERSION [--no-linux]
#
# Friday for Linux (H251–H254): built on debian through remote-run while the Mac app is built, signed and
# notarized here, then tried there every way (tests/linux/all.sh: fresh systems, a person's own service, its window, its
# packages), and uploaded beside the disk image. Everyone's (.0) brings its .deb and .rpm too, without Google's client, and the hub puts
# them on the site when it's released (22 Dec); test users' is kept for them. --no-linux leaves it out (debian down,
# say): people on Linux then aren't offered this version.
#
# The train (H236, #22): what test users have goes to everyone under everyone's own number (24 Nov, your answers:
# "Ask, then Release", the number typed each time: test users' 0.7.1 for everyone as 0.6.9, not 0.7.1). Run on main:
# the commit test users' version was built from (the hub's record) is merged in, the version files taking their copy
# and then everyone's number, and it's prepared with the notes for everyone you approved for it in the hub. It waits
# in the hub like any version; Release sends it.
#
# Two lines at once (H236): on test users' line, --with names the fix for everyone this version brings them (prepared
# from main first, then main merged into their line); the hub sends this one to test users when that one goes to
# everyone. It refuses unless main is merged in.
#
# NOTES.json: {"summary": "one sentence", "new": [lines], "changed": [lines], "fixed": [lines]} (H143).
# Where the hub is comes from ~/.config/friday/release.env, kept off git: FRIDAY_RELEASE_HOST (the machine over ssh)
# and FRIDAY_HUB_URL (its page). Signing (C88) uses the one "Developer ID Application" certificate in your keychain
# (or FRIDAY_SIGN_IDENTITY names one) and notarytool's keychain profile FRIDAY_NOTARY_PROFILE (friday-notary unless
# set): names only, the key and the certificate stay in your keychain. FRIDAY_PREPARE_APP names an app already built,
# so its test needn't build one.
set -euo pipefail

VERSION="${1:-}" NOTES="${2:-}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
# The hub's whereabouts are private (C80): set in the environment, else in ~/.config/friday/release.env.
RELEASE_ENV="${FRIDAY_RELEASE_ENV:-$HOME/.config/friday/release.env}"
# shellcheck disable=SC1090
[ -f "$RELEASE_ENV" ] && . "$RELEASE_ENV"
HOST="${FRIDAY_RELEASE_HOST:-}"
die() { echo "Not prepared: $1" >&2; exit 1; }
BETWEEN="${FRIDAY_PREPARE_BETWEEN:-30}"  # seconds
again() {  # WHAT COMMAND...: a step over the internet, tried for about five minutes (27 Dec: one lost connection, as
  local what="$1" try  # Apple's ticket was fetched, threw away a version built, tried and notarized)
  shift
  for try in {1..10}; do
    ! "$@" || return 0
    [ "$try" = 10 ] || { echo "    $what didn't go through: trying again" >&2; sleep "$BETWEEN"; }
  done
  return 1
}
[ -n "$HOST" ] || die "say where the hub is: FRIDAY_RELEASE_HOST in $RELEASE_ENV"

# Four numbers (16 Dec, the owner): the last says whose line it is, .0 everyone's (prepared on main) and .1 test users'
# (on their line); the two lines' first three numbers don't line up ("the test users can be on 0.8.12.1 and the public
# can be on 0.8.2.0"), and nobody sees the last: files are named by the number people see.
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[01]$ ]] \
  || die "the version should be a number like 0.8.0.0 (everyone's) or 0.9.0.1 (test users'), not '$VERSION'"
EVERYONE_BRANCH="${FRIDAY_EVERYONE_BRANCH:-main}"
ON_BRANCH="$(git -C "$REPO" rev-parse --abbrev-ref HEAD)"
[ "$NOTES" != "--train" ] || [ "$ON_BRANCH" = "$EVERYONE_BRANCH" ] \
  || die "the train is prepared on $EVERYONE_BRANCH: switch to it first"
if [ "$ON_BRANCH" = "$EVERYONE_BRANCH" ]; then
  [ "${VERSION##*.}" = 0 ] \
    || die "$VERSION is test users' (it ends in .1): $EVERYONE_BRANCH prepares everyone's, ending in .0"
else
  [ "${VERSION##*.}" = 1 ] || die "$VERSION is everyone's (it ends in .0): test users' versions end in .1"
fi
SHOWN="${VERSION%.*}"  # the number people see; test users' files say they're theirs
if [ "${VERSION##*.}" = 1 ]; then FILE_NAME="Friday-$SHOWN-test" VOLUME="Friday $SHOWN (test)"
else FILE_NAME="Friday-$SHOWN" VOLUME="Friday $SHOWN"; fi
WORK="$(mktemp -d)"
LINUX_PID=""
LINUX_KEYS=("$REPO/Linux/app_keys.json" "$REPO/Linux/google_client.json")  # copies for debian, only while this runs
stop_linux() {  # remote-run itself, so it stops the build on debian and removes its copy there, the app keys in it
  [ -n "$LINUX_PID" ] || return 0
  pkill -TERM -P "$LINUX_PID" 2>/dev/null || true
  for _ in {1..30}; do kill -0 "$LINUX_PID" 2>/dev/null || return 0; sleep 1; done
  kill "$LINUX_PID" 2>/dev/null || true
}
DISK=""  # the disk image's, while it's open
let_go() {  # by its disk: by its folder, a busy Mac could close the folder and keep the disk attached (25 Dec)
  local wait
  [ -n "$DISK" ] || return 0
  for wait in 0 1 2 4; do
    sleep "$wait"
    if hdiutil detach -quiet "$DISK"; then DISK=""; return; fi
  done
  hdiutil detach -quiet -force "$DISK" || echo "    Still attached: hdiutil detach $DISK" >&2
  DISK=""
}
trap 'stop_linux; let_go; rm -f "${LINUX_KEYS[@]}"; rm -r "$WORK"' EXIT
TRAIN="" TRAIN_COMMIT=""
if [ "$NOTES" = "--train" ]; then
  TRAIN="${3:-}"
  [[ "$TRAIN" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.1$ ]] || die "--train names test users' version, like 0.9.0.1"
  ssh "$HOST" "cat friday-releases/testing.json" > "$WORK/testing.json" 2>/dev/null \
    || die "the hub's record of test users' versions couldn't be read from $HOST"
  TRAIN_COMMIT="$(python3 -I - "$WORK/testing.json" "$TRAIN" "$WORK/notes.json" <<'PY'
import json, sys
record, version, out = sys.argv[1:]
found = next((v for v in json.load(open(record))["versions"] if v["version"] == version), None)
if found is None:
    sys.exit(f"Not prepared: test users never had {version}")
if found.get("state") not in ("out", "replaced"):
    sys.exit(f"Not prepared: test users' {version} is {found.get('state')}, not theirs to pass on")
if not found.get("everyone_approved") or not found.get("everyone_notes"):
    sys.exit(f"Not prepared: approve {version}'s notes for everyone in the hub first")
if not found.get("commit"):
    sys.exit(f"Not prepared: the hub has no commit recorded for {version}")
json.dump(found["everyone_notes"], open(out, "w"))
print(found["commit"])
PY
)" || exit 1
  NOTES="$WORK/notes.json"
  set -- "$VERSION" "$NOTES" "${@:4}"
fi
[ -f "$NOTES" ] || die "no notes at '$NOTES'"
NOTES="$(cd "$(dirname "$NOTES")" && pwd)/$(basename "$NOTES")"  # read again at the end, from the repo's folder
python3 - "$NOTES" <<'PY' || die "the notes need a summary sentence and at least one line under new, changed or fixed"
import json, sys
notes = json.load(open(sys.argv[1]))
assert isinstance(notes.get("summary"), str) and notes["summary"].strip()
assert all(isinstance(notes.get(k, []), list) for k in ("new", "changed", "fixed"))
assert any(line.strip() for k in ("new", "changed", "fixed") for line in notes.get(k, []))
PY
WITH="" LINUX=true
shift 2
while [ $# -gt 0 ]; do
  case "$1" in
    --no-linux) LINUX=false; shift ;;
    --with) [[ "${2:-}" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.0$ ]] \
              || die "--with names everyone's version this goes to test users with, like 0.8.0.0"
            WITH="$2"; shift 2 ;;
    *) die "unknown option $1" ;;
  esac
done
[ -z "$TRAIN" ] || [ -z "$WITH" ] || die "--with is for test users' versions, not the train's"
unset FRIDAY_GOOGLE_CLIENT  # downloads leave Google's client out (C77): Google lets in only listed test users
export FRIDAY_RELEASE=1  # downloads carry Friday's own app keys (Mac/app_keys.json): Trello, Microsoft, TickTick,
                        # Slack sign in for anyone (11 Nov); a release without the file says so and stops
[ -f "$REPO/Mac/app_keys.json" ] || { echo "No Mac/app_keys.json: downloads would have no Trello, Microsoft, TickTick or Slack" >&2; exit 1; }
cd "$REPO"
git diff --quiet HEAD -- || die "commit or set aside your changes first: a version is built from a commit"
# a new file never added is built in all the same, and the commit written down for the version lacks it (23 Dec, the audit)
UNTRACKED="$(git ls-files --others --exclude-standard -- src web Mac Linux site)"
[ -z "$UNTRACKED" ] || die "commit or set aside these new files first, a version is built from a commit: ${UNTRACKED//$'\n'/, }"
if [ -n "$WITH" ] && ! git merge-base --is-ancestor "$EVERYONE_BRANCH" HEAD; then
  die "merge $EVERYONE_BRANCH into this line first: test users' version of $WITH needs its fix"
fi
# The same as everyone's but for its number (1 Dec: 0.7.5, prepared with 0.6.13 and the same code, still asked in the
# hub for notes for everyone after 0.6.13 went out): said in candidate.json, so the hub counts it as everyone's too.
# Held against the commit everyone's was built from, as the hub has it waiting or main has it released; not against
# main, which may have moved on since (23 Dec, the audit: test users' version with a later fix was called the same, so
# nothing asked to pass that fix on). Everyone's not prepared yet will be built from main as it is now, or later.
SAME=""
if [ -n "$WITH" ]; then
  ssh "$HOST" "cat friday-releases/candidates/$WITH/candidate.json 2>/dev/null || true" > "$WORK/with.json" \
    || die "the hub couldn't be asked what $WITH was built from ($HOST didn't answer)"
  git show "$EVERYONE_BRANCH:releases/released.json" > "$WORK/released.json" 2>/dev/null || true
  BUILT_FROM="$(python3 -I - "$WITH" "$WORK/with.json" "$WORK/released.json" <<'PY'
import json, sys
version, *records = sys.argv[1:]
for record in records:
    said = json.loads(open(record).read() or "{}")
    for one in said.get("versions", [said]):
        if one.get("version") == version and one.get("commit"):
            sys.exit(print(one["commit"]))
PY
)"
  # the numbers, and what a release leaves on main (its record, the site), aren't Friday's code
  if git diff --quiet "${BUILT_FROM:-$EVERYONE_BRANCH}" HEAD -- . ':(exclude)VERSION' ':(exclude)pyproject.toml' \
      ':(exclude)web/package.json' ':(exclude)uv.lock' ':(exclude)releases' ':(exclude)site'; then
    SAME=1
  fi
fi

# Every download is signed and notarized (C88, your choice: every prepare-release build): checked before the build,
# which takes minutes, so a missing certificate or profile is said at once.
IDENTITY="${FRIDAY_SIGN_IDENTITY:-}"
if [ -z "$IDENTITY" ]; then
  IDENTITY="$(security find-identity -v -p codesigning | sed -n 's/.*"\(Developer ID Application: .*\)"$/\1/p' | sort -u)"
  [ -n "$IDENTITY" ] || die "no Developer ID Application certificate in your keychain: make one in Xcode → Settings → Accounts → Manage Certificates → + → Developer ID Application, then run this again"
  [ "$(printf '%s\n' "$IDENTITY" | wc -l | tr -d ' ')" = 1 ] \
    || die "more than one Developer ID Application certificate: name one in FRIDAY_SIGN_IDENTITY ($RELEASE_ENV)"
fi
PROFILE="${FRIDAY_NOTARY_PROFILE:-friday-notary}"
xcrun notarytool history --keychain-profile "$PROFILE" >/dev/null 2>&1 \
  || die "notarytool has no keychain profile '$PROFILE' that Apple accepts: store one with xcrun notarytool store-credentials $PROFILE (your Apple ID, team id and an app-specific password from account.apple.com)"

if [ -n "$TRAIN" ]; then
  [ "$(git rev-parse --abbrev-ref HEAD)" = "$EVERYONE_BRANCH" ] || die "the train is prepared on $EVERYONE_BRANCH: switch to it first"
  git cat-file -e "$TRAIN_COMMIT^{commit}" 2>/dev/null \
    || die "test users' $TRAIN was built from $TRAIN_COMMIT, which isn't in this repository"
  echo "==> Test users' $TRAIN for everyone, as $VERSION"
  if ! git merge -q --no-ff --no-commit "$TRAIN_COMMIT" >/dev/null 2>&1; then
    # only the files that name the version may differ both ways: they take test users' copy, then everyone's number
    NUMBERS=(VERSION pyproject.toml web/package.json uv.lock)
    OTHERS="$(git diff --name-only --diff-filter=U | grep -vxF -e VERSION -e pyproject.toml -e web/package.json -e uv.lock || true)"
    if [ -n "$OTHERS" ] || [ -z "$(git diff --name-only --diff-filter=U)" ]; then
      git merge --abort 2>/dev/null || true
      die "test users' $TRAIN doesn't merge into $EVERYONE_BRANCH cleanly (${OTHERS//$'\n'/, }): merge $EVERYONE_BRANCH into their line, then prepare their version again"
    fi
    for f in "${NUMBERS[@]}"; do
      if git diff --name-only --diff-filter=U | grep -qxF "$f"; then git checkout -q --theirs -- "$f" && git add -- "$f"; fi
    done
  fi
  if git rev-parse -q --verify MERGE_HEAD >/dev/null; then
    git commit -q -m "Test users' $TRAIN for everyone, as $VERSION (the train)"
  fi
fi

echo "==> Friday $VERSION"
# the number everywhere it's written (H174): VERSION, pyproject.toml, web/package.json and uv.lock
NUMBERED_SAID="$(python3 scripts/set_version.py "$VERSION")" || die "the version number couldn't be written into its files"
read -r -a NUMBERED <<< "$NUMBERED_SAID"
if ! git diff --quiet HEAD -- "${NUMBERED[@]}"; then
  git commit -q -m "Friday $VERSION, prepared for release" -- "${NUMBERED[@]}"
fi
COMMIT="$(git rev-parse HEAD)"

if $LINUX; then
  command -v remote-run >/dev/null \
    || die "Friday for Linux is built on debian with remote-run, which isn't here: --no-linux leaves it out"
  echo "==> Building Friday for Linux on debian, alongside the Mac app, then trying it on fresh systems there"
  rm -rf Linux/build tests/linux/results
  # the files themselves: test users' checkout keeps the app keys as a link to main's, which debian was sent as a link to
  # nowhere, so every Linux download since 0.9.0.1 had none (23 Dec, an audit). Never read here, only copied.
  rm -f "${LINUX_KEYS[@]}"
  install -m 0600 Mac/app_keys.json Linux/app_keys.json
  LINUX_RUN='FRIDAY_RELEASE=1 taskset -c 0-5 tests/linux/all.sh'
  if [ "${VERSION##*.}" = 1 ]; then  # Google lets in the test users listed there (H253)
    if [ -f Mac/google_client.json ]; then install -m 0600 Mac/google_client.json Linux/google_client.json; fi
  else
    LINUX_RUN="FRIDAY_GOOGLE_CLIENT=0 $LINUX_RUN --keep-packages"
  fi
  ( remote-run -o Linux/build -o tests/linux/results -- bash -lc "$LINUX_RUN" >"$WORK/linux.txt" 2>&1
    echo $? >"$WORK/linux.exit" ) &
  LINUX_PID=$!
fi

APP="${FRIDAY_PREPARE_APP:-}"
if [ -z "$APP" ]; then
  Mac/build.sh  # it looks for updates on the site, as every build but Friday Test does (H169)
  APP="$REPO/Mac/build/Friday.app"
fi

echo "==> Signing the app"
mkdir "$WORK/stage"
ditto "$APP" "$WORK/stage/Friday.app"  # keeps file times: the compiled planner inside is checked against them
Mac/sign.sh "$WORK/stage/Friday.app" "$IDENTITY" || die "the app couldn't be signed"

echo "==> Making the disk image"
ln -s /Applications "$WORK/stage/Applications"
DMG="$WORK/$FILE_NAME.dmg"
hdiutil create -quiet -volname "$VOLUME" -srcfolder "$WORK/stage" -format ULFO -ov "$DMG"
codesign --sign "$IDENTITY" --timestamp "$DMG" || die "the disk image couldn't be signed"

echo "==> Trying it, from the disk image, before anyone gets it"
mkdir "$WORK/mounted"
DISK="$(hdiutil attach -nobrowse -readonly -mountpoint "$WORK/mounted" "$DMG" | awk '/^\/dev\/disk/ && !d { d = $1 } END { print d }')" \
  || die "the disk image doesn't open"
STARTS=true
Mac/try.sh "$WORK/mounted/Friday.app" || STARTS=false
let_go
$STARTS || die "this Friday doesn't start on this Mac, so it wouldn't on theirs (above)"

echo "==> Notarizing (Apple checks it; usually a few minutes)"
# notarytool says Accepted or Invalid and exits 0 either way: the status is read, and Apple's reasons shown if not
notarize() { xcrun notarytool submit "$DMG" --keychain-profile "$PROFILE" --wait --output-format json > "$WORK/notary.json"; }
again "Sending it to Apple" notarize || die "notarytool couldn't send it: $(cat "$WORK/notary.json")"
read -r NOTARY_ID NOTARY_STATUS < <(python3 -I -c 'import json, sys; d = json.load(open(sys.argv[1]))
print(d.get("id", "?"), d.get("status", "?"))' "$WORK/notary.json")
if [ "$NOTARY_STATUS" != Accepted ]; then
  xcrun notarytool log "$NOTARY_ID" --keychain-profile "$PROFILE" >&2 || true
  die "Apple didn't notarize it ($NOTARY_STATUS, submission $NOTARY_ID): its reasons are above"
fi
staple() { xcrun stapler staple "$DMG" > "$WORK/staple.txt" 2>&1; }  # it asks Apple for the ticket
again "Apple's ticket" staple || die "the ticket couldn't be stapled to the disk image: $(tail -3 "$WORK/staple.txt")"
spctl --assess --type open --context context:primary-signature "$DMG" \
  || die "Gatekeeper doesn't accept the disk image"
SHA="$(shasum -a 256 "$DMG" | cut -d' ' -f1)"
BYTES="$(stat -f %z "$DMG")"

LINUX_FILES=()  # each "kind path", the kind as the hub names its file: tar.gz, deb, rpm
if $LINUX; then
  echo "==> Waiting for Friday for Linux"
  wait "$LINUX_PID" || true
  LINUX_PID=""
  if [ "$(cat "$WORK/linux.exit" 2>/dev/null)" != 0 ]; then
    tail -15 "$WORK/linux.txt" >&2 || true
    die "Friday for Linux didn't build or didn't pass on fresh systems (above; all of it in tests/linux/results): --no-linux leaves it out"
  fi
  LINUX_FILES=("tar.gz Linux/build/Friday-$VERSION-linux-x86_64.tar.gz")
  [ "${VERSION##*.}" = 1 ] \
    || LINUX_FILES+=("deb Linux/build/friday_${VERSION}_amd64.deb" "rpm Linux/build/friday-$VERSION.x86_64.rpm")
  for each in "${LINUX_FILES[@]}"; do
    made="${each#* }"
    [ -f "$made" ] || die "debian built no $made"
    # against the sum debian took as it made it: remote-run only warns when what it brings back stopped halfway
    (cd "$(dirname "$made")" && shasum -a 256 -c "$(basename "$made").sha256" >/dev/null 2>&1) \
      || die "$made isn't the file debian made: it was cut short on its way back. Run this again."
  done
  # what it holds, by name: Friday's app keys always, Google's client only for test users (C77)
  tar -tzf "Linux/build/Friday-$VERSION-linux-x86_64.tar.gz" >"$WORK/linux-files.txt" || die "the Linux download can't be read"
  grep -q '/share/friday/app_keys\.json$' "$WORK/linux-files.txt" \
    || die "the Linux download has no app keys: Trello, Microsoft, TickTick and Slack couldn't be signed in to"
  if grep -q '/share/friday/google_client\.json$' "$WORK/linux-files.txt"; then
    [ "${VERSION##*.}" = 1 ] || die "everyone's Linux download holds Google's client, which lets in only test users"
  elif [ "${VERSION##*.}" = 1 ]; then
    echo "    Google sign-in isn't in test users' Linux download: this checkout has no Mac/google_client.json"
  fi
fi

python3 - "$NOTES" "$VERSION" "$SHA" "$BYTES" "$COMMIT" "$WITH" "$TRAIN" "$SAME" \
  "$WORK/stage/Friday.app/Contents/Info.plist" ${LINUX_FILES[@]+"${LINUX_FILES[@]}"} \
  > "$WORK/candidate.json" <<'PY'
import hashlib, json, plistlib, sys
from datetime import datetime
from pathlib import Path
notes, version, sha, size, commit, with_, train, same, plist, *linux_files = sys.argv[1:]
# the macOS it needs, as the app itself says: Friday on an older one isn't offered it, and says so (25 Dec)
needs = plistlib.loads(Path(plist).read_bytes()).get("LSMinimumSystemVersion")
if not needs:
    sys.exit("Not prepared: the app doesn't say which macOS it needs")
files = {kind: Path(path) for kind, path in (f.split(" ", 1) for f in linux_files)}
said = {k: {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "bytes": p.stat().st_size} for k, p in files.items()}
linux = {**said.pop("tar.gz"), **said} if said else {}  # its download, and everyone's packages under their kind
print(json.dumps({"version": version, "prepared": datetime.now().isoformat(timespec="seconds"), "sha256": sha,
                  "bytes": int(size), "commit": commit, "notes": json.load(open(notes)), "approved": False,
                  "minimum_macos": needs}
                 | ({"with": with_} if with_ else {}) | ({"same_as_with": True} if same else {})
                 | ({"train": train} if train else {})
                 | ({"linux": linux} if linux else {}), indent=2))
PY

echo "==> Uploading to the laptop ($HOST)"
# candidate.json goes last: the hub shows a version only once all of it has arrived
upload() { again "$2" scp -q "$1" "$HOST:friday-releases/candidates/$VERSION/$2" || die "$2 couldn't be sent to the laptop"; }
again "The laptop" ssh "$HOST" \
  "mkdir -p friday-releases/candidates/$VERSION && rm -f friday-releases/candidates/$VERSION/candidate.json" \
  || die "the laptop couldn't be reached"
upload "$DMG" "$FILE_NAME.dmg"
for each in ${LINUX_FILES[@]+"${LINUX_FILES[@]}"}; do  # named as the hub names them
  upload "${each#* }" "$FILE_NAME-linux-x86_64.${each%% *}"
done
upload "$WORK/candidate.json" candidate.json
echo "Friday $VERSION waits in the hub${FRIDAY_HUB_URL:+: $FRIDAY_HUB_URL}"
