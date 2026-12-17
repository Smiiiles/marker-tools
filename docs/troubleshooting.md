# Troubleshooting

Start with `marker check`. It checks the installed scripts against the repo, the `marker` link, the Marker version and pin, `llama-server`, `pdfinfo`, pandoc and, if set up, the remote machine, and says what is broken. `marker repair` reinstalls every script from the repo, relinks `marker` and pins Marker. If `marker` itself is broken (for example a `pipx upgrade` or reinstall put Marker's own `marker` back), call the wrapper directly:

```bash
~/.local/share/marker-tools/marker_remote.sh repair
```

A different Marker version can only be fixed by reinstalling the tested one as in [Install by hand](install.md). Set `MARKER_SRC=/path/to/marker-tools` if the repo is not in `~/.local/src/marker-tools`.

| Message | Fix |
|---|---|
| `metadata-generation-failed ... numpy` | Install with `--python python3.12`. Run `pipx uninstall marker-pdf` first if a broken install remains. |
| `Failed to convert ... to PDF: No module named 'weasyprint'` | DOCX, PPTX, XLSX and EPUB need extra packages: `pipx inject marker-pdf weasyprint mammoth openpyxl python-pptx ebooklib`. In remote mode, run it on the server too. |
| `not on your PATH` | `pipx ensurepath`, then open a new terminal. |
| `llama-server not found` | Install llama.cpp, or set `LLAMA_CPP_BINARY` in `~/.config/marker/env`. |
| `marker` shows Marker's own options instead of this help | A pipx upgrade replaced the link. Run `~/.local/share/marker-tools/marker_remote.sh repair`. |
| `marker: no such file` or `not a folder` | Check the path, and quote paths with spaces. |
| `SERVER DIED` in the output | See the log tail printed with it and `~/.cache/datalab/surya/md_server.log`. Redo the affected part. |
| Leftover server after an abort | `md_server.py stop` (see [Memory and crashes](options.md#memory-and-crashes)), or `pkill llama-server`. |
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
- MacBook slot defaults are not benchmarked, and automatic chunking on machines with 9 GB RAM or less has not been tested on real hardware.
- `md_logos.py` cannot tell a logo from the same figure reused on 3 or more slides, and there is no keep-list. Since Nov 2026 every image in a logo group must also have about the same pixel width as the first one and the same drawn pixels (`INK_MAX_DIFF` in `md_book.py`, now 40; real figures measured 53 and up), so different plots or diagrams on a white background no longer group as a logo. Look for missing figures in the first runs.
- A logo on a different background can fall below the shape threshold (a title-slide logo scored 0.54, a real figure 0.53), so it stays and has to be deleted by hand, file and link.
- Large logos (300 px or more) with crops that differ between pages can be missed. Raise `LOGO_MAX_DIFF` in `md_book.py` (now 12) only with care: real body-text strips differed by just 15.6 to 40, and a threshold of 30 deleted body text.
- Book mode: the duplicate check for strip text only looks at the paragraph after a strip run and needs the first 40 letters to match. Check a book for back-to-back identical lines:

```bash
awk 'length($0)>60 && $0==prev {print NR": "substr($0,1,80)} NF{prev=$0}' book.md
```

- Book mode text-as-image limits: a strip run is split at page changes and at 1800 px stitched height, leaving one cut line at each split. Only wide, short `Picture` images are tried, so text images of another shape stay images. A real wide picture between strips makes the whole run stay as images. Why Surya mislabels the strips is unknown.

## Not done on Windows

- `--chunks` and automatic chunking of long PDFs on the local machine.
- DOCX, PPTX, XLSX and EPUB input on the local machine (weasyprint).
- Ctrl+C in `marker` asks "Terminate batch job (Y/N)?" because `marker` is a `.cmd` file. Answer Y.
- Tesseract from the installer reads English only. Swedish and German can be added in its installer.
- `earlyoom` and the `MemoryHigh` ceiling are Linux-only.
- Handwriting (`--handwriting`, `--hw-pages`, automatic re-reading of handwritten pages, `marker bench handwriting`) is in `marker_win.py` since v1.3.2 but not yet tested on Windows. Handwriting settings and `lexicon.txt` live in `%APPDATA%\marker\`.
