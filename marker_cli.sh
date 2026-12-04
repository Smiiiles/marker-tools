#!/usr/bin/env bash
set -euo pipefail
if [ -f "$HOME/.config/marker/env" ]; then
  while IFS= read -r _l || [ -n "$_l" ]; do
    [[ $_l =~ ^[[:space:]]*(export[[:space:]]+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]] || continue
    _n=${BASH_REMATCH[2]}
    [ -n "${!_n+x}" ] && continue
    eval "export $_n=${BASH_REMATCH[3]}"
  done < "$HOME/.config/marker/env"
fi
venvs="$(pipx environment --value PIPX_LOCAL_VENVS 2>/dev/null || echo "$HOME/.local/share/pipx/venvs")"
py="$venvs/marker-pdf/bin/python"
tools="$HOME/.local/share/marker-tools"
srv="$tools/md_server.py"
default_out="$HOME/Downloads/Marker"
out="$default_out"

usage() {
  cat <<'USAGE'
marker - convert PDFs, images and folders of page images to Markdown (local, Marker + Surya)

usage:
  marker [options] FILE [FILE ...] [-- extra Marker options]
  marker book [book options] FOLDER [FOLDER ...]
  marker bench FOLDER [SLOTS] [ROUNDS] [fresh]

Output: ~/Downloads/Marker/<name>/<name>.md plus images.
Every input is checked before llama-server starts. With several files the
server stays up between them and stops at the end.

file options:
  OCR is ON by default. Keep it for lectures, slides, scans, photos and
  anything with math, even when the PDF already has selectable text.
  --no-ocr         turn OCR off and use the PDF's own text layer. About 6x
                   faster. Only for plain text PDFs made on a computer
                   (invoices, receipts, web pages saved as PDF).
  --pages RANGE    only these pages, 0-based: "0-4" or "0,5-10"
  --no-pages       no page numbers. By default every page starts with
                   **[s. N]**: a PDF's own page labels if it has them, else
                   1, 2, 3 ...; an image named with a number from 1 to 10000
                   (s. 85.png, IMG_0085.png) gets that number
  --first-page N   number a PDF from N (a book excerpt starting on page 327),
                   instead of its own page labels
  --no-images      do not extract images
  --headers        keep running page headers and footers
  --out DIR        output folder instead of ~/Downloads/Marker
  --               pass everything after this straight to Marker

book mode (one Markdown book from folders of page images):
  FOLDER is one part (a chapter) or a parent folder whose subfolders are the parts.
  Parts are ordered automatically: cover, front matter, chapters, back matter.
  Finished parts are skipped on a rerun.
  --name NAME      book name (default: the folder name, or the parent folder
                   of the first FOLDER when several are given)
  --dry            only print the detected order, convert nothing

bench (dial in the best slot count for this machine, run once per machine):
  FOLDER   folder of page images, at least as many pages as the largest slot count
  SLOTS    slot counts to compare, for example 4,6,8 (default 4,8)
  ROUNDS   runs per slot count (default 1, use 3 before trusting a gap under 5%)
  fresh    ignore saved results and start over
  Run it plugged in. It resumes after a crash or Ctrl-C and prints the pick.
  The pick is saved as MD_MAX_SLOTS in ~/.config/marker/env (MD_BENCH_SAVE=0 only prints it)

general:
  --eco            power-save: half the parallel slots, half the CPU threads
  -h, --help       show this help
  --marker-help    list every extra Marker option (very long)

examples:
  marker ~/Downloads/lecture.pdf
  marker --no-ocr ~/Downloads/invoice.pdf
  marker --pages 0-9 a.pdf b.pdf
  marker a.pdf -- --MarkdownRenderer_html_tables_in_markdown
  marker book ~/Downloads/scans
  marker book --dry ~/Downloads/scans
  marker book --name history ~/Downloads/scans/foreword ~/Downloads/scans/chapter1
  marker bench ~/Downloads/scans/chapter1 4,6,8

Environment variables (MD_MAX_SLOTS, MD_PROFILE, MD_LOGOS, FORCE_OCR and more):
see "Tuning" in README.md.
USAGE
}

die() { echo "marker: $*" >&2; exit 1; }

if [ "${1:-}" = "bench" ]; then
  shift
  exec "$py" "$tools/md_bench.py" "$@"
fi

mode=convert
if [ "${1:-}" = "book" ]; then mode=book; shift; fi
ocr="${FORCE_OCR:-1}"
name=""
dry=0
file_opts=0
flags=()
inputs=()
while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --marker-help) exec marker_single --help ;;
    --no-ocr) ocr=0; file_opts=1 ;;
    --pages) [ $# -ge 2 ] || die "--pages needs a range"; flags+=(--page_range "$2"); file_opts=1; shift ;;
    --paginate) ;;
    --no-pages) export MD_PAGES=0 ;;
    --first-page) [ $# -ge 2 ] && [[ "$2" =~ ^[0-9]+$ ]] || die "--first-page needs a page number"; export MD_FIRST_PAGE="$2"; file_opts=1; shift ;;
    --no-images) flags+=(--MarkdownRenderer_extract_images False); file_opts=1 ;;
    --headers) export MD_HEADERS=1; flags+=(--keep_pagefooter_in_output); file_opts=1 ;;
    --out) [ $# -ge 2 ] || die "--out needs a folder"; out="$2"; file_opts=1; shift ;;
    --name) [ $# -ge 2 ] || die "--name needs a name"; name="$2"; shift ;;
    --dry) dry=1 ;;
    --eco) export MD_PROFILE=eco ;;
    --) shift; flags+=("$@"); file_opts=1; break ;;
    -*) die "unknown option: $1 (see marker --help)" ;;
    *) inputs+=("$1") ;;
  esac
  shift
