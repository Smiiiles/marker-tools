# Remote mode

Lets `marker` hand the conversion to a faster machine you own, and fetch the result back. When that machine or the share isn't reachable it stops with an error instead of converting locally; `marker --local ...` converts on this machine on purpose. An `x-systemd.automount` share is mounted first (the reachability check reads inside it), so a share that went idle after sleep no longer counts as unreachable.

Needs:
- marker-tools installed on the other machine too.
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
- Server or share not reachable: stops with an error and converts nothing. Without `MARKER_SERVER` nothing is tried and everything runs locally.
- `marker --local ...` always converts locally (or `MARKER_LOCAL=1` in front of a command, or in `~/.config/marker/env`). `--help` and `--marker-help` always run locally. `marker bench` benchmarks the remote machine when one is set up (and stops if it is unreachable, instead of measuring the wrong machine); `marker --local bench ...` benchmarks the local one.
- Results the remote machine writes to the shared folder are made readable and deletable for every user (`chmod -R a+rwX`), so the local machine can always fetch and clean them up.
- Results made outside the shared folder (book mode, `--chunks`) are copied into it, not moved: on Fedora `mv` keeps the home folder's SELinux label, and Samba then refuses to serve the files ("Permission denied" when fetching). A stuck job is fixed on the server with `chcon -R --reference=SHARE JOBFOLDER`.
- Output still lands in `~/Downloads/Marker` (or `--out`) on the local machine. Nothing is kept on the shared folder.

Known issue: in book mode with image folders the finished book is moved off the remote machine, so "finished parts are skipped on a rerun" doesn't carry over between remote runs.

## Windows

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
