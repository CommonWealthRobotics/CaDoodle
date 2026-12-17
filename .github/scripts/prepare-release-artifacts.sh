#!/usr/bin/env bash
set -euo pipefail

tag=${1:?Usage: prepare-release-artifacts.sh RELEASE_TAG}
if [[ ! "$tag" =~ ^v?[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "ArtCraft artifact names require a numeric major.minor.patch tag (optional v prefix)." >&2
  exit 1
fi
version=$(printf '%s' "$tag" | sed -E 's/^v//; s/(^|\.)0+([0-9])/\1\2/g')

originals=(
  CaDoodle-Linux-arm64.AppImage
  CaDoodle-Linux-arm64.deb
  CaDoodle-Linux-x86_64.AppImage
  CaDoodle-Linux-x86_64.deb
  CaDoodle-Windows-System-x86_64.exe
  CaDoodle-Windows-x86_64.exe
  CaDoodle-Windows-x86_64.zip
  CaDoodle-MacOS-x86_64.dmg
  CaDoodle-MacOS-arm64.dmg
  CaDoodle-Linux-arm64-bookworm.AppImage
  CaDoodle-Linux-arm64-bookworm.deb
)
for file in "${originals[@]}"; do
  if [[ ! -f "$file" ]]; then
    echo "Missing release artifact: $file" >&2
    exit 1
  fi
done

artcraft=()
copy_for_artcraft() {
  local target="cadoodle-$version-$2"
  cp -- "$1" "$target"
  artcraft+=("$target")
}
copy_for_artcraft CaDoodle-Linux-arm64.AppImage linux-aarch64.AppImage
copy_for_artcraft CaDoodle-Linux-arm64.deb linux-aarch64.deb
copy_for_artcraft CaDoodle-Linux-x86_64.AppImage linux-x86_64.AppImage
copy_for_artcraft CaDoodle-Linux-x86_64.deb linux-x86_64.deb
copy_for_artcraft CaDoodle-MacOS-arm64.dmg macos-arm64.dmg
copy_for_artcraft CaDoodle-MacOS-x86_64.dmg macos-x86_64.dmg
copy_for_artcraft CaDoodle-Windows-x86_64.zip windows-x64-portable.zip

sha256sum "${originals[@]}" "${artcraft[@]}" > SHA256SUMS.txt
