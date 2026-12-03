#!/usr/bin/env bash
#usage: ./marker_chunks.sh file.pdf [chunk_size] [pause_seconds]
#example: ./marker_chunks.sh book.pdf 5 90
#set FORCE_OCR=0 to skip --force_ocr (faster, cooler, worse inline math)

set -euo pipefail

#args
pdf="${1:?usage: $0 file.pdf [chunk_size] [pause_seconds]}"
chunk="${2:-5}"
pause="${3:-60}"
force_ocr="${FORCE_OCR:-1}"

#checks
command -v marker_single >/dev/null || { echo "marker_single not found (pipx ensurepath?)"; exit 1; }
py="$(dirname "$(readlink -f "$(command -v marker_single)")")/python"
[ -x "$py" ] || { echo "marker venv python not found: $py"; exit 1; }
command -v pdfinfo >/dev/null || { echo "pdfinfo not found: install poppler"; exit 1; }
[ -f "$pdf" ] || { echo "file not found: $pdf"; exit 1; }

export HF_HUB_DISABLE_TELEMETRY=1

#paths
base="$(basename "$pdf" .pdf)"
root="${base}_marker"
chunks="$root/chunks"
final="$root/final"
mkdir -p "$chunks" "$final"

#page count
pages="$(pdfinfo "$pdf" | awk '/^Pages:/ {print $2}')"
echo "$pdf has $pages pages, chunk size $chunk"

#convert chunk by chunk in one Python worker, so the models load once per run instead of once per chunk
#the worker restarts (exit 75) when its memory grows more than MD_CHUNK_GROWTH_MB, finished chunks are skipped so it resumes
worker="$(mktemp)"
trap 'rm -f "$worker"' EXIT
cat > "$worker" <<'PY'
import gc, glob, os, signal, sys, time
signal.signal(signal.SIGINT, lambda *_: sys.exit(130))
pdf, chunks = sys.argv[1], sys.argv[2]
pages, size, pause = int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5])
force_ocr = sys.argv[6] == "1"
growth_mb = int(os.environ.get("MD_CHUNK_GROWTH_MB", "750"))
base = os.path.splitext(os.path.basename(pdf))[0]

import marker.models
import marker.scripts.convert_single as cs

_real = marker.models.create_model_dict
_cache = {}
def cached(*a, **k):
    if "m" not in _cache:
        _cache["m"] = _real(*a, **k)
    return _cache["m"]
marker.models.create_model_dict = cached
cs.create_model_dict = cached

def rss_mb():
    try:
        import psutil
        return psutil.Process().memory_info().rss / 1048576
    except ImportError:
        pass
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024
    except OSError:
        pass
    return None

def free():
    gc.collect()
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        if hasattr(torch, "mps") and torch.backends.mps.is_available():
            torch.mps.empty_cache()
    except Exception:
        pass

cmd = cs.convert_single_cli
orig_params = list(cmd.params)
baseline = None
start = 0
while start < pages:
    end = min(start + size - 1, pages - 1)
    out = os.path.join(chunks, f"c_{start:04d}")
    if glob.glob(os.path.join(out, "*", "*.md")):
        print(f"chunk {start}-{end} already done, skipping", flush=True)
        start = end + 1
        continue
    print(f"converting pages {start}-{end}", flush=True)
    args = [pdf, "--output_dir", out, "--page_range", f"{start}-{end}"]
    if force_ocr:
        args.append("--force_ocr")
    if os.environ.get("MD_PAGES", "1") != "0":
        args += ["--MarkdownRenderer_paginate_output", "--keep_pageheader_in_output"]
    cmd.params[:] = orig_params
    with cmd.make_context("marker_single", args) as ctx:
        cmd.invoke(ctx)
    try:
        os.remove(os.path.join(out, base, f"{base}_meta.json"))
    except FileNotFoundError:
        pass
    free()
    last = end + 1 >= pages
    recycle = False
    rss = rss_mb()
    if rss is not None:
        if baseline is None:
            baseline = rss
        elif rss - baseline > growth_mb:
            recycle = True
        print(f"worker memory {rss:.0f} MB (after first chunk {baseline:.0f} MB)", flush=True)
    if not last:
        print(f"cooling down for {pause}s", flush=True)
        time.sleep(pause)
    if recycle and not last:
        print("worker memory grew too much, restarting it", flush=True)
        sys.exit(75)
    start = end + 1
