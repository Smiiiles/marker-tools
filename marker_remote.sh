#!/usr/bin/env bash
set -euo pipefail
if ((BASH_VERSINFO[0] * 100 + BASH_VERSINFO[1] < 404)); then
  echo "marker: needs bash 4.4 or newer, this is $BASH_VERSION (macOS: brew install bash, then open a new terminal)" >&2
  exit 1
fi
if [ -f "$HOME/.config/marker/env" ]; then
  while IFS= read -r _l || [ -n "$_l" ]; do
    [[ $_l =~ ^[[:space:]]*(export[[:space:]]+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]] || continue
    _n=${BASH_REMATCH[2]}
    [ -n "${!_n+x}" ] && continue
    eval "export $_n=${BASH_REMATCH[3]}"
  done < "$HOME/.config/marker/env"
fi
SERVER="${MARKER_SERVER:-}"
SHARE="${MARKER_SHARE:-}"
RBIN="${MARKER_REMOTE_BIN:-marker}"
TOOLS="$HOME/.local/share/marker-tools"
SRC="${MARKER_SRC:-$HOME/.local/src/marker-tools}"
DOC="$SRC/README.md"
LOCAL="${MARKER_LOCAL_BIN:-$TOOLS/marker_cli.sh}"
out="$HOME/Downloads/Marker"
die() { echo "marker: $*" >&2; exit 1; }
share_ok() {
  # an x-systemd.automount share only mounts when something reads inside it; test -w alone never triggers it
  timeout 15 ls "$SHARE/" >/dev/null 2>&1 && test -w "$SHARE"
}
pkg_ver() { "$(venv_py)" -c 'import importlib.metadata as m, sys; print(m.version(sys.argv[1]))' "$1" 2>/dev/null || echo 0; }
newer() { [ "$1" != "$2" ] && [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -n 1)" = "$2" ]; }
pypi_ver() { curl -fsS --max-time 4 "https://pypi.org/pypi/$1/json" 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["info"]["version"])' 2>/dev/null; }
update_hint() {
  # at most once a day: tell when marker-pdf or surya-ocr has a newer release (never installs anything by itself)
  [ "${MARKER_UPDATE_CHECK:-1}" = 1 ] || return 0
  local stamp="$HOME/.cache/marker-tools/update-check" p have want msg=""
  [ -f "$stamp" ] && [ $(( $(date +%s) - $(date -r "$stamp" +%s) )) -lt 86400 ] && { cat "$stamp" >&2; return 0; }
  mkdir -p "${stamp%/*}"
  for p in marker-pdf surya-ocr; do
    have="$(pkg_ver "$p")"; want="$(pypi_ver "$p")"
    [ -n "$want" ] && newer "$have" "$want" && msg+=">> update available: $p $have -> $want (run: marker update)"$'\n'
  done
  printf '%s' "$msg" > "$stamp"; printf '%s' "$msg" >&2
}
do_update() {
  echo "marker update"
  if [ -d "$SRC/.git" ]; then git -C "$SRC" pull --ff-only || echo "git pull failed, using the repo as it is"; fi
  install_scripts
  local mb sb
  mb="$(pkg_ver marker-pdf)"; sb="$(pkg_ver surya-ocr)"
  pipx unpin marker-pdf >/dev/null 2>&1 || true
  pipx upgrade marker-pdf --pip-args='--upgrade-strategy eager' || echo "pipx upgrade failed"
  pipx pin marker-pdf >/dev/null 2>&1 || true
  echo "marker-pdf $mb -> $(pkg_ver marker-pdf), surya-ocr $sb -> $(pkg_ver surya-ocr)"
  rm -f "$HOME/.cache/marker-tools/update-check"
  "$(venv_py)" "$TOOLS/md_server.py" stop >/dev/null 2>&1 || true
  if [ "${1:-}" != --here ] && [ -n "$SERVER" ] && ssh -o BatchMode=yes -o ConnectTimeout=3 "$SERVER" true 2>/dev/null; then
    echo ">> updating $SERVER too"
    ssh -t "$SERVER" "\$HOME/.local/share/marker-tools/marker_remote.sh update --here" || echo "update on $SERVER failed: run marker update there"
  fi
}
venv_py() {
  local v
  v="$(pipx environment --value PIPX_LOCAL_VENVS 2>/dev/null || echo "$HOME/.local/share/pipx/venvs")"
  echo "$v/marker-pdf/bin/python"
}

install_scripts() {
  [ -f "$SRC/marker_remote.sh" ] || die "repo not found: $SRC (git clone https://github.com/Smiiiles/marker-tools there, or set MARKER_SRC)"
  python3 - "$SRC" <<'PY'
import os, re, sys, tempfile
from pathlib import Path
src = Path(sys.argv[1]).expanduser()
home = Path.home()
tools = home / ".local/share/marker-tools"
names = sorted(f.name for f in src.iterdir() if re.fullmatch(r"(marker_.+\.sh|md_.+\.(py|sh))", f.name))
found = {n: (src / n).read_text(encoding="utf-8")[:-1] for n in names if (src / n).is_file()}
tools.mkdir(parents=True, exist_ok=True)
for name in names:
    if name not in found:
        print("MISSING in repo:", name)
        continue
    dest = tools / name
    fd, tmp = tempfile.mkstemp(dir=tools)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(found[name] + "\n")
    os.chmod(tmp, 0o755 if dest.suffix in ("", ".sh") else 0o644)
    os.replace(tmp, dest)
    print("wrote", dest)
bench = src / "bench"
if bench.is_dir():
    (tools / "bench").mkdir(exist_ok=True)
    for f in bench.iterdir():
        if f.is_file() and f.suffix in (".pdf", ".txt", ".py"):
            (tools / "bench" / f.name).write_bytes(f.read_bytes())
            print("wrote", tools / "bench" / f.name)
link = home / ".local/bin/marker"
link.parent.mkdir(parents=True, exist_ok=True)
if link.is_symlink() or link.exists():
    link.unlink()
link.symlink_to(tools / "marker_remote.sh")
print("linked", link, "->", tools / "marker_remote.sh")
PY
}

do_check() {
  local fail=0 py s got want
  ok() { echo "  ok    $*"; }
  bad() { echo "  FAIL  $*"; fail=1; }
  warn() { echo "  warn  $*"; }
  echo "marker check"
  if [ -f "$SRC/marker_remote.sh" ]; then ok "repo: $SRC"; else warn "repo not found: $SRC (marker repair needs it, or set MARKER_SRC)"; fi
  for s in marker_cli.sh marker_remote.sh marker_chunks.sh md_server.py md_book.py md_logos.py md_bench.py md_rotate.py md_headers.py; do
    [ -f "$TOOLS/$s" ] || bad "missing script: $TOOLS/$s"
  done
  if [ -f "$SRC/marker_remote.sh" ]; then
    got="$(python3 - "$SRC" "$TOOLS" <<'PY'
import re, sys
from pathlib import Path
src = Path(sys.argv[1])
found = {n: (src / n).read_text(encoding="utf-8")[:-1] for n in ["marker_cli.sh", "marker_remote.sh", "marker_chunks.sh", "md_server.py", "md_book.py", "md_logos.py", "md_bench.py", "md_rotate.py", "md_headers.py", "md_chandra.sh", "md_svfix.py"] if (src / n).is_file()}
for name, code in found.items():
    p = Path(sys.argv[2]) / name
    if p.exists() and p.read_text(encoding="utf-8") != code + "\n":
        print(name)
PY
)"
    if [ -n "$got" ]; then warn "differs from the repo: $(echo $got) (git pull, then marker repair)"; else ok "scripts match the repo"; fi
  fi
  if [ -e "$TOOLS/marker_remote.sh" ] && [ "$(readlink -f "$HOME/.local/bin/marker" 2>/dev/null)" = "$(readlink -f "$TOOLS/marker_remote.sh")" ]; then ok "marker -> marker_remote.sh"
  else bad "~/.local/bin/marker does not point to marker_remote.sh (a pipx upgrade or reinstall puts Marker's own command back)"; fi
  py="$(venv_py)"
  if [ -x "$py" ]; then
    ok "marker-pdf venv: $py"
    got="$("$py" -c 'import importlib.metadata as m; print(m.version("marker-pdf"), m.version("surya-ocr"))' 2>/dev/null || echo "? ?")"
    want=""
    [ -f "$DOC" ] && want="$(grep -o 'marker-pdf [0-9.]*`, `surya-ocr [0-9.]*' "$DOC" | head -n 1 | sed 's/`, `/ /; s/marker-pdf //; s/surya-ocr //')"
    if [ -z "$want" ]; then ok "installed marker-pdf/surya-ocr: $got"
    elif [ "$got" = "$want" ]; then ok "versions match the README: marker-pdf/surya-ocr $got"
    elif [[ "$got" = *\?* ]]; then bad "could not read the marker-pdf/surya-ocr versions"
    elif newer "${got% *}" "${want% *}" || newer "${got#* }" "${want#* }"; then warn "marker-pdf/surya-ocr $got is older than the tested $want (run: marker update)"
    else ok "marker-pdf/surya-ocr $got (newer than the tested $want)"; fi
  else
    bad "marker-pdf venv missing: install as in ## Install"
  fi
  command -v marker_single >/dev/null && ok "marker_single found" || bad "marker_single not found (pipx ensurepath?)"
  case "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["main_package"].get("pinned", "?"))' "$(dirname "$(dirname "$(venv_py)")")/pipx_metadata.json" 2>/dev/null || echo "?")" in
    True) ok "marker-pdf pinned (pipx upgrade-all leaves it alone)" ;;
    False) warn "marker-pdf not pinned: pipx upgrade-all would update it (marker repair pins it)" ;;
    *) warn "could not read the pipx pin state" ;;
  esac
  command -v "${LLAMA_CPP_BINARY:-llama-server}" >/dev/null && ok "llama-server found: $(command -v "${LLAMA_CPP_BINARY:-llama-server}")" || bad "llama-server not found (set LLAMA_CPP_BINARY in ~/.config/marker/env)"
  command -v pdfinfo >/dev/null && ok "pdfinfo found (--chunks)" || warn "pdfinfo missing: only needed for --chunks (install poppler)"
  command -v pandoc >/dev/null && ok "pandoc found (--docx, --txt ...)" || echo "  info  pandoc not installed (optional)"
  if [ -n "$SERVER" ]; then
    if [ -n "$SHARE" ] && share_ok; then ok "share writable: $SHARE"; else warn "share not writable or not set: ${SHARE:-unset} (nothing converts until fixed, or use --local)"; fi
    if ssh -o BatchMode=yes -o ConnectTimeout=3 "$SERVER" "test -x $(printf '%q' "$RBIN")" 2>/dev/null; then ok "remote $SERVER answers, $RBIN found"
    else warn "remote $SERVER not reachable or $RBIN missing there (nothing converts until fixed, or use --local)"; fi
  fi
  if [ "$fail" = 0 ]; then echo "all good"
  elif [ "${MARKER_REPAIRED:-0}" = 1 ]; then echo "still broken after the repair: see the FAIL lines above"
  else echo "something is broken: run marker repair"; fi
  return $fail
}

