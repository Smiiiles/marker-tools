#!/usr/bin/env bash
# shellcheck disable=SC2016
# Usage: .github/release-notes.sh VERSION [--assets ASSET...] > notes.md
# Fills .github/release-notes.md with the "## [VERSION]" section of CHANGELOG.md
# and a Files table from .github/release-files.tsv: all rows, or with --assets only the listed assets.
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION=${1#v}
shift
filter=0
if [ "${1:-}" = --assets ]; then filter=1; shift; fi
CHANGES=$(awk -v v="$VERSION" '
  index($0, "## [" v "]") == 1 { f = 1; next }
  /^## \[/ || /^\[[^]]+\]: / { f = 0 }
  f' CHANGELOG.md | sed -e '/./,$!d' -e :a -e '/^\n*$/{$d;N;ba' -e '}')
if [ -z "$CHANGES" ]; then
  echo "::error::CHANGELOG.md has no '## [$VERSION]' section" >&2
  exit 1
fi
FILES="| File | What it is |
| --- | --- |"
while IFS=$'\t' read -r name desc; do
  [ -n "$name" ] || continue
  keep=1
  if [ $filter = 1 ] && [[ $name != "Source code"* ]]; then
    keep=0
    for a in "$@"; do [ "\`$a\`" = "$name" ] && keep=1; done
  fi
  [ $keep = 1 ] && FILES+=$'\n'"| $name | $desc |"
done < .github/release-files.tsv
shopt -u patsub_replacement 2>/dev/null || true
notes=$(<.github/release-notes.md)
notes=${notes//'$VERSION'/$VERSION}
notes=${notes//'$FILES'/$FILES}
printf '%s\n' "${notes//'$CHANGES'/$CHANGES}"
