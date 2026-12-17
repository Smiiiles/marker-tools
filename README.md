<h1 align="center">marker-tools</h1>

<p align="center">
  <a href="https://github.com/Smiiiles/marker-tools/releases/latest"><img src="https://img.shields.io/github/v/release/Smiiiles/marker-tools" alt="Latest release"></a>
  <a href="https://github.com/Smiiiles/marker-tools/stargazers"><img src="https://img.shields.io/github/stars/Smiiiles/marker-tools" alt="GitHub stars"></a>
  <a href="https://github.com/Smiiiles/marker-tools/commits/main"><img src="https://img.shields.io/github/last-commit/Smiiiles/marker-tools" alt="Last commit"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/Smiiiles/marker-tools" alt="License"></a>
  <a href="https://ko-fi.com/smiiles"><img src="https://img.shields.io/badge/Ko--fi-support-FF5E5B?logo=kofi&logoColor=white" alt="Support on Ko-fi"></a>
</p>

Turn PDFs, scans and photos of pages into Markdown with one command. It runs on your own computer, so there's no account, no page limit and no upload. A free, local alternative to Mathpix, built on [Marker](https://github.com/datalab-to/marker) and [Surya OCR](https://github.com/datalab-to/surya).

```bash
marker document.pdf
```

## What it does