PY

while :; do
  rc=0
  "$py" "$worker" "$pdf" "$chunks" "$pages" "$chunk" "$pause" "$force_ocr" || rc=$?
  [ "$rc" = 75 ] && continue
  [ "$rc" = 0 ] && break
  exit "$rc"
done

#merge in page order with blank lines between chunks, page separators become printed page numbers
merged="$final/$base.md"
"$py" - "$HOME/.local/share/marker-tools" "$pdf" "$chunks" "$merged" <<'PY'
import glob, os, sys
sys.path.insert(0, sys.argv[1])
from md_book import PAGE_SEP, page_label_fn, page_marks
import md_headers
pdf, chunks, merged = sys.argv[2:5]
first = os.environ.get("MD_FIRST_PAGE")
fn = page_label_fn(pdf, int(first) if first else None)
out = []
for d in sorted(glob.glob(os.path.join(chunks, "c_*"))):
    md = sorted(glob.glob(os.path.join(d, "*", "*.md")))[0]
    text = open(md, encoding="utf-8").read()
    start = int(os.path.basename(d)[2:])
    ids = [int(x) for x in PAGE_SEP.findall(text)]
    shift = start if ids and min(ids) < start else 0
    out.append(PAGE_SEP.sub(lambda m: "{%d}%s" % (int(m.group(1)) + shift, "-" * 48), text))
text = md_headers.fix("\n\n".join(out), pdf)
open(merged, "w", encoding="utf-8").write(page_marks(text, fn) + "\n\n")
PY

#fix text glued to a closing $$ at chunk borders
perl -0777 -i -pe 's/(\$\$.+?\$\$)(?=[A-Za-z])/$1\n\n/gs' "$merged"

#fix doubled list markers ('- • text', '1. 1. text') and slide card numbers
"${MD_PY:-python3}" -c 'import sys, pathlib; sys.path.insert(0, sys.argv[1]); from md_book import fix_lists; p = pathlib.Path(sys.argv[2]); p.write_text(fix_lists(p.read_text(encoding="utf-8")), encoding="utf-8")' "$HOME/.local/share/marker-tools" "$merged" || echo "list cleanup skipped"

#collect images (names contain global page numbers, no collisions)
shopt -s nullglob
for img in "$chunks"/c_*/*/*.jpeg "$chunks"/c_*/*/*.jpg "$chunks"/c_*/*/*.png; do cp "$img" "$final"/; done
shopt -u nullglob

#strip logos (images that repeat on several pages), needs numpy + Pillow: md_server.py run sets MD_PY
if [ "${MD_LOGOS:-1}" != "0" ]; then
  "${MD_PY:-python3}" "$HOME/.local/share/marker-tools/md_logos.py" "$final" || echo "logo stripping skipped"
fi

#turn sideways or upside-down images upright, needs tesseract
if [ "${MD_ROTATE:-1}" != "0" ]; then
  "${MD_PY:-python3}" "$HOME/.local/share/marker-tools/md_rotate.py" "$final" || echo "image rotation skipped"
fi

#check that every linked image exists
missing=0
for f in $(grep -o '_page_[0-9]*_[A-Za-z]*_[0-9]*\.\(jpeg\|jpg\|png\)' "$merged" | sort -u); do
  if [ ! -f "$final/$f" ]; then
    echo "missing image: $f"
    missing=1
  fi
done

echo "done: $final"
[ "$missing" = "0" ] && echo "all linked images present"
