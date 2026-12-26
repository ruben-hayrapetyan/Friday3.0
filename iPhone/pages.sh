#!/bin/bash
# Friday's own pages for the iPhone app (26 Dec: Projects, Rules, Insights and Settings behind the eye), built from web/ into
# Generated/Pages, which the app carries (project.yml). Run by build.sh, and before any archive.
#
#   iPhone/pages.sh           builds them
#   iPhone/pages.sh --check   says whether they're web/'s as it is now: Xcode asks before every build (project.yml), so an
#                             App Store build never carries old ones
set -euo pipefail
cd "$(dirname "$0")/../web"
MADE=../iPhone/Generated/Pages/phone.html
if [ "${1:-}" = --check ]; then
  [ -e "$MADE" ] || { echo "error: Friday's pages aren't built: run iPhone/pages.sh"; exit 1; }
  newer="$(find src phone.html vite.config.ts package.json -type f ! -name '*.test.ts*' -newer "$MADE" | head -3)"
  [ -z "$newer" ] || { echo "error: Friday's pages are older than web/ (run iPhone/pages.sh):" $newer; exit 1; }
  exit 0
fi
[ -e node_modules ] || { echo "web's packages aren't installed: pnpm --dir web install" >&2; exit 1; }
npx --no-install vite build --mode phone --logLevel warn >&2
