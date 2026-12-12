# Security policy

## Supported versions

Only the latest release gets fixes.

## Scope

This covers the Python and shell scripts, remote server mode and installers (`install.sh`, `install.ps1`) in this repository, especially installer download URLs, remote server endpoints and file operations on user documents.

Report vulnerabilities in upstream tools or libraries (Marker, Surya, Chandra OCR, PyTorch, llama.cpp, mdconv) to those projects instead, unless the issue comes from how this repository wraps or installs them.

## Verifying releases

No compiled binaries are shipped. Release assets include GitHub build provenance attestations and a `SHA256SUMS` file.

- **Attestation:** `gh attestation verify <file> -R Smiiiles/marker-tools`
- **Checksum:** compare the file's SHA-256 hash against `SHA256SUMS` on the release page

## Reporting a vulnerability

Please don't open a public issue. Use one of these instead:

- **GitHub:** open the Security tab and click Report a vulnerability. This creates a private advisory that only you and I can see.
- **Email:** smiles.foil072@passinbox.com

Include what's affected, how to reproduce it and what an attacker could do with it. Confirmed issues get fixed in a new release, and you get credited in the advisory unless you'd rather stay anonymous.
