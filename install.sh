#!/usr/bin/env bash
# marker-tools installer for Linux (Fedora/Nobara, Ubuntu 24.04+) and macOS (Homebrew).
# Installs the system packages, marker-pdf 2.0.0 + surya-ocr 0.22.1, chandra-ocr with pipx, llama.cpp (b12084),
# clones the repo to ~/.local/src/marker-tools and runs marker repair. Safe to rerun.
set -euo pipefail

REPO=Smiiiles/marker-tools
LLAMA_TAG=b12084
SRC="${MARKER_SRC:-$HOME/.local/src/marker-tools}"
CFG="$HOME/.config/marker"
OS=$(uname -s)
ARCH=$(uname -m)

say() { printf '>> %s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

if [ "$OS" = Linux ]; then
  if command -v dnf >/dev/null; then
    say "installing packages (dnf)"
    sudo dnf install -y python3.12 pipx poppler-utils pango tesseract git curl unzip vulkan-loader
  elif command -v apt-get >/dev/null; then
    say "installing packages (apt)"
    sudo apt-get update
    sudo apt-get install -y python3.12 pipx poppler-utils libpango-1.0-0 libpangoft2-1.0-0 tesseract-ocr git curl unzip libvulkan1
  else
    die "no dnf or apt-get found (supported: Fedora/Nobara, Ubuntu 24.04+)"
  fi
elif [ "$OS" = Darwin ]; then
  command -v brew >/dev/null || die "Homebrew is needed: https://brew.sh"
  say "installing packages (brew)"
  P=""
  for x in python3.12:python@3.12 pipx:pipx llama-server:llama.cpp pdfinfo:poppler tesseract:tesseract git:git; do command -v "${x%%:*}" >/dev/null || P="$P ${x#*:}"; done
  brew list pango >/dev/null 2>&1 || P="$P pango"
  [ -z "$P" ] || brew install $P
else
  die "unsupported OS: $OS (Windows: use install.ps1)"
fi

PY312=$(command -v python3.12 || true)
[ -n "$PY312" ] || die "python3.12 not found after installing packages"
pipx ensurepath >/dev/null 2>&1 || true
export PATH="$HOME/.local/bin:$PATH"

if pipx list --short 2>/dev/null | grep '^marker-pdf ' >/dev/null; then
  say "marker-pdf already installed, keeping it (marker check compares versions)"
else
  say "installing marker-pdf 2.0.0 (several GB, takes a while)"
  mkdir -p "$HOME/.cache/piptmp"
  if [ "$OS" = Linux ] && ! command -v nvidia-smi >/dev/null; then
    say "no NVIDIA GPU: using the CPU build of PyTorch"
    TMPDIR="$HOME/.cache/piptmp" PIP_EXTRA_INDEX_URL=https://download.pytorch.org/whl/cpu pipx install --python "$PY312" marker-pdf==2.0.0
  else
    TMPDIR="$HOME/.cache/piptmp" pipx install --python "$PY312" marker-pdf==2.0.0
  fi
  TMPDIR="$HOME/.cache/piptmp" pipx runpip marker-pdf install surya-ocr==0.22.1
  TMPDIR="$HOME/.cache/piptmp" pipx inject marker-pdf weasyprint mammoth openpyxl python-pptx ebooklib
  rm -rf "$HOME/.cache/piptmp"
fi

if command -v chandra >/dev/null; then
  say "chandra-ocr already installed"
else
  say "installing chandra-ocr (handwriting OCR; its model downloads on first use)"
  pipx install --python "$PY312" chandra-ocr
fi

mkdir -p "$CFG/skip"
touch "$CFG/env"

if [ "$OS" = Linux ]; then
  CUR=$(sed -n 's/^export LLAMA_CPP_BINARY=//p' "$CFG/env" | tail -n 1)
  if [ -z "$CUR" ] || [ ! -x "$CUR" ]; then
    CUR=$(command -v llama-server || true)
    if [ -n "$CUR" ]; then
      sed -i '/^export LLAMA_CPP_BINARY=/d' "$CFG/env"
      echo "export LLAMA_CPP_BINARY=$CUR" >> "$CFG/env"
    fi
  fi
  if [ -n "$CUR" ] && [ -x "$CUR" ]; then
    say "llama-server already set up: $CUR"
  else
    case "$ARCH" in
      x86_64) if ls /dev/dri/renderD* >/dev/null 2>&1; then PAT='bin-ubuntu-vulkan-x64\.(zip|tar\.gz)$'; else PAT='bin-ubuntu-x64\.(zip|tar\.gz)$'; fi ;;
      aarch64) PAT='bin-ubuntu-arm64\.(zip|tar\.gz)$' ;;
      *) die "no llama.cpp build for $ARCH" ;;
    esac
    URL=$(curl -fsSL "https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/$LLAMA_TAG" | "$PY312" -c 'import json, re, sys; p = sys.argv[1]; print(next((a["browser_download_url"] for a in json.load(sys.stdin)["assets"] if re.search(p, a["name"])), ""))' "$PAT")
    [ -n "$URL" ] || die "no matching llama.cpp $LLAMA_TAG build found"
    D="$HOME/.local/share/llama.cpp-$LLAMA_TAG"
    say "downloading $(basename "$URL")"
    rm -rf "$D"
    mkdir -p "$D"
    T=$(mktemp -d)
    curl -fL --progress-bar -o "$T/llama" "$URL"
    case "$URL" in *.zip) unzip -q "$T/llama" -d "$D" ;; *) tar -xzf "$T/llama" -C "$D" ;; esac
    rm -rf "$T"
    shopt -s globstar nullglob
    LS=""
    for f in "$D"/**/llama-server; do LS=$f; break; done
    [ -n "$LS" ] || die "llama-server not found in the llama.cpp download"
    chmod +x "$LS"
    sed -i '/^export LLAMA_CPP_BINARY=/d' "$CFG/env"
    echo "export LLAMA_CPP_BINARY=$LS" >> "$CFG/env"
    say "llama-server: $LS"
  fi
fi

if [ -d "$SRC/.git" ]; then
  say "updating $SRC"
  git -C "$SRC" pull --ff-only
else
  say "cloning to $SRC"
  git clone "https://github.com/$REPO" "$SRC"
fi

say "running marker repair"
bash "$SRC/marker_remote.sh" repair || say "marker check reported problems, see the FAIL lines above"
say "done. Open a new terminal, then: marker FILE.pdf"
