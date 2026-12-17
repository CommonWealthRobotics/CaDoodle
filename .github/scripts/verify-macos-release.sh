#!/usr/bin/env bash
# Tagged-release gate; checks the shipped image without modifying or launching the app.
set -euo pipefail

if [[ $# -ne 2 || -z $2 ]]; then
    echo "Usage: $0 DMG VERSION" >&2
    exit 2
fi
if [[ ! -f $1 ]]; then
    echo "Disk image not found: $1" >&2
    exit 1
fi

mountpoint=$(mktemp -d "${TMPDIR:?Temporary directory is required}/cadoodle-release.XXXXXX")
cleanup() {
    local status=$?
    trap - EXIT
    hdiutil detach "$mountpoint" || status=1
    # rmdir cannot remove a mounted image's contents, even if detach fails.
    rmdir "$mountpoint" || status=1
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

hdiutil attach "$1" -readonly -nobrowse -noautoopen -mountpoint "$mountpoint"
app="$mountpoint/CaDoodle.app"
python3 - "$app/Contents/Info.plist" "$2" <<'PY'
import plistlib
import sys

with open(sys.argv[1], "rb") as file:
    info = plistlib.load(file)
if not isinstance(info, dict) or info.get("CFBundleIdentifier") != "com.commonwealthrobotics.cadoodle":
    sys.exit("Release bundle identifier does not match com.commonwealthrobotics.cadoodle")
if info.get("CFBundleShortVersionString") != sys.argv[2]:
    sys.exit(f"Release bundle version does not match {sys.argv[2]!r}")
PY

# Pin only the outer identity; nested code still undergoes strict integrity checks.
requirement='=anchor apple generic and certificate 1[field.1.2.840.113635.100.6.2.6] exists and certificate leaf[field.1.2.840.113635.100.6.1.13] exists and certificate leaf[subject.OU]="HWP9CM2X42" and (identifier "com.commonwealthrobotics.cadoodle")'
codesign --verify --all-architectures --deep --strict "$app"
codesign --verify --all-architectures --strict -R "$requirement" "$app"
codesign --verify --check-notarization -R=notarized "$app"

python3 - "$app" <<'PY'
import plistlib
import subprocess
import sys

status = subprocess.run(["spctl", "--status"], capture_output=True, text=True)
stdout, stderr = status.stdout.strip(), status.stderr.strip()
disabled = (stdout == "assessments disabled" and not stderr) or (
    stderr == "assessments disabled" and not stdout
)
if disabled and status.returncode in (0, 1):
    print("Gatekeeper assessments disabled; signature, identity and notarization verified")
    sys.exit(0)
if status.returncode != 0 or stdout != "assessments enabled" or stderr:
    sys.exit(f"Unknown or unavailable Gatekeeper status: {status.returncode}; {stdout!r}; {stderr!r}")

assessment = subprocess.run(
    ["spctl", "--assess", "--type", "execute", "--ignore-cache", "--no-cache", "--raw", sys.argv[1]],
    stdout=subprocess.PIPE,
)
if assessment.returncode != 0:
    sys.exit("Gatekeeper assessment failed")
try:
    policy = plistlib.loads(assessment.stdout)
except (ValueError, plistlib.InvalidFileException) as error:
    sys.exit(f"Invalid Gatekeeper assessment: {error}")
if not isinstance(policy, dict) or policy.get("assessment:verdict") is not True:
    sys.exit("Gatekeeper did not affirmatively accept the app")
authority = policy.get("assessment:authority")
if not isinstance(authority, dict):
    sys.exit("Gatekeeper assessment has no authority")
source = authority.get("assessment:authority:source")
if not isinstance(source, str) or not source:
    sys.exit("Gatekeeper assessment has no authority source")
for data, key in ((policy, "assessment:override"), (authority, "assessment:authority:override")):
    if key in data and data[key] is not False:
        sys.exit("Gatekeeper assessment contains an override or an invalid override value")
PY

echo "Verified CaDoodle macOS release $2"