do_repair() {
  echo "marker repair"
  install_scripts
  pipx pin marker-pdf >/dev/null 2>&1 && echo "pinned marker-pdf" || true
  MARKER_SRC="$SRC" exec "$TOOLS/marker_remote.sh" repair-finish
}

bench_sample() {
  local cache="$HOME/.cache/marker-bench" url="https://arxiv.org/pdf/1706.03762v7"
  local pdf="$cache/attention-is-all-you-need-v7.pdf" dir="$cache/pages"
  command -v pdftoppm >/dev/null || die "bench sample needs pdftoppm (poppler)"
  mkdir -p "$cache"
  if [ ! -s "$pdf" ]; then
    echo ">> downloading the bench sample: $url" >&2
    curl -fL --retry 3 -o "$pdf.part" "$url" || die "download failed: $url"
    mv "$pdf.part" "$pdf"
  fi
  head -c 4 "$pdf" | grep -q '%PDF' || { rm -f "$pdf"; die "the download is not a PDF, try again"; }
  if [ ! -f "$dir/.done" ]; then
    rm -rf "$dir"; mkdir -p "$dir"
    echo ">> rendering the sample pages" >&2
    pdftoppm -r 150 -png "$pdf" "$dir/page" || die "pdftoppm failed"
    touch "$dir/.done"
  fi
  echo "$dir"
}

