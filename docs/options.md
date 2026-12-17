# Options and tuning

## How it behaves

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

- Rotation: every extracted image is read with tesseract in all four orientations and turned upright when it reads clearly better sideways or upside down (for example a book scanned turned 90 degrees). `MD_ROTATE=0` turns this off. Needs tesseract.
- `[md-server] ... 30s` lines mean it is still working (`MD_HEARTBEAT=N` changes the interval, `0` turns it off).
- Do not run `marker_single` directly. Surya then starts its own `llama-server` with 8 slots and a 98k context, which can exhaust memory on small machines, and the logo and list cleanup is skipped.

## Extra options

`marker` is `marker_remote.sh`, a wrapper around `marker_cli.sh`. Without any setup it converts locally, the same as `marker_cli.sh`, and adds:

- A folder given without `book` converts every PDF and image directly inside it, one by one.
- `-r` / `--recursive` also takes files from subfolders. Off by default.
- `marker book FOLDER` on a folder of PDFs converts each PDF and merges them into one `.md`, in natural number order (name, name1, name2 ... name10). `--dry` prints the order without converting. Images are renamed `01_...`, `02_...` so parts don't overwrite each other.
- `--queue` converts several files one at a time. `--batch` is the old name.
- `--keep-logos` keeps repeated logos (sets `MD_LOGOS=0`). By default they are removed.
- `--trash` moves the source files to the trash (`gio trash`, or `trash-put`) once their output exists. Files that failed stay. Off by default.
- `--chunks N` for long PDFs on machines with little RAM, see [Large PDFs and low RAM](#large-pdfs-and-low-ram).
- `marker check` and `marker repair`, see [Troubleshooting](troubleshooting.md).
- `marker bench` without a folder (or `marker bench sample 4,6,8`) benchmarks on a public sample everyone has: "Attention Is All You Need" (arXiv 1706.03762v7, 15 pages), downloaded once to `~/.cache/marker-bench/` and rendered to page images with `pdftoppm` (poppler). Same input on every machine, so the numbers compare. Without SLOTS it compares a range picked from the benchmarked machine's RAM (8 GB: 1,2,3,4, 16 GB: 2,4,6,8, more: 4,6,8,12) and prints the pick; `marker bench 4,6,8 3` sets your own slot counts and 3 rounds. A FOLDER of your own page images still works as before.
- Optional, only with `pandoc` installed (Fedora/Nobara: `sudo dnf install pandoc`, macOS: `brew install pandoc`): `--txt`, `--docx`, `--odt`, `--rtf`, `--html`, `--epub` (or `--format docx,txt`) write only those formats, via pandoc from the `.md`. The `.md`, its images and `_meta.json` are removed afterwards (images are embedded in docx/odt/epub/html). Add `--md` to keep the `.md` as well. If a format fails, the `.md` is kept. Without pandoc these options don't show up in `marker --help` and everything else works the same.

## Handwriting

`marker --handwriting FILE.pdf` reads handwritten pages with Chandra OCR 2 instead of Surya (on the remote machine, `--hw-pages 1-3,7` for some pages). The installers add the chandra CLI (`pipx install chandra-ocr`; `marker repair` does it on Windows); the model (Q4_K_M, 3.7 GB with its vision part) downloads on first use, and `marker bench handwriting` can pick another; llama.cpp fits as many layers as the GPU holds. Afterwards `md_svfix.py` repairs split or misread Swedish words against a frequency list, `~/.config/marker/lexicon.txt` and the words in your other converted notes, and logs every change to `<name>_svfix.log`. Without the flag, `marker` finds handwritten PDF pages by itself (no text layer there, and Surya read mostly non-words) and re-reads only those with Chandra, spliced into the normal result (`md_hw.py`; `MD_AUTO_HW=0` turns it off, `MD_AUTO_HW=dry` only lists the pages).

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