- **PDFs and images:** text, headings, math and pictures end up in one Markdown file with the images next to it.
- **Scanned books:** `marker book` merges folders of page images, or a folder of PDFs, into one file in the right order.
- **Handwriting:** handwritten PDF pages are found and read again with a model made for handwriting, Chandra OCR 2.
- **Page numbers:** every page starts with a mark like `**[s. 12]**` (Swedish for p. 12), so you can cite from the result.
- **Cleanup:** repeated logos and running headers are removed, and sideways images are turned upright.
- **Other formats:** Word, plain text, HTML, EPUB, ODT and RTF instead of Markdown, if [pandoc](https://pandoc.org) is installed.
- **Claude:** PDFs and office files can be converted automatically when Claude opens them.

## What you need

| System | Hardware | Status |
|---|---|---|
| Fedora, Nobara, Ubuntu 24.04 or newer | x86_64, any GPU or none | Tested on Fedora and Nobara with Intel and AMD GPUs |
| Fedora, Nobara, Ubuntu 24.04 or newer | aarch64 | Not tested |
| macOS with [Homebrew](https://brew.sh) | Apple Silicon | Tested on a MacBook Air M3 |
| Windows 10 or 11 | x64, NVIDIA GPU with driver 580 or newer | Tested on Windows 11. [Some features are missing](docs/troubleshooting.md#not-done-on-windows) |

8 GB of RAM works, but long PDFs are slow there. The install takes several GB of disk space. The first conversion downloads about 1.5 GB of models, and the first handwritten page another 3 to 4 GB.

Tested versions: `marker-pdf 2.0.0`, `surya-ocr 0.22.1`, Python 3.12.

## Installing it

The installer sets up everything, including Python 3.12, and keeps what you already have. You can run it again if something stops halfway.

### Linux

```bash
curl -fsSL https://github.com/Smiiiles/marker-tools/releases/latest/download/install.sh | bash
```

### macOS

The bash that comes with macOS is too old for `marker`, so install a newer one first:

```bash
brew install bash
```

```bash
curl -fsSL https://github.com/Smiiiles/marker-tools/releases/latest/download/install.sh | bash
```

### Windows

In a normal PowerShell window, not an admin one:

```powershell
irm https://github.com/Smiiiles/marker-tools/releases/latest/download/install.ps1 | iex
```

### Check that it works

Open a new terminal and run:

```bash
marker check
```

It should end with `all good`. If it doesn't, see [Troubleshooting](#troubleshooting). To do every step yourself instead, see [Install by hand](docs/install.md).

## Using it

1. Open a terminal and run `marker` with your file. Put quotes around paths with spaces:

   ```bash
   marker "path/to/my document.pdf"
   ```

2. Wait. Lines like `[md-server] ... 30s` mean it's still working.
3. Open the result in `~/Downloads/Marker/my document/`. The `.md` file and its images are in there.

Common commands:

| I want to | Command |
|---|---|
| Convert a PDF that is only plain text, about 6x faster | `marker --no-ocr invoice.pdf` |
| Convert the first 10 pages (counted from 0) | `marker --pages 0-9 document.pdf` |
| Convert every PDF and image in a folder | `marker --queue papers` |
| Number the pages from 327, for a book excerpt | `marker --first-page 327 excerpt.pdf` |
| Leave out the page marks | `marker --no-pages document.pdf` |
| Get a Word file instead (needs pandoc) | `marker --docx document.pdf` |
| Save somewhere else | `marker --out notes document.pdf` |
| Read a whole PDF as handwriting | `marker --handwriting notes.pdf` |
| See the order of a scanned book without converting it | `marker book --dry scans` |
| Turn a scanned book into one file | `marker book scans` |
| See every option | `marker --help` |

Keep OCR on (the default) for scans, slides and anything with math, even when you can select the text in the PDF. `--no-ocr` breaks formulas.

For `marker book`, give each chapter its own subfolder, or use one folder of PDFs. Chapters are sorted by number, with the cover and contents first and the appendix and index last.

OCR makes mistakes. Check numbers, formulas and quotes against the original before you rely on them.

## Use it with Claude

`mdconv` lets Claude Code and the Claude desktop app read PDFs and office files as Markdown without you running a command. On Windows, quit the Claude app and run:

```powershell
marker setup-claude
```

On Linux and macOS it's a few commands, see [Auto-convert in Claude](docs/claude.md).

## Updating

Linux and macOS:

```bash
marker update
```

Windows:

```powershell
git -C "$HOME\.local\src\marker-tools" pull; marker repair
```

## Tuning

The defaults are picked from how much RAM you have. To find the fastest setting for your machine, plug it in and run this once. It saves the result by itself:

```bash
marker bench
```

Other settings go in `~/.config/marker/env`, one `export NAME=value` per line (on Windows `%APPDATA%\marker\env`, without `export`):

| Setting | What it does |
|---|---|
| `MARKER_QUEUE=1` | Take several files or a folder without `--queue` |
| `MD_PAGES=0` | No page marks |
| `MD_LOGOS=0` | Keep repeated logos |
| `MD_AUTO_HW=0` | Don't look for handwritten pages |
| `MD_PROFILE=eco` | Slower, but uses less power and memory |

Every setting, the benchmarks and tips for low RAM are in [Options and tuning](docs/options.md). If you own a faster Linux machine, `marker` can [send the work there](docs/remote.md) and fetch the result.

## Privacy

Your files are converted on your own machine and aren't uploaded. `marker` goes online to download models and a Swedish word list (for handwriting), and, at most once a day on Linux and macOS, to ask PyPI if there's an update (`MARKER_UPDATE_CHECK=0` turns that off).

Two optional features do send files elsewhere: remote mode copies them to a machine you own, and with `mdconv` Claude reads the converted text.

## Troubleshooting

Run `marker check` first. It says what is broken, and `marker repair` fixes most of it.

| Problem | Fix |
|---|---|
| `marker: command not found` | Open a new terminal. If that doesn't help, run `pipx ensurepath` and open another one. |
| `marker` shows completely different options | Marker's own command replaced this one. On Linux and macOS, run `~/.local/share/marker-tools/marker_remote.sh repair`. On Windows, run the installer again. |
| `add --queue` | You gave it several files. Add `--queue` to the command. |
| `no such file` | Check the path, and put quotes around it if it has spaces. |
| `bad substitution` on macOS | Run `brew install bash`, then open a new terminal. |
| The computer runs out of memory or gets very slow | Convert fewer pages at a time: `marker --chunks 10 document.pdf` (Linux and macOS). |
| `marker check` says the README is tested with another version | Normal after `marker update`, which installs versions newer than the tested ones. Only a problem if conversions fail. |
| `SERVER DIED` | Run the command again. Pages from the failed run can be wrong or empty. |

More error messages and the known issues are in [docs/troubleshooting.md](docs/troubleshooting.md).

## Notes

I work on this in my spare time, so updates land when I get to them. Found a bug or have an idea? Open an issue or send a PR. Say which OS, GPU and RAM you have and what kind of file it was (PDF, scan, image folder), and include the full terminal output.

## Contributing

Bug reports, ideas and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) explains how to get started. Everyone taking part in the project is expected to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Support

If it's useful to you, starring the repo or buying me a coffee on [Ko-fi](https://ko-fi.com/smiiles) helps keep it going.

Questions, bugs or feature requests: open an [issue](https://github.com/Smiiiles/marker-tools/issues), or email [smiles.foil072@passinbox.com](mailto:smiles.foil072@passinbox.com).

## License

The code in this repo is GPL-3.0, see [LICENSE](LICENSE). The Marker, Surya and Chandra models have their own license: free for research, personal use and small companies, see [Marker's README](https://github.com/datalab-to/marker#readme) for the limits.

Written with Claude Opus 5.5, by Smiles and Bruno.
