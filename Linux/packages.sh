#!/bin/bash
# Friday for Linux as a .deb and an .rpm (22 Dec, approved: UI/linux-app: "Double-click it, then open Friday from your
# apps"), around the same download the install line takes (Linux/build.sh): it goes in /opt/friday, and each person's
# first open puts Friday in their own folder from it (Linux/package/open), where it then updates itself.
#
#   Linux/packages.sh [Friday-X-linux-x86_64.tar.gz]     makes friday_X_amd64.deb and friday-X.x86_64.rpm beside it
#
# The .rpm asks for its libraries by their files, which Fedora and openSUSE package under different names.
# On debian, after Linux/build.sh; the .rpm is made in a Fedora container (podman), as Debian has no rpmbuild.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
TAR="${1:-$(ls "$REPO"/Linux/build/Friday-*-linux-x86_64.tar.gz | tail -1)}"
OUT="$(cd "$(dirname "$TAR")" && pwd)"
VERSION="$(basename "$TAR" | sed -E 's/^Friday-(.*)-linux-x86_64\.tar\.gz$/\1/')"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+(\.[01])?$ ]] || { echo "Not a Friday for Linux: $TAR" >&2; exit 1; }
WORK="$(mktemp -d "${TMPDIR:-/var/tmp}/friday-packages.XXXXXX")"
trap 'rm -r "$WORK"' EXIT

FILES="$WORK/files"
mkdir -p "$FILES/opt/friday" "$FILES/usr/share/applications"
cp "$TAR" "$FILES/opt/friday/friday.tar.gz"
printf '%s\n' "$VERSION" > "$FILES/opt/friday/VERSION"
install -m 0755 "$REPO/Linux/package/open" "$FILES/opt/friday/open"
install -m 0644 "$REPO/site/images/icon.png" "$FILES/opt/friday/friday.png"
"$REPO/Linux/allow-window.sh" --profile > "$FILES/opt/friday/apparmor-profile"
chmod 0644 "$FILES"/opt/friday/{friday.tar.gz,VERSION,apparmor-profile}
cat > "$FILES/usr/share/applications/friday.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Friday
Comment=Your week, planned
Exec=/opt/friday/open %u
Icon=/opt/friday/friday.png
Terminal=false
Categories=Office;Calendar;
MimeType=x-scheme-handler/friday;
StartupWMClass=friday
EOF
chmod 0644 "$FILES/usr/share/applications/friday.desktop"
ABOUT="Friday plans your week around your classes, deadlines and life. It runs on this computer, and what you plan
stays on it."

echo "==> Making the .deb"
DEB="$WORK/deb"
mkdir -p "$DEB/DEBIAN"
cp -al "$FILES/." "$DEB/"
cat > "$DEB/DEBIAN/control" <<EOF
Package: friday-planner
Version: $VERSION
Architecture: amd64
Maintainer: Friday <https://friday-scheduler.com>
Homepage: https://friday-scheduler.com
Section: utils
Priority: optional
Installed-Size: $(du -sk "$FILES" | cut -f1)
Depends: libc6 (>= 2.28), systemd, xdg-utils, libgtk-3-0t64 | libgtk-3-0, libnss3, libnotify4, libgbm1, libasound2t64 | libasound2, libxss1, libxtst6, libatspi2.0-0t64 | libatspi2.0-0, libnotify-bin
Recommends: python3-gi, gir1.2-ecal-2.0, poppler-utils
Description: your week, planned
$(printf '%s\n' "$ABOUT" | sed 's/^/ /')
EOF
printf '#!/bin/sh\n[ "$1" = configure ] || exit 0\n' | cat - <(tail -n +2 "$REPO/Linux/package/installed") > "$DEB/DEBIAN/postinst"
printf '#!/bin/sh\n[ "$1" = remove ] || exit 0\n' | cat - <(tail -n +2 "$REPO/Linux/package/removing") > "$DEB/DEBIAN/prerm"
chmod 0755 "$DEB/DEBIAN/postinst" "$DEB/DEBIAN/prerm"
dpkg-deb --root-owner-group -Znone --build "$DEB" "$OUT/friday_${VERSION}_amd64.deb" >/dev/null  # packed already

echo "==> Making the .rpm"
cat > "$WORK/friday.spec" <<EOF
Name: friday-planner
Version: $VERSION
Release: 1
Summary: Your week, planned
License: See https://friday-scheduler.com
URL: https://friday-scheduler.com
BuildArch: x86_64
Requires: systemd, xdg-utils, tar, gzip, util-linux, /usr/bin/notify-send
Requires: libgtk-3.so.0()(64bit), libnss3.so()(64bit), libnotify.so.4()(64bit), libgbm.so.1()(64bit)
Requires: libasound.so.2()(64bit), libXtst.so.6()(64bit), libatspi.so.0()(64bit)
Recommends: python3-gobject, evolution-data-server, /usr/bin/pdftotext
AutoReqProv: no
%global _binary_payload w0.gzdio
%description
$ABOUT
%install
cp -a /files/. %{buildroot}/
%post
$(tail -n +2 "$REPO/Linux/package/installed" | sed 's/^exit 0$//')
%preun
[ "\$1" = 0 ] || exit 0
$(tail -n +2 "$REPO/Linux/package/removing" | sed 's/^exit 0$//')
%files
%defattr(-,root,root)
/opt/friday
/usr/share/applications/friday.desktop
EOF
mkdir -p "$WORK/rpm"
podman run --rm -v "$FILES:/files:ro" -v "$WORK/friday.spec:/friday.spec:ro" -v "$WORK/rpm:/out" docker.io/library/fedora:41 \
  sh -c 'dnf -q -y install rpm-build >/dev/null 2>&1 && rpmbuild -bb --define "_rpmdir /out" /friday.spec' >"$WORK/rpm.txt" 2>&1 \
  || { tail -20 "$WORK/rpm.txt" >&2; exit 1; }
mv "$WORK"/rpm/x86_64/*.rpm "$OUT/friday-$VERSION.x86_64.rpm"
(cd "$OUT" && for f in "friday_${VERSION}_amd64.deb" "friday-$VERSION.x86_64.rpm"; do sha256sum "$f" > "$f.sha256"; done)
ls -la "$OUT" | awk '/deb$|rpm$/ {printf "    %d MB %s\n", $5/1e6, $NF}'
