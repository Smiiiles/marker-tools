# Install by hand

The same steps the installers in the [README](../README.md#installing-it) do for you.

## Linux

Fedora:

```bash
sudo dnf install python3.12 pipx poppler-utils pango tesseract
```

Ubuntu 24.04 or newer:

```bash
sudo apt install python3.12 pipx poppler-utils libpango-1.0-0 libpangoft2-1.0-0 tesseract-ocr
```

With an NVIDIA GPU:

```bash
pipx install --python python3.12 marker-pdf && pipx inject marker-pdf weasyprint mammoth openpyxl python-pptx ebooklib && pipx ensurepath
```

Without an NVIDIA GPU (Intel or AMD), install the CPU build of PyTorch instead. The default CUDA build is several GB of dead weight there (6.0 GB vs 1.6 GB venv on the HP laptop). `TMPDIR` on disk is needed on Fedora, where `/tmp` is a size-limited tmpfs:

```bash
mkdir -p ~/.cache/piptmp && TMPDIR=~/.cache/piptmp PIP_EXTRA_INDEX_URL=https://download.pytorch.org/whl/cpu pipx install --python python3.12 marker-pdf && pipx inject marker-pdf weasyprint mammoth openpyxl python-pptx ebooklib && pipx ensurepath
```

Open a new terminal. Download a llama.cpp release from https://github.com/ggml-org/llama.cpp/releases (Vulkan build for Intel and AMD GPUs, CUDA for NVIDIA, plain CPU otherwise) and unpack it. Then tell the tools where `llama-server` is, with your real path:

```bash
mkdir -p ~/.config/marker/skip
```

```bash
echo 'export LLAMA_CPP_BINARY=/full/path/to/llama-server' >> ~/.config/marker/env
```

## macOS

```bash
brew install python@3.12 pipx llama.cpp poppler pango tesseract
```

```bash
pipx install --python python3.12 marker-pdf && pipx inject marker-pdf weasyprint mammoth openpyxl python-pptx ebooklib && pipx ensurepath
```

```bash
mkdir -p ~/.config/marker/skip
```

`llama-server` is on the PATH after this, so `LLAMA_CPP_BINARY` is not needed.

## Why these versions

- Python 3.12: Marker needs `numpy<2.0`, which has no prebuilt packages for Python 3.13 or newer. A newer Python fails while building numpy.
- `poppler` provides `pdfinfo`, used by `marker_chunks.sh`.
- The first run downloads about 1.5 GB of models.
- Marker is pinned (`pipx pin marker-pdf`), because a newer Marker can rename or drop options these scripts use. `marker check` compares the installed versions with the ones in the README.

## Install the scripts

Run this on every machine. It clones the repo, copies the scripts to `~/.local/share/marker-tools` and links the `marker` command to `marker_remote.sh` (this replaces Marker's own `marker` batch command, which is not used here):

```bash
git clone https://github.com/Smiiiles/marker-tools ~/.local/src/marker-tools
```

```bash
bash ~/.local/src/marker-tools/marker_remote.sh repair
```

Pin Marker, so `pipx upgrade-all` leaves the tested version alone:

```bash
pipx pin marker-pdf
```

To update later, pull the repo and reinstall the scripts. Do this on every machine, including the remote one:

```bash
git -C ~/.local/src/marker-tools pull && marker repair
```

Check:

```bash
marker check
```

## Notes for macOS (MacBook Air M3, 8 GB)

- The 8 GB tier uses 2 slots. With OCR, long PDFs can swap hard, so PDFs over 20 pages are converted 10 pages at a time automatically (`--chunks N` picks another size, `MD_AUTO_CHUNKS=0` turns it off).
- Keep it plugged in with Low Power Mode off while converting, or timings are not comparable.
- `marker bench` works on macOS: free memory comes from `vm_stat`, power state from `pmset`. Memory pressure (PSI) is Linux-only and shows 0.
- There is no `systemd-run` memory ceiling and no `earlyoom` on macOS. macOS compresses memory and swaps instead.
- macOS stores file names decomposed (NFD). `md_book.py` folds accents, so ä, ö, ü and ß in folder names are fine.
- `llama-server` listens on `127.0.0.1` only, so the macOS local-network dialog can be allowed. Nothing leaves the machine.
- Image rotation uses Homebrew's `tesseract`. `brew install tesseract-lang` adds Swedish and German, which read more words than English alone.

## Windows

Native Windows, set up on Smiles' PC (Windows 11, Ryzen 7 7800X3D, 32 GB, RTX 5070 Ti) in Nov 2026. Local conversion, `--server` and `marker bench` are tested. `marker` on Windows is `marker_win.py`, a Python port of `marker_remote.sh` and `marker_cli.sh` with the same options. It converts on the local machine by default. `--server` (or `MARKER_REMOTE=1` in the env file) hands the job to a Linux machine with this setup and fetches the result, see [Remote mode](remote.md#windows).

Where things live:

- Settings: `%APPDATA%\marker\env`, one `NAME=value` per line (`export` is optional, `%VAR%` is expanded). Logo samples: `%APPDATA%\marker\skip\`.
- Scripts: `%LOCALAPPDATA%\marker\tools\`. Server state and log: `%LOCALAPPDATA%\marker\cache\`.
- `llama-server`: `%LOCALAPPDATA%\marker\llama\`.
- The command: `~\.local\bin\marker.cmd`. `marker repair` deletes Marker's own `marker.exe` in that folder, because it would win over the `.cmd`.
- The repo: `~\.local\src\marker-tools`, or set `MARKER_SRC` in the env file.

### Install on Windows

Use a normal PowerShell window, not an admin one. Python 3.12 installs next to any newer Python, and `py -3.12` picks it.

```powershell
winget install -e --id Python.Python.3.12
```

```powershell
py -3.12 -m pip install --user pipx
```

```powershell
py -3.12 -m pipx ensurepath
```

Open a new PowerShell window. Install the tested Marker version:

```powershell
py -3.12 -m pipx install marker-pdf==2.0.0
```

```powershell
py -3.12 -m pipx runpip marker-pdf install surya-ocr==0.22.1
```

PyPI's PyTorch for Windows is CPU-only, so torch and torchvision come from PyTorch's CUDA 13.0 index instead (RTX 50 cards need CUDA 12.8 or newer). In Nov 2026 that index ended at torch 2.14.1, one release behind PyPI, so both are pinned to its newest matching pair:

```powershell
py -3.12 -m pipx runpip marker-pdf install --force-reinstall --no-deps torch==2.14.1 --index-url https://download.pytorch.org/whl/cu130
```

```powershell
py -3.12 -m pipx runpip marker-pdf install --force-reinstall --no-deps torchvision==0.29.1 --index-url https://download.pytorch.org/whl/cu130
```

```powershell
py -3.12 -m pipx runpip marker-pdf check
```

It should print `No broken requirements found.`

The Office extras (`weasyprint` and the rest) are left out, because weasyprint needs GTK on Windows. DOCX, PPTX, XLSX and EPUB go through `--server`.

llama.cpp, the CUDA 13 build plus its CUDA runtime DLLs (needs NVIDIA driver 580 or newer). The newest release can lack its Windows builds for a while after it is published, so this uses a fixed tag (b12084, tested):

```powershell
$ProgressPreference = "SilentlyContinue"; $d = "$env:LOCALAPPDATA\marker\llama"; New-Item -ItemType Directory -Force $d | Out-Null; foreach ($n in "llama-b12084-bin-win-cuda-13.4-x64.zip", "cudart-llama-bin-win-cuda-13.4-x64.zip") { Invoke-WebRequest "https://github.com/ggml-org/llama.cpp/releases/download/b12084/$n" -OutFile "$env:TEMP\$n"; Expand-Archive -Force "$env:TEMP\$n" $d; Remove-Item "$env:TEMP\$n" }
```

```powershell
& "$env:LOCALAPPDATA\marker\llama\llama-server.exe" --list-devices
```

It should list the GPU as a CUDA device. Tesseract (image rotation) and pandoc (`--docx`, `--txt` and so on) are optional:

```powershell
winget install -e --id UB-Mannheim.TesseractOCR
```

```powershell
winget install -e --id JohnMacFarlane.Pandoc
```

Settings:

```powershell
New-Item -ItemType Directory -Force "$env:APPDATA\marker\skip" | Out-Null; Set-Content -Encoding ascii "$env:APPDATA\marker\env" 'LLAMA_CPP_BINARY=%LOCALAPPDATA%\marker\llama\llama-server.exe'
```

### Install the scripts on Windows

Needs git:

```powershell
winget install -e --id Git.Git
```

Clone the repo, then let `marker_win.py repair` copy the scripts, write `marker.cmd`, remove Marker's own `marker.exe`, pin Marker and run the check:

```powershell
git clone https://github.com/Smiiiles/marker-tools "$HOME\.local\src\marker-tools"
```

```powershell
$py = "$(py -3.12 -m pipx environment --value PIPX_LOCAL_VENVS)\marker-pdf\Scripts\python.exe"; & $py "$HOME\.local\src\marker-tools\marker_win.py" repair
```

Open a new PowerShell window, then `marker check`. It also says whether PyTorch sees the GPU. After a `git pull` in the repo, `marker repair` does all of the above again.