done

if [ ${#inputs[@]} -eq 0 ]; then usage >&2; exit 1; fi

if [ "$mode" = book ]; then
  [ "$file_opts" = 0 ] || die "file options do not work with marker book"
  paths=()
  for d in "${inputs[@]}"; do
    [ -d "$d" ] || die "not a folder: $d"
    paths+=("$(cd "$d" && pwd)")
  done
  if [ -z "$name" ]; then
    if [ ${#paths[@]} -eq 1 ]; then name="$(basename "${paths[0]}")"; else name="$(basename "$(dirname "${paths[0]}")")"; fi
  fi
  if [ "$dry" = 1 ]; then
    DRY_RUN=1 exec "$py" "$tools/md_book.py" "$name" "${paths[@]}"
  fi
  exec "$py" "$srv" run -- "$py" "$tools/md_book.py" "$name" "${paths[@]}"
fi

[ -z "$name" ] && [ "$dry" = 0 ] || die "--name and --dry only work with marker book"
files=()
for f in "${inputs[@]}"; do
  [ -f "$f" ] || die "no such file: $f"
  files+=("$(cd "$(dirname "$f")" && pwd)/$(basename "$f")")
done
mkdir -p "$out"
out="$(cd "$out" && pwd)"
if [ "$ocr" = 1 ]; then flags=(--force_ocr ${flags[@]+"${flags[@]}"}); fi
if [ "${MD_PAGES:-1}" != 0 ]; then flags+=(--MarkdownRenderer_paginate_output); fi
trap '"$py" "$srv" stop >/dev/null 2>&1 || true' EXIT
failed=()
for f in "${files[@]}"; do
  echo ">> $f"
  rc=0
  MD_SERVER_KEEP=1 "$py" "$srv" run -- marker_single "$f" --output_dir "$out" ${flags[@]+"${flags[@]}"} || rc=$?
  [ "$rc" = 130 ] && exit 130
  [ "$rc" = 0 ] || failed+=("$f")
done
if [ ${#failed[@]} -gt 0 ]; then
  echo "marker: ${#failed[@]} of ${#files[@]} files failed:" >&2
  printf '   %s\n' "${failed[@]}" >&2
  exit 1
fi