mem_kb() {
  if [ -r /proc/meminfo ]; then awk '/MemTotal/ {print $2}' /proc/meminfo
  else echo $(( $(sysctl -n hw.memsize 2>/dev/null || echo 0) / 1024 )); fi
}

default_slots() {
  local kb="${1:-0}"
  if [ "$kb" -le 0 ] 2>/dev/null; then echo 2,4,6
  elif [ "$kb" -lt 10000000 ]; then echo 1,2,3,4
  elif [ "$kb" -lt 20000000 ]; then echo 2,4,6,8
  else echo 4,6,8,12; fi
}

extra_help() {
  cat <<'USAGE'

wrapper options (remote mode, folders, PDF books):
  --queue          convert several files, or a folder, one at a time, each into
                   its own folder; a failed file does not stop the rest. More
                   than one file needs it; export MARKER_QUEUE=1 in
                   ~/.config/marker/env makes it the default, --no-queue turns
                   it off for one command (--batch is the old name)
  FOLDER           without book: converts every PDF and image directly inside it
  -r, --recursive  also take PDFs and images from subfolders (off by default)
  marker book FOLDER-OF-PDFS
                   convert each PDF and merge them into one .md, in natural
                   number order (name, name1, name2 ... name10); --dry shows the order
  --keep-logos     keep repeated logos (default: they are removed)
  --handwriting    OCR with Chandra OCR 2 instead of Surya: much better at
                   handwriting, slower (runs on the remote machine like any
                   other job); --hw-pages 1-3,7 for only some pages. Split or
                   misread Swedish words are repaired afterwards against a word
                   list and your own notes (md_svfix.py, MD_SVFIX=0 turns it off).
                   Without the flag, PDF pages with no text layer where Surya read
                   mostly non-words are found and re-read with Chandra on their own
                   (md_hw.py; MD_AUTO_HW=0 off, MD_AUTO_HW=dry only lists them)
  --trash          move the source files to the trash after their .md was made
                   (only files that converted; never deletes anything outright)
  --chunks N       convert N pages at a time with a pause in between, for long
                   PDFs on machines with little RAM (always local); --pause S
                   sets the pause in seconds (default 60); resumes after an abort
  --local          never use the remote machine (MARKER_LOCAL=1 does the same)
  marker bench [sample] [SLOTS] [ROUNDS] [fresh]
                   without SLOTS it compares a range picked from the machine's
                   RAM (8 GB: 1,2,3,4, 16 GB: 2,4,6,8, more: 4,6,8,12);
                   without a FOLDER: benchmarks on a public sample (Attention
                   Is All You Need, arXiv 1706.03762v7, 15 pages, downloaded
                   once), so results compare across machines; with a remote
                   machine set up it benchmarks that machine, use
                   marker --local bench ... for this one
  marker check     check the install (scripts, link, versions, server)
  marker update    pull the repo, reinstall the scripts, upgrade marker-pdf and
                   surya-ocr (the OCR model follows surya), then the same on the
                   remote machine; a daily check says when an update is out
                   (MARKER_UPDATE_CHECK=0 turns that off)
  marker repair    reinstall the scripts from the repo, relink marker, pin
                   marker-pdf; if marker itself is broken:
                   ~/.local/share/marker-tools/marker_remote.sh repair
USAGE
  if command -v pandoc >/dev/null; then
    cat <<'USAGE'
  --txt --docx --odt --rtf --html --epub
                   write the result in these formats instead of .md;
                   add --md to keep the .md too; --format docx,txt works too
USAGE
  fi
}

