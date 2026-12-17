#!/usr/bin/env bash
set -euo pipefail

root=${1:?Usage: add-debian-launcher.sh PACKAGE_ROOT}
test -x "$root/opt/cadoodle/bin/CaDoodle"
mkdir -p "$root/usr/bin"
ln -s ../../opt/cadoodle/bin/CaDoodle "$root/usr/bin/cadoodle"
