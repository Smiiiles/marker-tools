#!/usr/bin/env bash
# md_chandra.sh - OCR pages with Chandra OCR 2 (better at handwriting than Surya).
# usage: md_chandra.sh FILE.pdf [OUTDIR] [PAGES]   PAGES like "1-3,7", counted from 1 (default: all pages)
# MD_CHANDRA_SPLIT=1: one result per page in OUTDIR/p<N>/ (used to splice pages into a Surya result)
# The server runs under md_server.py (MD_SERVER_MODEL=chandra): sized to the machine, restarted if it
# dies, memory-capped, stopped afterwards. Model and slots: CHANDRA_GGUF_MODEL_FILE, CHANDRA_PARALLEL
# (md_bench.py handwriting picks them). Needs the chandra CLI: pipx install chandra-ocr
set -euo pipefail
if [ -f "$HOME/.config/marker/env" ]; then
  while IFS= read -r _l || [ -n "$_l" ]; do
    [[ $_l =~ ^[[:space:]]*(export[[:space:]]+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]] || continue
    _n=${BASH_REMATCH[2]}
    [ -n "${!_n+x}" ] && continue
    eval "export $_n=${BASH_REMATCH[3]}"
  done < "$HOME/.config/marker/env"
fi
die() { echo "md_chandra: $*" >&2; exit 1; }
here="$(cd "$(dirname "$0")" && pwd)"

if [ "${1:-}" = --inner ]; then
  shift
  pdf="$1"; out="$2"; pages="${3:-}"
  api=(--method vllm --vllm-api-base "${SURYA_INFERENCE_URL:?run through md_server.py}" --vllm-model-name chandra)
  par="${SURYA_INFERENCE_PARALLEL:-1}"
  stem="$(basename "$pdf" .pdf)"
  if [ "${MD_CHANDRA_SPLIT:-0}" = 1 ] && [ -n "$pages" ]; then
    todo=()
    for i in $pages; do [ -s "$out/p$i/$stem/$stem.md" ] || todo+=("$i"); done   # a retry skips finished pages
    [ ${#todo[@]} -eq 0 ] && exit 0
    printf '%s\n' "${todo[@]}" | xargs -P "$par" -I{} sh -c 'p="$1"; o="$2"; s="$3"; shift 3; echo ">> page {}"; chandra "$p" "$o/p{}" "$@" --page-range {} >/dev/null 2>&1; [ -s "$o/p{}/$s/$s.md" ] || { echo "md_chandra: no output for page {}" >&2; exit 1; }' _ "$pdf" "$out" "$stem" "${api[@]}"
  else
    args=("$pdf" "$out" "${api[@]}" --max-workers "$par")
    [ -n "$pages" ] && args+=(--page-range "$(echo $pages | tr ' ' ',')")
    chandra "${args[@]}"
    [ -s "$out/$stem/$stem.md" ] || die "chandra wrote no Markdown for $pdf (see the error above)"
  fi
  exit 0
fi

[ $# -ge 1 ] && [ -f "$1" ] || die "usage: md_chandra.sh FILE.pdf [OUTDIR] [PAGES]"
pdf="$(realpath "$1")"; out="${2:-$HOME/Downloads/Marker}"; pages="${3:-}"
command -v chandra >/dev/null || die "chandra CLI missing: pipx install chandra-ocr"
list=""
if [ -n "$pages" ]; then   # chandra 0.3 counts pages from 1, like Marker
  IFS=, read -ra parts <<< "$pages"
  for r in "${parts[@]}"; do
    if [[ "$r" =~ ^([0-9]+)-([0-9]+)$ ]]; then for ((i=BASH_REMATCH[1]; i<=BASH_REMATCH[2]; i++)); do list+="$i "; done
    elif [[ "$r" =~ ^[1-9][0-9]*$ ]]; then list+="$r "
    else die "bad page list (count from 1): $pages"; fi
  done
fi
venvs="$(pipx environment --value PIPX_LOCAL_VENVS 2>/dev/null || echo "$HOME/.local/share/pipx/venvs")"
py="$venvs/marker-pdf/bin/python"
[ -x "$py" ] || die "marker-pdf venv missing: $py"
"$py" "$here/md_server.py" stop >/dev/null 2>&1 || true   # free the GPU from Surya first
mkdir -p "$out"
MD_SERVER_MODEL=chandra MD_HEARTBEAT="${MD_HEARTBEAT:-60}" "$py" "$here/md_server.py" run -- "$here/md_chandra.sh" --inner "$pdf" "$out" "${list% }"
echo ">> done: $out"