if [ "${1:-}" = --local ]; then export MARKER_LOCAL=1; shift; fi
case "${1:-}" in
  "") exec "$LOCAL" ;;
  -h|--help) "$LOCAL" --help; extra_help; exit 0 ;;
  --marker-help) exec "$LOCAL" "$@" ;;
  bench)
    shift
    if [ "${1:-}" = handwriting ]; then
      shift
      hw=()
      if [ $# -ge 2 ] && [ -f "$1" ] && [ -f "$2" ]; then hw=("$(realpath "$1")" "$(realpath "$2")"); shift 2; fi
      if [ "${MARKER_LOCAL:-0}" = 1 ] || [ -z "$SERVER" ]; then
        exec "$(venv_py)" "$TOOLS/md_hwbench.py" "${hw[@]}" "$@"
      fi
      [ -n "$SHARE" ] && share_ok && ssh -o BatchMode=yes -o ConnectTimeout=3 "$SERVER" true 2>/dev/null \
        || die "$SERVER or $SHARE is not reachable, so this would benchmark the wrong machine. For this machine: marker --local bench handwriting"
      if [ ${#hw[@]} = 2 ]; then
        bjob="$SHARE/.marker/hwbench-$(date +%Y%m%d-%H%M%S)-$$"
        trap 'rm -rf "$bjob"' EXIT
        mkdir -p "$bjob"; cp "${hw[0]}" "${hw[1]}" "$bjob/"
        hw=("$bjob/$(basename "${hw[0]}")" "$bjob/$(basename "${hw[1]}")")
      fi
      echo ">> benchmarking handwriting on $SERVER (marker --local bench handwriting benchmarks this machine)"
      ssh -t "$SERVER" 'p=$(pipx environment --value PIPX_LOCAL_VENVS 2>/dev/null || echo ~/.local/share/pipx/venvs); exec "$p/marker-pdf/bin/python" ~/.local/share/marker-tools/md_hwbench.py '"$(printf '%q ' "${hw[@]}" "$@")"
      exit $? 
    fi
    if [ $# -eq 0 ] || [ "$1" = sample ] || [[ "$1" =~ ^[0-9,]+$ ]]; then
      [ "${1:-}" = sample ] && shift
      dir="$(bench_sample)"
    else
      dir="$1"; shift
      [ -d "$dir" ] || die "not a folder: $dir"
    fi
    remote_bench=0
    if [ "${MARKER_LOCAL:-0}" != 1 ] && [ -n "$SERVER" ]; then remote_bench=1; fi
    if [ $# -eq 0 ] || ! [[ "$1" =~ ^[0-9,]+$ ]]; then
      if [ "$remote_bench" = 1 ]; then kb="$(ssh -o BatchMode=yes -o ConnectTimeout=3 "$SERVER" "awk '/MemTotal/ {print \$2}' /proc/meminfo" 2>/dev/null || echo 0)"
      else kb="$(mem_kb)"; fi
      set -- "$(default_slots "$kb")" "$@"
      echo ">> no slot counts given, comparing $1 slots (pick your own: marker bench 4,6,8)" >&2
    fi
    trap : INT
    if [ "$remote_bench" = 0 ]; then
      rc=0
      "$LOCAL" bench "$dir" "$@" || rc=$?
      [ "$rc" = 0 ] || { "$(venv_py)" "$TOOLS/md_server.py" stop >/dev/null 2>&1 || true; }
      exit $rc
    fi
    [ -n "$SHARE" ] && share_ok && ssh -o BatchMode=yes -o ConnectTimeout=3 "$SERVER" true 2>/dev/null \
      || die "$SERVER or $SHARE is not reachable, so this would benchmark the wrong machine. For this machine: marker --local bench ..."
    if [ "$(realpath "$dir")" = "$(realpath "$HOME/.cache/marker-bench/pages")" ]; then
      rdir="$SHARE/.marker/bench-sample"
      if [ ! -f "$rdir/.done" ]; then rm -rf "$rdir"; mkdir -p "$rdir"; cp -r "$dir/." "$rdir/"; fi
    else
      bjob="$SHARE/.marker/bench-$(date +%Y%m%d-%H%M%S)-$$"
      trap 'rm -rf "$bjob"' EXIT
      mkdir -p "$bjob"; rdir="$bjob/$(basename "$(realpath "$dir")")"; cp -r "$dir" "$rdir"
    fi
    echo ">> benchmarking $SERVER (marker --local bench ... benchmarks this machine)"
    rc=0
    ssh -t "$SERVER" "$(printf '%q ' "$RBIN" bench "$rdir" "$@")" || rc=$?
    if [ "$rc" != 0 ]; then
      ssh -o BatchMode=yes -o ConnectTimeout=3 "$SERVER" 'p=$(pipx environment --value PIPX_LOCAL_VENVS 2>/dev/null || echo ~/.local/share/pipx/venvs); "$p/marker-pdf/bin/python" ~/.local/share/marker-tools/md_server.py stop' >/dev/null 2>&1 || true
    fi
    exit $rc ;;
  check) do_check; exit $? ;;
  repair) do_repair; exit $? ;;
  update) shift; do_update "$@"; exit $? ;;
  repair-finish) install_scripts >/dev/null; export MARKER_REPAIRED=1; do_check; exit $? ;;
esac
[ -x "$LOCAL" ] || die "$LOCAL is missing, run: $TOOLS/marker_remote.sh repair"

force_local=0
[ "${MARKER_LOCAL:-0}" = 1 ] && force_local=1
rec=0
keep=0
trash=0
fmts=()
queue="${MARKER_QUEUE:-0}"
qflag=0
chunks=""
pause=""
hw=0
hwpages=""
dry=0
mode=convert
name=""
mflags=()
inputs=()
rest=()
while [ $# -gt 0 ]; do
  case "$1" in
    --local) force_local=1 ;;
    -r|--recursive) rec=1 ;;
    --keep-logos) keep=1 ;;
    --handwriting) hw=1 ;;
    --hw-pages) [ $# -ge 2 ] || die "--hw-pages needs pages, e.g. 1-3,7"; hw=1; hwpages="$2"; shift ;;
    --trash) trash=1 ;;
    --md|--txt|--docx|--odt|--rtf|--html|--epub) fmts+=("${1#--}") ;;
    --format) [ $# -ge 2 ] || die "--format needs a list, e.g. docx,txt"; IFS=, read -ra fl <<< "$2"; fmts+=("${fl[@]}"); shift ;;
    --queue|--batch) queue=1; qflag=1 ;;
    --no-queue) queue=0 ;;
    --no-pages) export MD_PAGES=0 ;;
    --first-page) [ $# -ge 2 ] && [[ "$2" =~ ^[0-9]+$ ]] || die "--first-page needs a page number"; export MD_FIRST_PAGE="$2"; shift ;;
    --chunks) [ $# -ge 2 ] && [[ "$2" =~ ^[1-9][0-9]*$ ]] || die "--chunks needs a page count, e.g. --chunks 10"; chunks="$2"; shift ;;
    --pause) [ $# -ge 2 ] && [[ "$2" =~ ^[0-9]+$ ]] || die "--pause needs seconds"; pause="$2"; shift ;;
    --dry) dry=1 ;;
    book) if [ ${#inputs[@]} -eq 0 ] && [ "$mode" = convert ]; then mode=book; else inputs+=("$1"); fi ;;
    --out) [ $# -ge 2 ] || die "--out needs a folder"; out="$2"; shift ;;
    --name) [ $# -ge 2 ] || die "--name needs a name"; name="$2"; shift ;;
    --pages) [ $# -ge 2 ] || die "--pages needs a range"; mflags+=("$1" "$2"); shift ;;
    --) rest=("$@"); break ;;
    -*) mflags+=("$1") ;;
    *) inputs+=("$1") ;;
  esac
  shift
