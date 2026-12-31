#!/usr/bin/env bash
# Checks a release tag and prints which names the images get, for the publish workflow.
# Usage: release-tags.sh vX.Y.Z[-suffix] owner/repository
set -euo pipefail
cd "$(dirname "$0")/.."

tag=${1:?tag missing} repository=${2:?repository missing}
fail() { echo "::error::$1" >&2; exit 1; }

[[ $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.]+)?$ ]] || fail "Tag '$tag' is not vX.Y.Z or vX.Y.Z-suffix."
version=${tag#v}
# The image must report the version it is published under
app=$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' app/config.py)
[[ $version == "$app" ]] || fail "Tag version '$version' does not match '$app' in app/config.py."
grep -qx "Version $version" CHANGELOG.md || fail "CHANGELOG.md has no section 'Version $version'."

# Neither a suffix nor a 0.x version may move latest. The rolling dev follows 0.x and -dev
case $version in
  *-dev|*-dev.*) names="$version dev" prerelease=true ;;
  *-*)           names=$version prerelease=true ;;
  0.*)           names="$version dev" prerelease=true ;;
  *)             names="$version latest" prerelease=false ;;
esac
echo "version=$version"
echo "names=$names"
echo "prerelease=$prerelease"
echo "image=ghcr.io/$(tr '[:upper:]' '[:lower:]' <<< "$repository")"
