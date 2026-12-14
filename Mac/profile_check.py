"""Whether a provisioning profile fits a download of Friday (Mac/sign.sh, C145; 14 Dec, the user: "ok lets do that"):
a Developer ID profile (for every Mac, not some), for this app, its iCloud on Production (as the iPhone app from the
App Store has it), not run out, made with the certificate that signs, and allowing every restricted entitlement the
app asks for. macOS stops an app at launch whose profile doesn't, so a release that doesn't fit is stopped here:

    python3 -I Mac/profile_check.py PROFILE BUNDLE_ID ENTITLEMENTS_PLIST [CERT_SHA1]

Prints each reason it doesn't fit and exits 1; nothing, and 0, when it does. Only the profile's plist is read (it sits
in the clear inside the profile's signature); no key is touched."""

import datetime
import hashlib
import plistlib
import sys
from pathlib import Path

# what a profile must allow: the restricted entitlements (iCloud, push, the app's own id), not the hardened runtime's
RESTRICTED = ("com.apple.developer.", "com.apple.application-identifier")


def read(path: Path) -> dict:
    raw = path.read_bytes()
    start, end = raw.find(b"<?xml"), raw.rfind(b"</plist>")
    if start < 0 or end < 0:
        raise ValueError(f"{path} isn't a provisioning profile")
    return plistlib.loads(raw[start : end + len(b"</plist>")])


def allows(allowed: object, wanted: object) -> bool:
    """Whether the profile's value allows the app's: the same, "*", or for a list, each of it among the profile's."""
    if allowed == "*" or allowed == wanted:
        return True
    pool = allowed if isinstance(allowed, list) else [allowed]
    if "*" in pool:
        return True
    return all(w in pool for w in (wanted if isinstance(wanted, list) else [wanted]))


def problems(profile: dict, bundle: str, wanted: dict, cert_sha1: str | None, now: datetime.datetime) -> list[str]:
    granted = profile.get("Entitlements", {})
    team = (profile.get("TeamIdentifier") or [""])[0]
    out = []
    if "ProvisionedDevices" in profile or not profile.get("ProvisionsAllDevices"):
        out.append("it's a development profile, for some Macs only: a download needs the Developer ID one")
    if granted.get("com.apple.application-identifier") != f"{team}.{bundle}":
        out.append(f"it's for {granted.get('com.apple.application-identifier')}, not {team}.{bundle}")
    if not allows(granted.get("com.apple.developer.icloud-container-environment"), "Production"):
        out.append("its iCloud isn't Production, the iPhone app's from the App Store")
    expires = profile.get("ExpirationDate")
    if not isinstance(expires, datetime.datetime) or expires.replace(tzinfo=datetime.UTC) <= now:
        out.append(f"it ran out ({expires}): run Mac/provision.sh")
    if cert_sha1:
        made_with = {hashlib.sha1(der).hexdigest().upper() for der in profile.get("DeveloperCertificates", [])}  # noqa: S324
        if cert_sha1.upper() not in made_with:
            out.append("it wasn't made with the certificate that signs (renewed?): run Mac/provision.sh")
    for key, value in wanted.items():
        if key.startswith(RESTRICTED) and not allows(granted.get(key), value):
            out.append(f"it doesn't allow {key} = {value!r}")
    return out


def main(argv: list[str]) -> int:
    profile_path, bundle, entitlements = Path(argv[1]), argv[2], Path(argv[3])
    cert = argv[4] if len(argv) > 4 and argv[4] else None
    try:
        profile = read(profile_path)
    except ValueError as unread:
        print(unread)
        return 1
    wanted = plistlib.loads(entitlements.read_bytes())
    said = problems(profile, bundle, wanted, cert, datetime.datetime.now(datetime.UTC))
    print("; ".join(said), end="")
    return 1 if said else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
