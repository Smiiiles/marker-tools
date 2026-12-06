<h1 align="center">PDF and images to Markdown (local, Marker + Surya)</h1>

<p align="center">
  <a href="https://github.com/Smiiiles/marker-tools/releases/latest"><img src="https://img.shields.io/github/v/release/Smiiiles/marker-tools" alt="Latest release"></a>
  <a href="https://github.com/Smiiiles/marker-tools/stargazers"><img src="https://img.shields.io/github/stars/Smiiiles/marker-tools" alt="GitHub stars"></a>
  <a href="https://github.com/Smiiiles/marker-tools/commits/main"><img src="https://img.shields.io/github/last-commit/Smiiiles/marker-tools" alt="Last commit"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/Smiiiles/marker-tools" alt="License"></a>
  <a href="https://ko-fi.com/smiiles"><img src="https://img.shields.io/badge/Ko--fi-support-FF5E5B?logo=kofi&logoColor=white" alt="Support on Ko-fi"></a>
</p>

Local, open-source replacement for Mathpix's PDF-to-Markdown conversion. Everything runs on your own machine.

- `marker update` pulls the repo, reinstalls the scripts and upgrades marker-pdf and surya-ocr, on this machine and the remote one. The OCR model follows the installed surya (Surya 2.5 at the time of writing), and `marker` says once a day when a newer release is out.
- `marker --handwriting FILE.pdf` reads handwritten pages with Chandra OCR 2 instead of Surya (on the remote machine, `--hw-pages 1-3,7` for some pages). The installers add the chandra CLI (`pipx install chandra-ocr`; `marker repair` does it on Windows); the model (Q4_K_M, 3.7 GB with its vision part) downloads on first use, and `marker bench handwriting` can pick another; llama.cpp fits as many layers as the GPU holds. Afterwards `md_svfix.py` repairs split or misread Swedish words against a frequency list, `~/.config/marker/lexicon.txt` and the words in your other converted notes, and logs every change to `<name>_svfix.log`. Without the flag, `marker` finds handwritten PDF pages by itself (no text layer there, and Surya read mostly non-words) and re-reads only those with Chandra, spliced into the normal result (`md_hw.py`; `MD_AUTO_HW=0` turns it off, `MD_AUTO_HW=dry` only lists the pages).
- `marker FILE ...` converts PDFs and images. `marker book FOLDER ...` merges folders of page images (a scanned book) into one ordered Markdown file. `marker bench` finds the best slot count for a machine.
- `md_server.py` starts and supervises the `llama-server` that Surya needs, sized to the machine's RAM. Every conversion runs through it.
- After every conversion, doubled list markers are cleaned up and repeated logos are removed (`md_logos.py`).

Versions: `marker-pdf 2.0.0`, `surya-ocr 0.22.1`, Python 3.12. Tested on Linux (HP OmniBook X Flip 14 on Nobara 44 KDE, HomeServer on Fedora 44) and macOS (MacBook Air M3, 8 GB). Windows has its own wrapper, see Windows.

No model weights are included: Marker downloads them on the first run.

## Installing it

### Quick install

