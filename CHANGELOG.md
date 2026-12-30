# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.4.2] - 2026-12-30

### Fixed

- `mdconv` on Windows: `transcribe` works when the title has letters like å, ä or ö. It used to answer "Could not convert" although the transcript was made.

### Changed

- `mdconv` MCP server: when `transcribe` fails, the answer includes the last lines of its log.

## [1.4.1] - 2026-12-17

### Changed

- The Linux and macOS installer installs marker-pdf 2.2.1 and surya-ocr 0.24.0, which no longer need PyTorch, so the download is several GB smaller. Windows stays on 2.0.0 and 0.22.1.

### Fixed

- macOS: the installer also installs a newer bash when only the built-in 3.2 is there, which `marker` can't run on. With a too old bash, `marker` now says so instead of failing with `bad substitution`.
- `marker check` no longer fails when marker-pdf or surya-ocr is newer than the tested version, as it is after `marker update`. An older one gives a warning.

## [1.4.0] - 2026-12-17

### Added

- `mdconv` MCP server: a `transcribe` tool for audio, video and video URLs, with optional `language` and `track`.

### Changed

- `mdconv` MCP server: long conversions run in the background instead of timing out. Each call returns within 45 seconds, and calling again picks up the same job.

## [1.3.2] - 2026-12-04

### Added

- Handwriting on Windows: `--handwriting`, `--hw-pages`, automatic re-reading of handwritten pages and `marker bench handwriting` in `marker_win.py` (not tested on Windows yet).
- The installers (and `marker repair` on Windows) install chandra-ocr when it is missing, so handwriting works without extra steps.

### Changed

- The default Chandra model is Q4_K_M (3.1 GB). In the handwriting bench it read as well as Q8_0 and is faster. `marker bench handwriting` can still pick another.
- The Chandra logic is now `md_chandra.py` for every OS; `md_chandra.sh` only starts it.

### Fixed

- Pages without a text layer are found with pypdfium2 when poppler's `pdftotext` is missing.

## [1.3.1] - 2026-12-04

### Changed

- Benches save their pick to the env file on the benchmarked machine (`MD_MAX_SLOTS`, `CHANDRA_GGUF_MODEL_FILE`, `CHANDRA_PARALLEL`). `MD_BENCH_SAVE=0` only prints it.
- Handwriting bench: Chandra's English figure descriptions are left out of the score, it tries the smallest and largest model first and skips the ones in between when the smallest ties, and output is kept in `~/.cache/marker-hwbench/`.

### Fixed

- The env file no longer overrides variables you set in front of a command, so `MARKER_LOCAL=1 marker ...` and the handwriting bench's model choice work as intended. The previous handwriting bench ran every model as the one in the env file.

## [1.3.0] - 2026-12-04

### Added

- `marker bench handwriting` picks the Chandra model (Q4_K_M to BF16, whatever fits in RAM) and slot count for a machine, scored on three real handwritten notebook pages from [GNHK](https://github.com/GoodNotes/GNHK-dataset) (CC BY 4.0) or your own PDF plus answer key. Prints `CHANDRA_GGUF_MODEL_FILE` and `CHANDRA_PARALLEL` for the env file.

### Changed

- Chandra runs under `md_server.py` (`MD_SERVER_MODEL=chandra`, port 18766) with the same crash restarts and memory cap as Surya.
- `marker update` also installs the `bench/` folder.

## [1.2.0] - 2026-12-03

### Added

- Handwriting with Chandra OCR 2. `marker` finds handwritten PDF pages by itself and re-reads only those with Chandra, spliced into the normal result. `marker --handwriting FILE.pdf` reads a whole file with Chandra, `--hw-pages 1-3,7` only some pages. `MD_AUTO_HW=0` turns the automatic part off, `MD_AUTO_HW=dry` only lists the pages. Needs `pipx install chandra-ocr` on the machine that converts.
- `md_svfix.py` repairs split or misread Swedish words in Chandra's output against a frequency list and the words in your own converted notes, in about a second, no model. Every change is logged to `<name>_svfix.log`. English lines are left alone.
- `marker update` pulls the repo, installs every script in it, upgrades marker-pdf and surya-ocr, then does the same on the remote machine. Once a day `marker` says when a newer release is out (it never installs anything by itself; `MARKER_UPDATE_CHECK=0` turns it off).

### Changed

- Surya 2.5: the OCR model now follows the installed surya-ocr, so upgrading surya upgrades the model too. Tested with marker-pdf 2.2.1 and surya-ocr 0.24.0.
- When the remote machine or the share is unreachable, `marker` stops with an error instead of converting on this machine. `marker --local ...` converts here on purpose.

### Fixed

- An `x-systemd.automount` share is mounted before the share check, so a share that went idle after sleep no longer counts as unreachable.

## [1.1.0] - 2026-12-03

### Added

- Windows: `marker setup-claude` sets up mdconv (the Read hook for Claude Code and the `to_markdown` server for the desktop app, Store or classic).
- The Windows installer also installs LibreOffice and MarkItDown.

### Fixed

- A heading at the top of a page is no longer lost. Marker hid it as a running header; now only lines that start many pages are removed, and a check against the PDF's text layer puts back or reports any bold or large line that is still missing.
- Logo filter: big images never group as logos, and skip-folder hits must also match the drawn pixels.
- The installers use prerequisites that are already installed instead of installing new copies.

## [1.0.0] - 2026-11-29

### Added

- First release: one-line installers for Linux, macOS and Windows that set up Marker, Surya, PyTorch, llama.cpp and the `marker` command.

[unreleased]: https://github.com/Smiiiles/marker-tools/compare/v1.4.2...HEAD
[1.4.2]: https://github.com/Smiiiles/marker-tools/compare/v1.4.1...v1.4.2
[1.4.1]: https://github.com/Smiiiles/marker-tools/compare/v1.4.0...v1.4.1
[1.4.0]: https://github.com/Smiiiles/marker-tools/compare/v1.3.2...v1.4.0
[1.3.2]: https://github.com/Smiiiles/marker-tools/compare/v1.3.1...v1.3.2
[1.3.1]: https://github.com/Smiiiles/marker-tools/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/Smiiiles/marker-tools/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/Smiiiles/marker-tools/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/Smiiiles/marker-tools/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/Smiiiles/marker-tools/releases/tag/v1.0.0
