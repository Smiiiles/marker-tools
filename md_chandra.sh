#!/usr/bin/env bash
# md_chandra.sh - runs md_chandra.py with the marker-pdf venv's Python (see md_chandra.py).
# usage: md_chandra.sh FILE.pdf [OUTDIR] [PAGES]
set -euo pipefail
venvs="$(pipx environment --value PIPX_LOCAL_VENVS 2>/dev/null || echo "$HOME/.local/share/pipx/venvs")"
py="$venvs/marker-pdf/bin/python"
[ -x "$py" ] || { echo "md_chandra: marker-pdf venv missing: $py" >&2; exit 1; }
exec "$py" "$(cd "$(dirname "$0")" && pwd)/md_chandra.py" "$@"
