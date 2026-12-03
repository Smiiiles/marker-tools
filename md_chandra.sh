#!/usr/bin/env bash
# md_chandra.sh - OCR pages with Chandra OCR 2 (better at handwriting than Surya) through a local llama-server.
# usage: md_chandra.sh FILE.pdf [OUTDIR] [PAGES]   PAGES like "1-3,7", counted from 1 (default: all pages)
# MD_CHANDRA_SPLIT=1: one run per page into OUTDIR/p<N>/ (used to splice pages into a Surya result)
# Needs: llama-server (LLAMA_CPP_BINARY), the marker-pdf pipx venv (for huggingface_hub) and
# the chandra CLI (pipx install chandra-ocr). The model is downloaded once (~6 GB, Q8: Q4 loses detail in handwriting).
set -euo pipefail
[ -f "$HOME/.config/marker/env" ] && source "$HOME/.config/marker/env"
die() { echo "md_chandra: $*" >&2; exit 1; }
[ $# -ge 1 ] && [ -f "$1" ] || die "usage: md_chandra.sh FILE.pdf [OUTDIR] [PAGES]"
pdf="$(realpath "$1")"; out="${2:-$HOME/Downloads/Marker}"; pages="${3:-}"
repo="${CHANDRA_GGUF_REPO:-prithivMLmods/chandra-ocr-2-GGUF}"
mfile="${CHANDRA_GGUF_MODEL_FILE:-chandra-ocr-2.Q8_0.gguf}"
pfile="${CHANDRA_GGUF_MMPROJ_FILE:-chandra-ocr-2.mmproj-f16.gguf}"
port="${CHANDRA_PORT:-18766}"
bin="${LLAMA_CPP_BINARY:-llama-server}"
command -v chandra >/dev/null || die "chandra CLI missing: pipx install chandra-ocr"
command -v "$bin" >/dev/null || [ -x "$bin" ] || die "llama-server not found (set LLAMA_CPP_BINARY)"
venvs="$(pipx environment --value PIPX_LOCAL_VENVS 2>/dev/null || echo "$HOME/.local/share/pipx/venvs")"
py="$venvs/marker-pdf/bin/python"
mapfile -t paths < <("$py" - "$repo" "$mfile" "$pfile" <<'PY'
import sys
from huggingface_hub import hf_hub_download
for f in sys.argv[2:]:
    print(hf_hub_download(repo_id=sys.argv[1], filename=f))
PY
)
[ ${#paths[@]} -eq 2 ] || die "model download failed"
"$py" "$HOME/.local/share/marker-tools/md_server.py" stop >/dev/null 2>&1 || true
log="$HOME/.cache/datalab/chandra-server.log"; mkdir -p "${log%/*}"
"$bin" ${CHANDRA_NGL:+-ngl "$CHANDRA_NGL"} -m "${paths[0]}" --mmproj "${paths[1]}" --host 127.0.0.1 --port "$port" \
  --parallel 1 --ctx-size "${CHANDRA_CTX:-16384}" --alias chandra --jinja \
  --reasoning-format none --chat-template-kwargs '{"enable_thinking":false}' --image-min-tokens 1024 \
  ${CHANDRA_LLAMA_ARGS:-} >"$log" 2>&1 &
srv=$!
trap 'kill $srv 2>/dev/null; wait $srv 2>/dev/null || true' EXIT
echo ">> starting Chandra server (pid $srv)"
for _ in $(seq 1 600); do
  curl -fs "http://127.0.0.1:$port/health" >/dev/null 2>&1 && break
  kill -0 $srv 2>/dev/null || { tail -n 20 "$log" >&2; die "llama-server died during startup"; }
  sleep 1
done
curl -fs "http://127.0.0.1:$port/health" >/dev/null || die "Chandra server not ready, see $log"
grep -m 3 -iE "offloaded|using device|ggml_vulkan: [0-9]" "$log" | sed "s/^/>> /" || true
echo ">> server ready, OCR with Chandra${pages:+ (pages $pages)}"
zero=""   # chandra 0.3 counts pages from 1, like Marker
if [ -n "$pages" ]; then
  list=()
  IFS=, read -ra parts <<< "$pages"
  for r in "${parts[@]}"; do
    if [[ "$r" =~ ^([0-9]+)-([0-9]+)$ ]]; then for ((i=BASH_REMATCH[1]; i<=BASH_REMATCH[2]; i++)); do list+=("$i"); done
    elif [[ "$r" =~ ^[0-9]+$ ]]; then list+=("$r")
    else die "bad page list: $pages"; fi
  done
  for i in "${list[@]}"; do [ "$i" -ge 1 ] || die "pages count from 1: $pages"; zero+="${zero:+,}$i"; done
fi
api=(--method vllm --vllm-api-base "http://127.0.0.1:$port/v1" --vllm-model-name chandra)
if [ "${MD_CHANDRA_SPLIT:-0}" = 1 ] && [ -n "$pages" ]; then
  for i in "${list[@]}"; do
    echo ">> page $i"
    chandra "$pdf" "$out/p$i" "${api[@]}" --page-range "$i"
    ls "$out/p$i"/*/*.md >/dev/null 2>&1 || echo "md_chandra: no output for page $i" >&2
  done
else
  args=("$pdf" "$out" "${api[@]}")
  [ -n "$zero" ] && args+=(--page-range "$zero")
  chandra "${args[@]}"
  stem="$(basename "$pdf" .pdf)"
  [ -s "$out/$stem/$stem.md" ] || die "chandra wrote no Markdown for $pdf (see the error above)"
fi
echo ">> done: $out"
