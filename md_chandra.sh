#!/usr/bin/env bash
# md_chandra.sh - OCR pages with Chandra OCR 2 (better at handwriting than Surya) through a local llama-server.
# usage: md_chandra.sh FILE.pdf [OUTDIR] [PAGES]   PAGES like "1-3,7" (default: all pages)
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
args=("$pdf" "$out" --method vllm --vllm-api-base "http://127.0.0.1:$port/v1" --vllm-model-name chandra)
[ -n "$pages" ] && args+=(--page-range "$pages")
chandra "${args[@]}"
echo ">> done: $out"
