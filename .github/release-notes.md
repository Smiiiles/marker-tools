## Install

Linux and macOS:

    curl -fsSL https://github.com/Smiiiles/marker-tools/releases/latest/download/install.sh | bash

Windows (normal PowerShell, not admin):

    irm https://github.com/Smiiiles/marker-tools/releases/latest/download/install.ps1 | iex

The installers set up everything and keep what is already installed. Marker downloads about 1.5 GB of models on the first run.

Already installed: update with `marker update` (Windows: `marker repair`).

## What's new in $VERSION

$CHANGES

## Supported

| Platform | Arch | Notes |
| --- | --- | --- |
| Fedora/Nobara, Ubuntu 24.04+ | x86_64 | NVIDIA: CUDA PyTorch. AMD/Intel: CPU PyTorch, Vulkan llama.cpp. Tested |
| Fedora/Nobara, Ubuntu 24.04+ | aarch64 | CPU llama.cpp. Not tested |
| macOS (Homebrew) | Apple Silicon | Tested on a MacBook Air M3 8 GB |
| Windows 10/11 | x64 | NVIDIA GPU with driver 580+. Office formats (DOCX, PPTX, XLSX, EPUB) go through `--server` or mdconv |

## Files

$FILES

**Full changelog:** [CHANGELOG.md](https://github.com/Smiiiles/marker-tools/blob/main/CHANGELOG.md)