done
[ ${#inputs[@]} -gt 0 ] || die "nothing to convert (see marker --help)"
for i in "${inputs[@]}"; do [ -e "$i" ] || die "no such file or folder: $i"; done
[ "$qflag" = 1 ] && [ "$mode" = book ] && die "--queue and book do not go together"
[ "$keep" = 1 ] && export MD_LOGOS=0
for f in ${fmts[@]+"${fmts[@]}"}; do
  case "$f" in md|txt|docx|odt|rtf|html|epub) ;; *) die "unknown format: $f (md, txt, docx, odt, rtf, html, epub)" ;; esac
done
[ ${#fmts[@]} -eq 0 ] || [ "${fmts[*]}" = md ] || command -v pandoc >/dev/null || die "other formats need pandoc: sudo dnf install pandoc"
if [ "$trash" = 1 ]; then
  if command -v gio >/dev/null; then trash_cmd=(gio trash --)
  elif command -v trash-put >/dev/null; then trash_cmd=(trash-put --)
  else die "--trash needs gio or trash-put"; fi
fi

mds=()
done_src=()
finish() {
  local md dir base f ok
  for md in ${mds[@]+"${mds[@]}"}; do
    dir="$(dirname "$md")"; base="$(basename "$md" .md)"; ok=1
    for f in ${fmts[@]+"${fmts[@]}"}; do
      [ "$f" = md ] && continue
      if [ "$f" = txt ]; then (cd "$dir" && pandoc -f markdown -t plain --wrap=none "$base.md" -o "$base.txt")
      elif [ "$f" = html ]; then (cd "$dir" && pandoc -f markdown -s --embed-resources --metadata title="$base" "$base.md" -o "$base.html")
      else (cd "$dir" && pandoc -f markdown "$base.md" -o "$base.$f"); fi \
        && echo ">> wrote $dir/$base.$f" || { echo "marker: $f failed for $md, kept the .md" >&2; ok=0; }
    done
    if [ ${#fmts[@]} -gt 0 ] && [ "$ok" = 1 ] && [[ " ${fmts[*]} " != *" md "* ]]; then
      rm -f "$md" "$dir/${base}_meta.json"
      (shopt -s nullglob nocaseglob; cd "$dir" && rm -f -- *.jpeg *.jpg *.png *.webp *.gif)
    fi
  done
  if [ "$trash" = 1 ] && [ ${#done_src[@]} -gt 0 ]; then
    for f in "${done_src[@]}"; do "${trash_cmd[@]}" "$f" && echo ">> trashed $f"; done
    for f in "${inputs[@]}"; do [ -d "$f" ] && rmdir "$f" 2>/dev/null && echo ">> removed empty folder $f"; done
  fi
  return 0
}

natsort() {
  python3 -c '
import re, sys
items = [x for x in sys.stdin.buffer.read().decode("utf-8", "surrogateescape").split("\0") if x]
def key(p):
    stem = re.sub(r"\.[^./]+$", "", p)
    return [(0, int(t), "") if t.isdigit() else (1, 0, t.lower()) for t in re.split(r"(\d+)", stem)]
sys.stdout.buffer.write("\0".join(sorted(items, key=key)).encode("utf-8", "surrogateescape") + (b"\0" if items else b""))
'
}

collect() {
  shopt -s nullglob nocaseglob globstar
  local a="${1%/}" pre=""
  [ "$rec" = 1 ] && pre="**/"
  local found=("$a"/$pre*.pdf "$a"/$pre*.png "$a"/$pre*.jpg "$a"/$pre*.jpeg "$a"/$pre*.webp "$a"/$pre*.tif "$a"/$pre*.tiff)
  shopt -u nullglob nocaseglob globstar
  [ ${#found[@]} -gt 0 ] && printf '%s\0' "${found[@]}"
  return 0
}

files=()
pdfbook=0
if [ "$mode" = book ]; then
  for i in "${inputs[@]}"; do
    if [ -f "$i" ]; then pdfbook=1; files+=("$i")
    else
      mapfile -d '' got < <(collect "$i" | natsort)
      for g in ${got[@]+"${got[@]}"}; do case "${g,,}" in *.pdf) pdfbook=1 ;; esac; done
      files+=(${got[@]+"${got[@]}"})
    fi
  done
else
  for i in "${inputs[@]}"; do
    if [ -d "$i" ]; then
      mapfile -d '' got < <(collect "$i" | natsort)
      [ ${#got[@]} -gt 0 ] || die "no PDFs or images in $i (add -r for subfolders, or use marker book for folders of page images)"
      files+=("${got[@]}")
    else
      files+=("$i")
    fi
  done
fi

if [ "$mode" = convert ] && [ ${#files[@]} -gt 1 ]; then
  [ "$queue" = 1 ] || die "${#files[@]} files to convert: add --queue to convert them one at a time (or put export MARKER_QUEUE=1 in ~/.config/marker/env)"
  echo ">> queue: ${#files[@]} files, one at a time, each into its own folder"
fi

remote_ok=0
if [ $force_local = 0 ] && [ -n "$SERVER" ] && [ -n "$SHARE" ] \
   && share_ok \
   && ssh -o BatchMode=yes -o ConnectTimeout=3 "$SERVER" true 2>/dev/null; then
  remote_ok=1
elif [ $force_local = 0 ] && [ -n "$SERVER" ]; then
  die "$SERVER or $SHARE is not reachable, nothing converted. To convert on this machine instead: marker --local ..."
fi
update_hint
envp=""
[ "$keep" = 1 ] && envp="MD_LOGOS=0 "
[ "${MD_PAGES:-1}" = 0 ] && envp+="MD_PAGES=0 "
[ -n "${MD_FIRST_PAGE:-}" ] && envp+="MD_FIRST_PAGE=$MD_FIRST_PAGE "

job=""
cleanup() { if [ -n "$job" ]; then rm -rf "$job"; fi; }
trap cleanup EXIT
new_job() {
  job="$SHARE/.marker/$(date +%Y%m%d-%H%M%S)-$$"
  mkdir -p "$job/in" "$job/out"
}

if [ -z "$chunks" ] && [ "${MD_AUTO_CHUNKS:-1}" != 0 ] && [ "$mode" = convert ] && [ "$dry" = 0 ] && [ ${#rest[@]} -eq 0 ] && command -v pdfinfo >/dev/null; then
  auto=1
  for m in ${mflags[@]+"${mflags[@]}"}; do [ "$m" = --no-ocr ] || auto=0; done
  most=0
  for f in "${inputs[@]}"; do
    case "${f,,}" in *.pdf) [ -f "$f" ] || auto=0 ;; *) auto=0 ;; esac
    [ "$auto" = 1 ] || break
    pg="$(pdfinfo "$f" 2>/dev/null | awk '/^Pages:/ {print $2}')"
    [ "${pg:-0}" -gt "$most" ] && most="$pg"
  done
  if [ -r /proc/meminfo ]; then ram_kb="$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)"
  else ram_kb="$(( $(sysctl -n hw.memsize 2>/dev/null || echo 0) / 1024 ))"; fi
  if [ "$auto" = 1 ] && [ "${ram_kb:-0}" -gt 0 ] && [ "${ram_kb:-0}" -le 9437184 ] && [ "$most" -gt 20 ] && [ "$remote_ok" = 0 ]; then
    chunks=10
    echo ">> 9 GB RAM or less and a PDF over 20 pages: converting 10 pages at a time (MD_AUTO_CHUNKS=0 turns this off)" >&2
  elif [ "$auto" = 1 ] && [ "$most" -gt 80 ]; then
    chunks=40
    [ -n "$pause" ] || pause=0
    echo ">> PDF over 80 pages: converting 40 pages at a time, so a crash only loses the current chunk (MD_AUTO_CHUNKS=0 turns this off)" >&2
  fi
fi
[ -n "$pause" ] || pause=60
if [ "$hw" = 1 ]; then
  [ "$mode" = convert ] || die "--handwriting works on PDFs, not with book"
  for f in "${files[@]}"; do
    case "${f,,}" in *.pdf) ;; *) die "--handwriting only takes PDFs: $f" ;; esac
  done
  mkdir -p "$out"
  for f in "${files[@]}"; do
    abs="$(realpath "$f")"; base="$(basename "$abs" .pdf)"
    if [ "$remote_ok" = 1 ]; then
      new_job
      cp -- "$abs" "$job/in/"
      echo ">> Chandra (handwriting) on $SERVER: $base"
      ssh -t "$SERVER" "\$HOME/.local/share/marker-tools/md_chandra.sh $(printf '%q' "$job/in/$(basename "$abs")") $(printf '%q' "$job/out") $(printf '%q' "$hwpages"); rc=\$?; chmod -R a+rwX $(printf '%q' "$job/out") 2>/dev/null; exit \$rc" || echo "marker: Chandra failed for $f" >&2
      [ -d "$job/out/$base" ] && { rm -rf "${out:?}/$base"; cp -r "$job/out/$base" "$out/"; }
      [ "${MD_SVFIX:-1}" = 1 ] && [ -f "$out/$base/$base.md" ] && python3 "$TOOLS/md_svfix.py" "$out/$base/$base.md" || true
      rm -rf "$job"; job=""
    else
      "$TOOLS/md_chandra.sh" "$abs" "$out" "$hwpages" || echo "marker: Chandra failed for $f" >&2
      [ "${MD_SVFIX:-1}" = 1 ] && [ -f "$out/$base/$base.md" ] && python3 "$TOOLS/md_svfix.py" "$out/$base/$base.md" || true
    fi
  done
  echo ">> done: $out"
  exit 0
fi
if [ -n "$chunks" ]; then
  [ "$mode" = convert ] || die "--chunks works on PDFs, not with book"
  [ ${#rest[@]} -eq 0 ] || die "--chunks does not take extra Marker options"
  focr=1
  for m in ${mflags[@]+"${mflags[@]}"}; do
    [ "$m" = --no-ocr ] && { focr=0; continue; }
    die "--chunks only works with --no-ocr from the file options"
  done
  command -v pdfinfo >/dev/null || die "--chunks needs pdfinfo: install poppler"
  py="$(venv_py)"
  [ -x "$py" ] || die "marker-pdf venv missing, run: marker check"
  for f in "${files[@]}"; do
    case "${f,,}" in *.pdf) ;; *) die "--chunks only takes PDFs: $f" ;; esac
  done
  for f in "${files[@]}"; do
    abs="$(realpath "$f")"; base="$(basename "$abs" .pdf)"
    if [ "$remote_ok" = 1 ]; then
      new_job
      cp -- "$abs" "$job/in/"
      rpdf="$job/in/$(basename "$abs")"
      echo ">> converting on $SERVER, $chunks pages at a time (rerun the same command to resume)"
      ssh -t "$SERVER" "p=\$(pipx environment --value PIPX_LOCAL_VENVS 2>/dev/null || echo \$HOME/.local/share/pipx/venvs); t=\$(dirname $(printf '%q' "$RBIN")); w=\$HOME/.cache/marker-chunks/$(printf '%q' "$base"); mkdir -p \"\$w\" && cd \"\$w\" && ${envp}FORCE_OCR=$focr \"\$p/marker-pdf/bin/python\" \"\$t/md_server.py\" run -- \"\$t/marker_chunks.sh\" $(printf '%q' "$rpdf") $chunks $pause && cp -r \"\$w\"/$(printf '%q' "${base}_marker/final") $(printf '%q' "$job/out/$base") && cd && rm -rf \"\$w\"; rc=\$?; chmod -R a+rwX $(printf '%q' "$job/out") 2>/dev/null; exit \$rc" || true
      if [ -f "$job/out/$base/$base.md" ]; then
        mkdir -p "$out"; rm -rf "${out:?}/$base"; cp -r "$job/out/$base" "$out/"
        rm -rf "$job"; job=""
        mds+=("$out/$base/$base.md"); done_src+=("$f")
        continue
      fi
      rm -rf "$job"; job=""
    else
      work="$HOME/.cache/marker-chunks/$base"
      mkdir -p "$work"
      if (cd "$work" && FORCE_OCR="$focr" "$py" "$TOOLS/md_server.py" run -- "$TOOLS/marker_chunks.sh" "$abs" "$chunks" "$pause"); then
        final="$work/${base}_marker/final"
        if [ -f "$final/$base.md" ]; then
          mkdir -p "$out"; rm -rf "${out:?}/$base"; mv "$final" "$out/$base"; rm -rf "$work"
          mds+=("$out/$base/$base.md"); done_src+=("$f")
          continue
        fi
      fi
    fi
    echo "marker: $f failed, rerun the same command to resume" >&2
  done
  finish
  echo ">> done: $out"
  exit 0
fi

convert_to() {
  local dest="$1"; shift
  if [ "$remote_ok" = 0 ]; then
    "$LOCAL" ${mflags[@]+"${mflags[@]}"} --out "$dest" "$@" ${rest[@]+"${rest[@]}"}
    return
  fi
  new_job
  local remote=() n=0 f d b
  for f in "$@"; do
    n=$((n+1)); d="$job/in/$n"; mkdir -p "$d"
    b="$(basename "$f")"
    if [[ "$b" == *.* ]]; then b="$(safe_stem "${b%.*}").${b##*.}"; else b="$(safe_stem "$b")"; fi
    cp -- "$f" "$d/$b"
    remote+=("$d/$b")
  done
  echo ">> converting on $SERVER"
  ssh -t "$SERVER" "$envp$(printf '%q ' "$RBIN" ${mflags[@]+"${mflags[@]}"} --out "$job/out" "${remote[@]}" ${rest[@]+"${rest[@]}"}); rc=\$?; chmod -R a+rwX $(printf '%q' "$job/out") 2>/dev/null; exit \$rc"
  mkdir -p "$dest"
  cp -r "$job/out/." "$dest/"
  rm -rf "$job"; job=""
}

#a name the SMB share can hold: no trailing spaces or dots, none of \ : * ? " < > |
#(Samba otherwise swaps it for a short mangled name like BVA2DN~3)
safe_stem() {
  local s="${1//[\\:*?\"<>|]/_}"
  while [[ "$s" =~ [[:space:].]$ ]]; do s="${s%?}"; done
  printf '%s' "${s:-file}"
}

# Handwritten pages (no text layer, Surya read gibberish) get a second reading with Chandra, spliced in.
# MD_AUTO_HW=0 turns this off, MD_AUTO_HW=dry only reports the pages.
hw_auto() {
  local src="$1" md="$2" pages tmp
  [ "${MD_AUTO_HW:-1}" != 0 ] && [ "$hw" = 0 ] || return 0
  case "${src,,}" in *.pdf) ;; *) return 0 ;; esac
  command -v pdftotext >/dev/null || return 0
  pages="$(python3 "$TOOLS/md_hw.py" check "$md" "$src" 2>/dev/null)" || return 0
  [ -n "$pages" ] || return 0
  echo ">> handwritten pages in $(basename "$src"): $pages"
  [ "${MD_AUTO_HW:-1}" = dry ] && return 0
  tmp="$(mktemp -d "$HOME/.cache/marker-hw.XXXXXX")"
  if [ "$remote_ok" = 1 ]; then
    new_job
    cp -- "$src" "$job/in/"
    ssh -t "$SERVER" "MD_CHANDRA_SPLIT=1 \$HOME/.local/share/marker-tools/md_chandra.sh $(printf '%q' "$job/in/$(basename "$src")") $(printf '%q' "$job/out") $(printf '%q' "$pages"); rc=\$?; chmod -R a+rwX $(printf '%q' "$job/out") 2>/dev/null; exit \$rc" || echo "marker: Chandra failed, keeping Surya's reading" >&2
    cp -r "$job/out/." "$tmp/" 2>/dev/null || true
    rm -rf "$job"; job=""
  else
    MD_CHANDRA_SPLIT=1 "$TOOLS/md_chandra.sh" "$src" "$tmp" "$pages" || echo "marker: Chandra failed, keeping Surya's reading" >&2
  fi
  python3 "$TOOLS/md_hw.py" splice "$md" "$tmp" || echo "marker: splice failed, keeping Surya's reading" >&2
  rm -rf "$tmp"
}

if [ "$mode" = convert ]; then
  convert_to "$out" "${files[@]}" || true
  for f in "${files[@]}"; do
    stem="$(basename "${f%.*}")"
    [ -f "$out/$stem/$stem.md" ] || stem="$(safe_stem "$stem")"
    if [ -f "$out/$stem/$stem.md" ]; then hw_auto "$f" "$out/$stem/$stem.md"; mds+=("$out/$stem/$stem.md"); done_src+=("$f"); else echo "marker: no output for $f" >&2; fi
  done
  finish
  echo ">> done: $out"
  exit 0
fi

if [ "$pdfbook" = 0 ]; then
  [ ${#mflags[@]} -eq 0 ] && [ ${#rest[@]} -eq 0 ] || die "file options do not work with marker book on image folders"
  if [ -z "$name" ]; then
    if [ ${#inputs[@]} -eq 1 ]; then name="$(basename "$(realpath "${inputs[0]}")")"; else name="$(basename "$(dirname "$(realpath "${inputs[0]}")")")"; fi
  fi
  bargs=(book --name "$name")
  if [ "$dry" = 1 ]; then exec "$LOCAL" "${bargs[@]}" --dry "${inputs[@]}"; fi
  if [ "$remote_ok" = 0 ]; then
    "$LOCAL" "${bargs[@]}" "${inputs[@]}" || true
    res="$HOME/Downloads/Marker/$name"
    if [ -d "$res" ]; then
      shopt -s nullglob; mds=("$res"/*.md); shopt -u nullglob
      [ ${#mds[@]} -gt 0 ] && done_src=("${inputs[@]}")
    fi
    finish
    exit 0
  fi
  new_job
  remote=()
  for i in "${inputs[@]}"; do cp -r -- "$i" "$job/in/"; remote+=("$job/in/$(basename "$(realpath "$i")")"); done
  echo ">> converting on $SERVER"
  ssh -t "$SERVER" "$envp$(printf '%q ' "$RBIN" "${bargs[@]}" "${remote[@]}") && cp -r ~/Downloads/Marker/$(printf '%q' "$name") $(printf '%q' "$job/out/") && rm -rf ~/Downloads/Marker/$(printf '%q' "$name"); rc=\$?; chmod -R a+rwX $(printf '%q' "$job/out") 2>/dev/null; exit \$rc"
  mkdir -p "$out"
  cp -r "$job/out/." "$out/"
  shopt -s nullglob; mds=("$out/$name"/*.md); shopt -u nullglob
  [ ${#mds[@]} -gt 0 ] && done_src=("${inputs[@]}")
  finish
  echo ">> done: $out/$name"
  exit 0
fi

pdfs=()
for f in "${files[@]}"; do case "${f,,}" in *.pdf) pdfs+=("$f") ;; esac; done
if [ -z "$name" ]; then
  first="$(realpath "${inputs[0]}")"
  if [ -d "$first" ]; then name="$(basename "$first")"; else name="$(basename "$(dirname "$first")")"; fi
fi
dupes="$(for f in "${pdfs[@]}"; do basename "${f%.*}"; done | sort | uniq -d)"
[ -z "$dupes" ] || die "two PDFs share a name, rename one: $dupes"
echo ">> book \"$name\", ${#pdfs[@]} PDFs in this order:"
n=0
for f in "${pdfs[@]}"; do n=$((n+1)); printf '   %2d  %s\n' "$n" "$f"; done
[ "$dry" = 1 ] && exit 0

tmp="$(mktemp -d)"
trap 'cleanup; rm -rf "$tmp"' EXIT
convert_to "$tmp" "${pdfs[@]}" || true
mkdir -p "$out/$name"
python3 - "$tmp" "$out/$name" "$name" "${pdfs[@]}" <<'PY'
import os, re, shutil, sys
tmp, dest, name, pdfs = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
used = []
parts = []
for i, pdf in enumerate(pdfs, 1):
    stem = os.path.splitext(os.path.basename(pdf))[0]
    d = os.path.join(tmp, stem)
    md = os.path.join(d, stem + ".md")
    if not os.path.isfile(md):
        print(f"marker: no output for {pdf}, left out", file=sys.stderr)
        continue
    text = open(md, encoding="utf-8").read()
    for img in os.listdir(d):
        if img == stem + ".md" or img.endswith("_meta.json"):
            continue
        new = f"{i:02d}_{img}"
        shutil.copy2(os.path.join(d, img), os.path.join(dest, new))
        text = text.replace(f"]({img})", f"]({new})").replace(f'src="{img}"', f'src="{new}"')
    parts.append(text.strip())
    used.append(pdf)
open(os.path.join(tmp, "used"), "wb").write(b"".join(p.encode("utf-8", "surrogateescape") + b"\0" for p in used))
if not parts:
    sys.exit(1)
open(os.path.join(dest, name + ".md"), "w", encoding="utf-8").write("\n\n".join(parts) + "\n")
print(f">> merged {len(parts)} of {len(pdfs)} PDFs into {os.path.join(dest, name + '.md')}")
PY
mds=("$out/$name/$name.md")
mapfile -d '' done_src < "$tmp/used"
finish