The [latest release](https://github.com/Smiiiles/marker-tools/releases/latest) has installers that do everything below: system packages, Marker and Surya at the tested versions, llama.cpp, the repo, the scripts and `marker repair`. Rerunning one keeps what is already set up. Linux (Fedora/Nobara, Ubuntu 24.04 or newer, x86_64 or aarch64) and macOS (Homebrew):

```bash
curl -fsSL https://github.com/Smiiiles/marker-tools/releases/latest/download/install.sh | bash
```

Windows 10/11 x64 with an NVIDIA GPU (normal PowerShell, not admin):

```powershell
irm https://github.com/Smiiiles/marker-tools/releases/latest/download/install.ps1 | iex
```

The sections below are the same steps by hand.

### Linux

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

### macOS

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

### Why these versions

- Python 3.12: Marker needs `numpy<2.0`, which has no prebuilt packages for Python 3.13 or newer. A newer Python fails while building numpy.
- `poppler` provides `pdfinfo`, used by `marker_chunks.sh`.
- The first run downloads about 1.5 GB of models.
- Marker is pinned (`pipx pin marker-pdf`), because a newer Marker can rename or drop options these scripts use. `marker check` compares the installed versions with the ones at the top of this README.

### Install the scripts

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

## Using it

`marker --help` lists every option with examples. The essentials:

- Output: `~/Downloads/Marker/<name>/<name>.md` plus the images (`--out DIR` changes it). Relative paths work.
- Page numbers are on by default: every page starts with `**[s. N]**`. A PDF uses its own printed page labels when it has them, else 1, 2, 3 ... `--first-page 327` numbers it from 327 instead (a book excerpt). An image named with a number from 1 to 10000 (`s. 85.png`, `IMG_0085.png`) gets that number, also in book mode; images without one get no mark. In book mode a two-page screenshot named `91-92` is split at the gutter into pages 91 and 92 (no clear gutter: it stays one image marked `s. 91-92`, as a single file does). `--no-pages` or `MD_PAGES=0` turns it off, `MD_PAGE_MARK='**[S. {}]**'` changes the format.
- More than one file (or a folder) needs `--queue`: one file at a time, each in its own folder, and a failed file does not stop the rest. `export MARKER_QUEUE=1` in `~/.config/marker/env` makes it the default.
- OCR (`--force_ocr`) is on by default. Lectures, slides and inline math need it, even when the PDF has a clean text layer. `--no-ocr` is about 6x faster and fine for plain text PDFs like invoices.
- Book mode: a FOLDER is one part (a chapter) or a parent folder whose subfolders are the parts. Parts are ordered cover/title, front matter (contents, foreword), chapters in numeric order (kap 10 after kap 2), back matter (appendix, bibliography, index). Keywords work in English, Swedish and German, accents are ignored. Intermediate files stay in `.work/`. Finished parts are skipped on a rerun, delete `.work/out/NN` to redo one. `marker book --dry` only prints the detected order. Strips of body text that Surya mislabels as pictures are stitched, OCR'd and put back in place (cached in `.work/strips/`). Whole pages Surya mislabels as one picture are OCR'd on their own and replaced by the text when it is real prose, figures inside them are kept (cached in `.work/pages/`).
- Logos: an image that repeats on 3 or more pages is deleted and its link removed, and the run prints each group it removed. `MD_LOGOS=0` turns this off. A logo that is missed can be added as a sample crop in `~/.config/marker/skip/`. To check an existing folder by hand (`--dry` only prints, `--diag` explains a missed logo):

```bash
py="$(pipx environment --value PIPX_LOCAL_VENVS)/marker-pdf/bin/python" && "$py" ~/.local/share/marker-tools/md_logos.py "/path/to/output/folder" --dry
```

- Headings at the top of a page: Marker hides a page's top line when it looks like a running header, and a real heading that starts a page went with it. Page headers are now kept, and only a line that starts 3 or more pages (and at least 30% of them) is removed: the same text each time, or text whose number climbs page by page. A bold or large line from the PDF's text layer that is still missing from the Markdown is put back when it sits near the top of its page, and listed in a `[headings] WARNING` otherwise (labels inside figures show up there too). `--headers` (or `MD_HEADERS=1`) keeps every running header. To check an older conversion against its PDF:

```bash
py="$(pipx environment --value PIPX_LOCAL_VENVS)/marker-pdf/bin/python" && "$py" ~/.local/share/marker-tools/md_headers.py "/path/to/file.md" "/path/to/file.pdf"
```

- Rotation: every extracted image is read with tesseract in all four orientations and turned upright when it reads clearly better sideways or upside down (for example a book scanned turned 90 degrees). `MD_ROTATE=0` turns this off. Needs tesseract, see Install.
- `[md-server] ... 30s` lines mean it is still working (`MD_HEARTBEAT=N` changes the interval, `0` turns it off).
- Do not run `marker_single` directly. Surya then starts its own `llama-server` with 8 slots and a 98k context, which can exhaust memory on small machines, and the logo and list cleanup is skipped.

## Tuning

Settings go in `~/.config/marker/env` as `export NAME=value`, or in front of one command (`MD_PROFILE=eco marker file.pdf`).

| Variable | Effect |
|---|---|
| `MD_MAX_SLOTS=N` | Slot count for this machine, from `marker bench` |
| `MD_PROFILE=eco` | Power-save: half the parallel slots, half the CPU threads (same as `--eco`) |
| `MD_PARALLEL=N` | Force the number of parallel slots |
| `MD_CTX_PER_SLOT=12288` | KV context per slot (surya recommends 12288, lower can truncate pages) |
| `MD_NGL=0` | GPU layers (0 = CPU only, default 99) |
| `MD_NO_MMPROJ_OFFLOAD=1` | Keep the vision encoder off the GPU |
| `MD_LLAMA_ARGS="..."` | Extra llama-server flags |
| `MD_SERVER_KEEP=1` | Leave the server running after the command (default: stop it to free RAM) |
| `MD_RETRIES=4` | Retries after a failure, only when the server died |
| `MD_MODEL=f16` | Ignore a quantized model set in the env file |
| `MD_PORT=18765` | Server port |
| `MD_HEARTBEAT=30` | Seconds between progress lines (0 = off) |
| `MD_AUTO_CHUNKS=0` | Turns off automatic chunking: PDFs over 80 pages use `--chunks 40 --pause 0`, locally or on the remote machine; local runs with 9 GB RAM or less use `--chunks 10` from 20 pages |
| `SURYA_INFERENCE_TIMEOUT_SECONDS=1800` | Seconds before one OCR request gives up and retries (Surya's own default, 600, is too short for dense pages) |
| `SURYA_MAX_TOKENS_FULL_PAGE=6144` | Output cap per page, so a page that loops cannot block a slot for 40+ minutes (Surya's own default is 12288) |
| `MD_SERVER_KEEP=1` | Keeps `llama-server` and the Surya servers a run started running after it ends |
| `MD_LOGOS=0` | Do not strip repeated logos |
| `MD_ROTATE=0` | Do not turn sideways or upside-down images upright |
| `MARKER_QUEUE=1` | Allow several files per command without `--queue` |
| `MD_PAGES=0` | No page numbers (same as `--no-pages`) |
| `MD_PAGE_MARK='**[s. {}]**'` | Format of the page mark |
| `FORCE_OCR=0` | Same as `--no-ocr` |

Without `MD_MAX_SLOTS`, slots follow RAM: 2 on 9 GB or less, 4 up to 17 GB, 6 up to 24 GB, 8 above, halved in eco mode. Run `marker bench` once per machine. It saves its pick as `MD_MAX_SLOTS` in the env file of the benchmarked machine (`MD_BENCH_SAVE=0` only prints it):

```bash
marker bench ~/Downloads/scans/chapter1 4,6,8
```

Use a folder with at least as many pages as the largest slot count, keep the machine plugged in, and use 3 rounds before trusting a difference under 5%. The bench picks the smallest slot count within the measured noise of the best.

| Machine | `MD_MAX_SLOTS` |
|---|---|
| HP OmniBook X Flip 14, Core Ultra 5 226V, 16 GB, Nobara 44 | 4 |
| HomeServer, Ryzen 5 2600, RX 480 4 GB, 16 GB, Fedora 44 | 6 |
| MacBook Air M3, 8 GB, macOS | not set (tier gives 2), not benchmarked |
| Smiles' PC, Ryzen 7 7800X3D, 32 GB, RTX 5070 Ti, Windows 11 | 12 |

### Handwriting bench

`marker bench handwriting` picks the Chandra model and slot count for the converting machine. It reads the three pages in `bench/handwriting-sample.pdf`: real phone photos of handwritten notebook pages from [GNHK](https://github.com/GoodNotes/GNHK-dataset) (Lee, Chung and Lee, ICDAR 2021, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), with uneven light, ruled paper and ink showing through. They are English, since there is no open set of modern Swedish handwriting; `bench/make_handwriting_sample.py` rebuilds the PDF with each quantization that fits in RAM (Q4_K_M, Q5_K_M, Q6_K, Q8_0, BF16), times seconds per page and scores the text against `bench/handwriting-sample.txt` (100 = every character right, Markdown and spacing ignored, and so are the English descriptions Chandra writes under figures). It starts with the smallest and the largest model; if the smallest is within 1 point, the ones in between are skipped, since they are slower and can't score higher by more than that. Otherwise all are run and the fastest within 1 point of the best wins. Then 2 slots are tried with it. Each model downloads once (3 to 10 GB). Results are saved in `~/.cache/datalab/surya/md_hwbench.json`, so a stopped bench continues where it was.

```bash
marker bench handwriting
marker bench handwriting my-notes.pdf my-notes.txt 3
```

Your own handwriting is the better test, since a model can rank differently on Swedish. The second form uses your own pages: a PDF plus a `.txt` with exactly what is written on them, and 3 rounds. The bench writes its pick (`CHANDRA_GGUF_MODEL_FILE`, `CHANDRA_PARALLEL`) into `~/.config/marker/env` on the benchmarked machine itself, replacing older values; `MD_BENCH_SAVE=0` only prints it. Temperature is 0, so more rounds only steady the timing: for the score, more pages help.

| Machine | Model | Slots | s/page | Score |
|---|---|---|---|---|
| HomeServer, Ryzen 5 2600, RX 480 4 GB, 16 GB, Fedora 44 | Q4_K_M | 1 | 95 | 96.0 |

On that machine Q5_K_M, Q6_K and Q8_0 all scored 96.1 at 107 to 123 s/page, and 2 slots gave no speedup, since the 4 GB card holds only part of the model. On five pages of Swedish lecture notes (ink on grid paper, not in the repo) all four scored 90.8 to 91.6; what they miss is the same for all of them. The times include loading the model once per run.

Chandra runs under `md_server.py` like Surya (`MD_SERVER_MODEL=chandra`, port `CHANDRA_PORT`, default 18766), so it gets the same crash restarts and memory cap; the Surya server is stopped first so the two never share the GPU.

## Large PDFs and low RAM

With OCR, an 8 GB machine can run out of memory on long PDFs (heavy swapping, very hot, slow). `--chunks` converts a few pages at a time with a cooldown between chunks, resumes after an abort (rerun the same command), merges in page order, collects the images, strips logos and checks every image link:

```bash
marker --chunks 10 --pause 90 document.pdf
```

`--chunks N` is pages per chunk, `--pause S` the pause in seconds (default 60). It runs on the remote machine when one is set up (the work folder stays there, so a rerun resumes) and locally otherwise, works with `--no-ocr`, `--trash` and the format options, and the result lands in `~/Downloads/Marker/<name>/` like any other run. Needs `pdfinfo` (poppler). Tested on Linux (Oct 2026), not yet on the 8 GB MacBook Air, so try a short PDF there first. The models load once per run and stay loaded between chunks. If the worker's memory grows by more than `MD_CHUNK_GROWTH_MB` (default 750) it restarts and resumes.

## Memory and crashes

`md_server.py` sizes slots and context to the machine, adds a soft memory ceiling on Linux (`MemoryHigh` at 70% of RAM, throttles instead of killing) and checks `llama-server` every 5 seconds. If it dies, it is restarted, and the command is retried only when the server died. Pages in flight can come out wrong or empty, so the run prints a warning: delete the affected part under `.work/out/` and rerun. Log: `~/.cache/datalab/surya/md_server.log`.

Server state:

```bash
py="$(pipx environment --value PIPX_LOCAL_VENVS)/marker-pdf/bin/python" && "$py" ~/.local/share/marker-tools/md_server.py status
```

Stop a leftover server:

```bash
py="$(pipx environment --value PIPX_LOCAL_VENVS)/marker-pdf/bin/python" && "$py" ~/.local/share/marker-tools/md_server.py stop
```

### earlyoom (Linux, optional)

Makes a memory spike cost a browser tab instead of the conversion. Fedora ships zram swap already, other distros need `zram-generator`.

```bash
sudo dnf install earlyoom && sudo systemctl enable --now earlyoom
```

```bash
sudo sed -i 's/|cryptsetup)\$/|cryptsetup|llama-server|marker_single)$/' /etc/default/earlyoom
```

```bash
sudo sed -i 's/Isolated Web Co)\$/Isolated Web Co|brave|chrome|chromium|chromium-browse|msedge|vivaldi-bin|opera)$/' /etc/default/earlyoom
```

```bash
sudo systemctl restart earlyoom && grep -E "avoid|prefer" /etc/default/earlyoom
```

## Notes for macOS (MacBook Air M3, 8 GB)

- The 8 GB tier uses 2 slots. With OCR, long PDFs can swap hard, so PDFs over 20 pages are converted 10 pages at a time automatically (`--chunks N` picks another size, `MD_AUTO_CHUNKS=0` turns it off).
- Keep it plugged in with Low Power Mode off while converting, or timings are not comparable.
- `marker bench` works on macOS: free memory comes from `vm_stat`, power state from `pmset`. Memory pressure (PSI) is Linux-only and shows 0.
- There is no `systemd-run` memory ceiling and no `earlyoom` on macOS. macOS compresses memory and swaps instead.
- macOS stores file names decomposed (NFD). `md_book.py` folds accents, so ä, ö, ü and ß in folder names are fine.
- `llama-server` listens on `127.0.0.1` only, so the macOS local-network dialog can be allowed. Nothing leaves the machine.
- Image rotation uses Homebrew's `tesseract`. `brew install tesseract-lang` adds Swedish and German, which read more words than English alone.

## Changes in Oct 2026 (not yet tested on the 8 GB MacBook Air)

Tested on Linux only. The low-RAM and heat features are meant for the 8 GB MacBook Air, so check them there before trusting them.

- DOCX, PPTX, XLSX and EPUB failed with `No module named 'weasyprint'`. The install now injects the Office extras, and macOS needs `brew install pango`.
- `--chunks` loads the models once per run instead of once per chunk. The worker restarts and resumes if its memory grows by more than `MD_CHUNK_GROWTH_MB` (default 750). Tested on a 15-page PDF on Linux.
- Automatic chunking (`MD_AUTO_CHUNKS=0` turns it off): with 9 GB RAM or less, PDFs over 20 pages use `--chunks 10`. Otherwise PDFs over 80 pages use `--chunks 40 --pause 0`, also on the remote machine, so a crash only loses the current chunk. The 9 GB path has never run, no test machine has that little RAM.
- Suggested chunk size went from 5 to 10 pages, a multiple of the 2 slots on 8 GB.
- `marker check` read the wrong pin flag once extra packages were injected. Fixed.
- The ฿/₿ reminder no longer prints after every chunked run. It stays in Known issues.
- `--chunks` runs on the remote machine when one is set up, and Ctrl+C stops a chunked run without a traceback.
- A second Ctrl+C while shutting down no longer leaves `llama-server` running.
- Surya's own servers (layout, OCR error) that a run started are stopped when it ends, servers of a parallel run are left alone. `MD_SERVER_KEEP=1` keeps them. `md_server.py stop`, which `marker` runs at the end of every conversion, stops all of them, on Windows too.
- OCR timeout raised from 600 to 1800 s and output capped at 6144 tokens per page: a dense 100-page PDF hit 600 s timeouts on the 6-slot server. Not yet checked whether the cap cuts off very dense pages.

To test on the Air: convert a PDF with 30 or more pages without `--chunks`. It should print the 9 GB line, chunks 2 and up should start without a model-loading stall, and `worker memory` should stay roughly flat.

## Windows

Native Windows, set up on Smiles' PC (Windows 11, Ryzen 7 7800X3D, 32 GB, RTX 5070 Ti) in Nov 2026. Local conversion, `--server` and `marker bench` are tested. `marker` on Windows is `marker_win.py`, a Python port of `marker_remote.sh` and `marker_cli.sh` with the same options. It converts on the local machine by default. `--server` (or `MARKER_REMOTE=1` in the env file) hands the job to a Linux machine with this setup and fetches the result, see Remote mode on Windows.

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

### Remote mode on Windows

The Windows machine and the server see the share under different paths, so the env file names both ends (your own values):

```
MARKER_SERVER=user@host
MARKER_SHARE=\\host\share
MARKER_REMOTE_SHARE=/path/of/the/share/on/the/server
```

- Needs an SSH key without a passphrase: `ssh-keygen -t ed25519`, then append `~\.ssh\id_ed25519.pub` to `~/.ssh/authorized_keys` on the server.
- `marker --server FILE` copies the inputs into `.marker\JOB` on the share, runs the server's own `marker --local` on them over SSH, copies the result to `~\Downloads\Marker` (or `--out`) and deletes the job folder. It stops with an error when the server does not answer, it never falls back to local on its own.
- `--chunks` works only with `--server`, where the server's `marker_chunks.sh` does the work. PDFs over 80 pages are chunked there automatically, as on Linux.
- `marker --server bench` benchmarks the server, `marker bench` this machine. Without a folder both use the public sample. On Windows it is rendered with pypdfium2, so poppler is not needed.
- `--trash` and the pandoc formats run on the Windows machine after the result is back, so pandoc must be installed there.

### Not done on Windows

- `--chunks` and automatic chunking of long PDFs on the local machine.
- DOCX, PPTX, XLSX and EPUB input on the local machine (weasyprint).
- Ctrl+C in `marker` asks "Terminate batch job (Y/N)?" because `marker` is a `.cmd` file. Answer Y.
- Tesseract from the installer reads English only. Swedish and German can be added in its installer.
- `earlyoom` and the `MemoryHigh` ceiling are Linux-only.
- Handwriting (`--handwriting`, `--hw-pages`, automatic re-reading of handwritten pages, `marker bench handwriting`) is in `marker_win.py` since v1.3.2 but not yet tested on Windows. Handwriting settings and `lexicon.txt` live in `%APPDATA%\marker\`.

## Auto-convert in Claude (mdconv)

`mdconv` makes Claude read PDFs and office files as Markdown. PDFs and images go through `marker`, pptx/ppt/odp through LibreOffice and then `marker`, docx/xlsx/epub/msg/html/zip through [MarkItDown](https://github.com/microsoft/markitdown), and audio, video and video URLs through [transcribe](https://github.com/Smiiiles/transcribe). Results are cached in `~/.cache/mdconv`, keyed on file name, mtime and size, so a file is converted once and moving it with `mv` keeps the cache.

- **Claude Code** (also the Code tab in the desktop app): a `Read` hook swaps the file for its Markdown. No extra tokens. Images are left alone, so screenshots still reach Claude as pictures.
- **Claude desktop app, Chat tab**: a local MCP server with one tool, `to_markdown(path)`. Claude calls it by itself when you give it the path to a local file, so there's no command to type. Files dragged into the chat are not converted: they're uploaded to Anthropic's servers, where the local server can't reach them, and Claude reads them with its own PDF reader. To get Marker output, paste the file's path instead of attaching the file.

### Install

```bash
cp mdconv.py ~/.local/bin/mdconv && chmod +x ~/.local/bin/mdconv
```

```bash
pipx install 'markitdown[docx,pptx,xlsx,xls,outlook]'
```

Test:

```bash
mdconv some.pdf
```

### Claude Code hook

```bash
[ -f ~/.claude/settings.json ] || echo '{}' > ~/.claude/settings.json
```

```bash
cp ~/.claude/settings.json ~/.claude/settings.json.bak
```

```bash
jq --arg c "$HOME/.local/bin/mdconv --hook" '.hooks.PreToolUse += [{"matcher":"Read","hooks":[{"type":"command","command":$c,"timeout":1800}]}]' ~/.claude/settings.json > ~/.claude/settings.json.new && mv ~/.claude/settings.json.new ~/.claude/settings.json
```

### Desktop app MCP

Linux:

```bash
cfg=~/.config/Claude/claude_desktop_config.json
```

macOS:

```bash
cfg=~/Library/"Application Support"/Claude/claude_desktop_config.json
```

Then:

```bash
cp "$cfg" "$cfg.bak" && jq --arg c "$HOME/.local/bin/mdconv" --arg p "$PATH" '.mcpServers.mdconv = {"command":$c,"args":["--mcp"],"env":{"PATH":$p}}' "$cfg" > "$cfg.new" && mv "$cfg.new" "$cfg"
```

Restart the desktop app.

### Windows

The installer sets up LibreOffice and MarkItDown, and `marker repair` installs `mdconv.py` with the other scripts. The cache is `%LOCALAPPDATA%\marker\mdconv`. Quit the Claude desktop app first (also from the tray), then:

```powershell
marker setup-claude
```

It adds the `Read` hook to `~\.claude\settings.json` and the `to_markdown` server to the desktop app's config (the Store version's under `%LOCALAPPDATA%\Packages\Claude_*`, the classic one in `%APPDATA%\Claude`). Both files are backed up to `.bak` first, and rerunning it changes nothing. Audio, video and URLs need `transcribe`, which is not ported to Windows, so they are skipped there.

### Notes

- Slides need LibreOffice (`soffice`). Audio, video and URLs need `transcribe`. Without them those file types are skipped.
- The first read of a PDF waits for `marker`: about a minute for a short one, longer for books. After that it comes from the cache.
- The hook lets Claude read PDFs and office files without a permission prompt.
- A long conversion in the Chat tab may time out. Run `mdconv FILE` in a terminal first, and the chat gets the cached result.
- Not yet tested on the 8 GB MacBook Air or on Windows.

## Troubleshooting

Start with `marker check`. It checks the installed scripts against the repo, the `marker` link, the Marker version and pin, `llama-server`, `pdfinfo`, pandoc and, if set up, the remote machine, and says what is broken. `marker repair` reinstalls every script from the repo, relinks `marker` and pins Marker. If `marker` itself is broken (for example a `pipx upgrade` or reinstall put Marker's own `marker` back), call the wrapper directly:

```bash
~/.local/share/marker-tools/marker_remote.sh repair
```

A different Marker version can only be fixed by reinstalling the tested one as in Install. Set `MARKER_SRC=/path/to/marker-tools` if the repo is not in `~/.local/src/marker-tools`.

| Message | Fix |
|---|---|
| `metadata-generation-failed ... numpy` | Install with `--python python3.12`. Run `pipx uninstall marker-pdf` first if a broken install remains. |
| `Failed to convert ... to PDF: No module named 'weasyprint'` | DOCX, PPTX, XLSX and EPUB need extra packages: `pipx inject marker-pdf weasyprint mammoth openpyxl python-pptx ebooklib`. In remote mode, run it on the server too. |
| `not on your PATH` | `pipx ensurepath`, then open a new terminal. |
| `llama-server not found` | Install llama.cpp, or set `LLAMA_CPP_BINARY` in `~/.config/marker/env`. |
| `marker` shows Marker's own options instead of this help | A pipx upgrade replaced the link. Rerun the `ln -sf` line from Install. |
| `marker: no such file` or `not a folder` | Check the path, and quote paths with spaces. |
| `SERVER DIED` in the output | See the log tail printed with it and `~/.cache/datalab/surya/md_server.log`. Redo the affected part. |
| Leftover server after an abort | `md_server.py stop` (see Memory and crashes), or `pkill llama-server`. |
| `zsh: no matches found` on `cp` | Use one glob, for example `cp out_*/*/*.jpeg final/`. |
| `zsh: command not found: #...` | Do not paste comment lines into interactive zsh. |
| A logo variant is still left | Run `md_logos.py FOLDER --diag` (prints each small image's best matches and writes a contact sheet, `/tmp/logos_sheet.png` on Linux). Adjust `SHAPE_MIN_NCC` in `md_logos.py` (now 0.80), or add a sample crop to `~/.config/marker/skip/`. |
| `logo stripping skipped: No module named 'numpy'` | The conversion is fine, only the logo cleanup was skipped. Run `md_logos.py` with the marker venv's python, it has numpy and Pillow. |

## Known issues

- Remote mode: a file name that ends in a space or a dot (`Notes .pdf`), or holds `\ : * ? " < > |`, is renamed before it goes to the server, because Samba cannot store such names and swaps them for a short mangled name (`BVA2DN~3`). The output folder gets the cleaned name, e.g. `Notes`.
- Page numbers on an excerpt (a chapter scanned or exported from a book) count from 1, not from the book's own page numbers, unless the PDF carries page labels. Check the excerpt's first book page and rerun with `--first-page N`, or every citation from it gets the wrong page.
- Without OCR, inline math breaks (missing hats on `\widehat{P}`, `\sum` turned into `(`, `≠` into `)=`) and image-heavy lecture slides come out bad, even with a clean text layer.
- Currency signs (tested Oct 2026 with 20 currencies, text PDF and scan): all come through correctly, `£750` included. One OCR mix-up remains: the Thai baht sign `฿` comes out as the bitcoin sign `₿`, so check those by hand.
- `$` comes out as `\$`. That is the Markdown escape that keeps `$5 ... $10` from being read as math. It shows as `$` in any Markdown viewer, and `--txt`/`--docx` turn it back into a plain `$`.
- Two-column layouts (most journal and arXiv papers), tables and handwriting are untested. For arXiv papers the LaTeX source (`https://arxiv.org/e-print/<id>`) beats any OCR.
- HP laptop: 8 slots crashed `llama-server` once at about 210 s. Cause unknown, check `~/.cache/datalab/surya/llamacpp_server.log` and `coredumpctl info llama-server`.
- Prefill (image + prompt) is about 77% of each request's time. Whether smaller page images help is untested.
- MacBook slot defaults are not benchmarked.
- `md_logos.py` cannot tell a logo from the same figure reused on 3 or more slides, and there is no keep-list. Since Nov 2026 every image in a logo group must also have about the same pixel width as the first one and the same drawn pixels (`INK_MAX_DIFF` in `md_book.py`, now 40; real figures measured 53 and up), so different plots or diagrams on a white background no longer group as a logo. Look for missing figures in the first runs.
- A logo on a different background can fall below the shape threshold (a title-slide logo scored 0.54, a real figure 0.53), so it stays and has to be deleted by hand, file and link.
- Large logos (300 px or more) with crops that differ between pages can be missed. Raise `LOGO_MAX_DIFF` in `md_book.py` (now 12) only with care: real body-text strips differed by just 15.6 to 40, and a threshold of 30 deleted body text.
- Book mode: the duplicate check for strip text only looks at the paragraph after a strip run and needs the first 40 letters to match. Check a book for back-to-back identical lines:

```bash
awk 'length($0)>60 && $0==prev {print NR": "substr($0,1,80)} NF{prev=$0}' book.md
```

- Book mode text-as-image limits: a strip run is split at page changes and at 1800 px stitched height, leaving one cut line at each split. Only wide, short `Picture` images are tried, so text images of another shape stay images. A real wide picture between strips makes the whole run stay as images. Why Surya mislabels the strips is unknown.

## Extra options and remote mode

`marker` is `marker_remote.sh`, a wrapper around `marker_cli.sh` (both written and linked by the snippet in Write the scripts). Without any setup it converts locally, the same as `marker_cli.sh`, and adds:

- A folder given without `book` converts every PDF and image directly inside it, one by one.
- `-r` / `--recursive` also takes files from subfolders. Off by default.
- `marker book FOLDER` on a folder of PDFs converts each PDF and merges them into one `.md`, in natural number order (name, name1, name2 ... name10). `--dry` prints the order without converting. Images are renamed `01_...`, `02_...` so parts don't overwrite each other.
- `--queue` converts several files one at a time, see Usage. `--batch` is the old name.
- `--keep-logos` keeps repeated logos (sets `MD_LOGOS=0`). By default they are removed.
- `--trash` moves the source files to the trash (`gio trash`, or `trash-put`) once their output exists. Files that failed stay. Off by default.
- `--chunks N` for long PDFs on machines with little RAM, see Large PDFs and low RAM.
- `marker check` and `marker repair`, see Troubleshooting.
- `marker bench` without a folder (or `marker bench sample 4,6,8`) benchmarks on a public sample everyone has: "Attention Is All You Need" (arXiv 1706.03762v7, 15 pages), downloaded once to `~/.cache/marker-bench/` and rendered to page images with `pdftoppm` (poppler). Same input on every machine, so the numbers compare. Without SLOTS it compares a range picked from the benchmarked machine's RAM (8 GB: 1,2,3,4, 16 GB: 2,4,6,8, more: 4,6,8,12) and prints the pick; `marker bench 4,6,8 3` sets your own slot counts and 3 rounds. A FOLDER of your own page images still works as before.
- Optional, only with `pandoc` installed (Fedora/Nobara: `sudo dnf install pandoc`, macOS: `brew install pandoc`): `--txt`, `--docx`, `--odt`, `--rtf`, `--html`, `--epub` (or `--format docx,txt`) write only those formats, via pandoc from the `.md`. The `.md`, its images and `_meta.json` are removed afterwards (images are embedded in docx/odt/epub/html). Add `--md` to keep the `.md` as well. If a format fails, the `.md` is kept. Without pandoc these options don't show up in `marker --help` and everything else works the same.

### Remote mode (optional)

Lets `marker` hand the conversion to a faster machine you own, and fetch the result back. When that machine or the share isn't reachable it stops with an error instead of converting locally; `marker --local ...` converts on this machine on purpose. An `x-systemd.automount` share is mounted first (the reachability check reads inside it), so a share that went idle after sleep no longer counts as unreachable.

Needs:
- Marker installed on the other machine as described above.
- SSH login to it with a key (no password prompt).
- One folder both machines can write to, under the same path on both (for example an SMB or NFS share mounted at the same path).

Add to `~/.config/marker/env` on the machine you type `marker` on (your own values):

```bash
export MARKER_SERVER=user@host
export MARKER_SHARE=/path/to/shared/folder
export MARKER_REMOTE_BIN=/home/user/.local/share/marker-tools/marker_cli.sh
```

Behavior:
- All three set, folder writable and SSH answering within 3 s: converts remotely, with live output.
- Otherwise: converts locally, the same as before. Without `MARKER_SERVER` nothing is tried, so there is no delay.
- `marker --local ...` always converts locally (or `MARKER_LOCAL=1` in front of a command, or in `~/.config/marker/env`). `--help` and `--marker-help` always run locally. `marker bench` benchmarks the remote machine when one is set up (and stops if it is unreachable, instead of measuring the wrong machine); `marker --local bench ...` benchmarks the local one.
- Results the remote machine writes to the shared folder are made readable and deletable for every user (`chmod -R a+rwX`), so the local machine can always fetch and clean them up.
- Results made outside the shared folder (book mode, `--chunks`) are copied into it, not moved: on Fedora `mv` keeps the home folder's SELinux label, and Samba then refuses to serve the files ("Permission denied" when fetching). A stuck job is fixed on the server with `chcon -R --reference=SHARE JOBFOLDER`.
- Output still lands in `~/Downloads/Marker` (or `--out`) on the local machine. Nothing is kept on the shared folder.

Known issue: in book mode with image folders the finished book is moved off the remote machine, so "finished parts are skipped on a rerun" doesn't carry over between remote runs.

## Notes

- Built for my own setup and fixed when I have time. Issues and pull requests are welcome. If something breaks, say which OS, GPU and RAM you have, what kind of file it was (PDF, scan, image folder), and include the full terminal output. That helps a lot when trying to reproduce it.

## Changelog

Every release is listed in [CHANGELOG.md](CHANGELOG.md), which follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## Contributing

Bug reports, ideas and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) explains how to get started. Everyone taking part in the project is expected to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Support

If it's useful to you, starring the repo or buying me a coffee on [Ko-fi](https://ko-fi.com/smiiles) helps keep it going.

Questions, bugs or feature requests: open an [issue](https://github.com/Smiiiles/marker-tools/issues), or email [smiles.foil072@passinbox.com](mailto:smiles.foil072@passinbox.com).

## License

GPL-3.0, see [LICENSE](LICENSE), the same license as `marker-pdf`.

Written with Claude Opus 5.5 (Medium), by Smiles and Bruno.
