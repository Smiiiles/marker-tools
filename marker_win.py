"""
marker_win.py - the marker command on Windows. ~/.local/bin/marker.cmd runs it with the marker-pdf
venv's python; marker_win.py repair writes that file.

Converts on this machine by default. --server (or MARKER_REMOTE=1) hands the job to the Linux
machine in MARKER_SERVER: the inputs go to it through the SMB share, its own marker runs there
with --local, and the result comes back to ~/Downloads/Marker (or --out).
"""
import importlib.metadata
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

HOME = Path.home()
TOOLS = Path(os.environ.get("LOCALAPPDATA") or HOME / "AppData" / "Local") / "marker" / "tools"
CONFIG = Path(os.environ.get("APPDATA") or HOME / "AppData" / "Roaming") / "marker"
SRV = TOOLS / "md_server.py"
PY = sys.executable
NAMES = ["marker_win.py", "md_server.py", "md_book.py", "md_logos.py", "md_bench.py", "md_rotate.py", "md_headers.py", "mdconv.py",
         "md_chandra.py", "md_hw.py", "md_svfix.py", "md_hwbench.py"]
MEDIA = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}
FORMATS = ("md", "txt", "docx", "odt", "rtf", "html", "epub")
FENCE = "`" * 3
ORIG_PATH = os.environ.get("MARKER_ORIG_PATH") or os.environ.get("PATH", "")

sys.path.insert(0, str(TOOLS))
try:
    import md_server
    md_server.load_env_file()
except ImportError:
    md_server = None

SRC = Path(os.path.expanduser(os.environ.get("MARKER_SRC") or "~/.local/src/marker-tools"))
DOC = SRC / "README.md"
SERVER = os.environ.get("MARKER_SERVER", "")
SHARE = os.environ.get("MARKER_SHARE", "")
RSHARE = os.environ.get("MARKER_REMOTE_SHARE", "").rstrip("/")
RBIN = os.environ.get("MARKER_REMOTE_MARKER", "~/.local/bin/marker")
SSH_CHECK = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=3"]

USAGE = """marker - PDFs and images to Markdown (Windows, local Marker + Surya)

usage:
  marker [options] FILE|FOLDER ...            convert on this machine
  marker --server [options] FILE|FOLDER ...   convert on MARKER_SERVER, the result comes back here
  marker [--server] book [--name NAME] [--dry] FOLDER|PDF ...
  marker [--server] bench [FOLDER|sample] [SLOTS] [ROUNDS] [fresh]
  marker [--server] bench handwriting [PDF ANSWERS.txt] [ROUNDS] [fresh]   picks the Chandra model
  marker check | repair
  marker setup-claude                         auto-convert in Claude: Read hook + to_markdown MCP server

options:
  --server         run on the Linux machine (MARKER_REMOTE=1 makes it the default, --local undoes it)
  --handwriting    read PDFs with Chandra OCR 2 instead of Surya (handwriting); --hw-pages 1-3,7 for
                   some pages. Without it, handwritten pages are found and re-read by themselves
                   (MD_AUTO_HW=0 turns that off, MD_AUTO_HW=dry only lists them)
  --no-ocr         use the PDF's text layer, about 6x faster, plain text PDFs only
  --pages RANGE    only these pages, 0-based: "0-4" or "0,5-10"
  --no-pages       no **[s. N]** page marks
  --first-page N   number a PDF from N
  --no-images      do not extract images
  --headers        keep running headers and footers
  --out DIR        output folder instead of ~/Downloads/Marker
  --queue          several files or a folder, one at a time (MARKER_QUEUE=1 makes it the default)
  -r, --recursive  also take files from subfolders
  --keep-logos     keep repeated logos
  --trash          move converted sources to the Recycle Bin
  --eco            half the slots and CPU threads
  --txt --docx --odt --rtf --html --epub [--md], or --format docx,txt   other formats via pandoc
  --chunks N --pause S   long PDFs a few pages at a time (only with --server on Windows)
  --               pass the rest straight to marker_single
  --marker-help    every marker_single option

Settings: %APPDATA%\\marker\\env, see "Windows" in README.md.
"""


def die(msg):
    print(f"marker: {msg}", file=sys.stderr)
    sys.exit(1)


def setup_path():
    extra = [str(Path(PY).parent)]
    tess = Path(os.environ.get("ProgramFiles") or r"C:\Program Files") / "Tesseract-OCR"
    if tess.is_dir():
        extra.append(str(tess))
    os.environ["MARKER_ORIG_PATH"] = ORIG_PATH
    os.environ["PATH"] = os.pathsep.join(extra + [ORIG_PATH])


def pipx():
    found = shutil.which("pipx", path=ORIG_PATH)
    return [found] if found else ["py", "-3.12", "-m", "pipx"]


def stop_server():
    if SRV.is_file():
        subprocess.run([PY, str(SRV), "stop"], capture_output=True)


def natkey(p):
    stem = re.sub(r"\.[^./\\]+$", "", str(p))
    return [(0, int(t), "") if t.isdigit() else (1, 0, t.lower()) for t in re.split(r"(\d+)", stem)]


def collect(folder, rec):
    files = folder.rglob("*") if rec else folder.iterdir()
    return sorted((f for f in files if f.is_file() and f.suffix.lower() in MEDIA), key=natkey)


# ---- install ---------------------------------------------------------------------------

def doc_scripts():
    if not (SRC / "marker_win.py").is_file():
        return None
    return {n: (SRC / n).read_text(encoding="utf-8").replace("\r\n", "\n")[:-1] for n in NAMES if (SRC / n).is_file()}


def repair():
    found = doc_scripts()
    if found is None:
        die(f"repo not found: {SRC} (git clone https://github.com/Smiiiles/marker-tools there, or set MARKER_SRC in {CONFIG / 'env'})")
    TOOLS.mkdir(parents=True, exist_ok=True)
    (CONFIG / "skip").mkdir(parents=True, exist_ok=True)
    for name in NAMES:
        if name not in found:
            print("MISSING in repo:", name)
            continue
        tmp = TOOLS / (name + ".tmp")
        tmp.write_text(found[name] + "\n", encoding="utf-8", newline="\n")
        os.replace(tmp, TOOLS / name)
        print("wrote", TOOLS / name)
    if (SRC / "bench").is_dir():
        (TOOLS / "bench").mkdir(exist_ok=True)
        for f in (SRC / "bench").iterdir():
            if f.is_file() and f.suffix in (".pdf", ".txt", ".py"):
                shutil.copy2(f, TOOLS / "bench" / f.name)
                print("wrote", TOOLS / "bench" / f.name)
    if not shutil.which("chandra", path=ORIG_PATH):
        print(">> installing chandra-ocr (handwriting OCR)")
        subprocess.run(pipx() + ["install", "chandra-ocr"])
    bindir = HOME / ".local" / "bin"
    bindir.mkdir(parents=True, exist_ok=True)
    exe = bindir / "marker.exe"
    if exe.exists():
        exe.unlink()
        print("removed Marker's own", exe)
    (bindir / "marker.cmd").write_text(f'@"{PY}" "{TOOLS / "marker_win.py"}" %*\r\n', encoding="ascii")
    print("wrote", bindir / "marker.cmd")
    if subprocess.run(pipx() + ["pin", "marker-pdf"], capture_output=True).returncode == 0:
        print("pinned marker-pdf")
    return subprocess.run([PY, str(TOOLS / "marker_win.py"), "check"]).returncode


def json_edit(path, change):
    text = path.read_text(encoding="utf-8-sig") if path.is_file() else ""
    data = json.loads(text) if text.strip() else {}
    if text:
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    change(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print("wrote", path)


def setup_claude():
    """mdconv in Claude: the Read hook for Claude Code and the to_markdown MCP server for the desktop app
    (Store version in %LOCALAPPDATA%\\Packages, the classic one in %APPDATA%\\Claude). Safe to rerun."""
    tool = TOOLS / "mdconv.py"
    if not tool.is_file():
        die("mdconv.py is missing: run marker repair first")
    cmd = f'"{Path(PY).as_posix()}" "{tool.as_posix()}" --hook'   # Claude Code runs hooks in Git Bash

    def hook(data):
        pre = data.setdefault("hooks", {}).setdefault("PreToolUse", [])
        pre[:] = [h for h in pre if not any("mdconv" in x.get("command", "") for x in h.get("hooks", []))]
        pre.append({"matcher": "Read", "hooks": [{"type": "command", "command": cmd, "timeout": 1800}]})

    def mcp(data):
        data.setdefault("mcpServers", {})["mdconv"] = {"command": PY, "args": [str(tool), "--mcp"]}

    json_edit(HOME / ".claude" / "settings.json", hook)
    local = Path(os.environ.get("LOCALAPPDATA") or HOME / "AppData" / "Local")
    apps = sorted(local.glob("Packages/Claude_*/LocalCache/Roaming/Claude"))
    classic = CONFIG.parent / "Claude"
    if classic.is_dir():
        apps.append(classic)
    if not apps:
        print("Claude desktop app not found: only the Claude Code hook is set up")
    for d in apps:
        json_edit(d / "claude_desktop_config.json", mcp)
    print("restart Claude to load it")
    return 0


def check():
    fail = []

    def ok(m):
        print(f"  ok    {m}")

    def bad(m):
        fail.append(m)
        print(f"  FAIL  {m}")

    def warn(m):
        print(f"  warn  {m}")

    print("marker check")
    found = doc_scripts()
    if found is None:
        warn(f"repo not found: {SRC} (marker repair needs it, or set MARKER_SRC)")
    else:
        ok(f"repo: {SRC}")
    for n in NAMES:
        if not (TOOLS / n).is_file():
            bad(f"missing script: {TOOLS / n}")
    if found:
        diff = [n for n in NAMES if n in found and (TOOLS / n).is_file()
                and (TOOLS / n).read_text(encoding="utf-8") != found[n] + "\n"]
        if diff:
            warn(f"differs from the repo: {' '.join(diff)} (git pull, then marker repair)")
        else:
            ok("scripts match the repo")
    hit = shutil.which("marker", path=ORIG_PATH)
    if hit and Path(hit).name.lower() == "marker.cmd":
        ok(f"marker -> {hit}")
    else:
        bad(f"marker resolves to {hit} (a pipx reinstall puts Marker's own marker.exe back): run marker_win.py repair")
    try:
        got = f"{importlib.metadata.version('marker-pdf')} {importlib.metadata.version('surya-ocr')}"
    except importlib.metadata.PackageNotFoundError:
        got = "? ?"
    # the README names the Linux/macOS versions first and the Windows ones last
    pins = re.findall(r"marker-pdf ([0-9.]+)`, `surya-ocr ([0-9.]+)", DOC.read_text(encoding="utf-8")) if DOC.is_file() else []
    want = " ".join(pins[-1]) if pins else got
    nums = [[[int(n) for n in re.findall(r"\d+", v)] for v in s.split()] for s in (got, want)]
    if "?" in got:
        bad("marker-pdf or surya-ocr is not installed")
    elif any(g < w for g, w in zip(*nums)):
        warn(f"marker-pdf/surya-ocr {got} is older than the tested {want}")
    else:
        ok(f"marker-pdf/surya-ocr {got}" + ("" if got == want else f" (newer than the tested {want})"))
    try:
        meta = json.loads((Path(PY).parent.parent / "pipx_metadata.json").read_text(encoding="utf-8"))
        pinned = meta["main_package"].get("pinned")
    except (OSError, ValueError, KeyError):
        pinned = None
    if pinned is True:
        ok("marker-pdf pinned")
    elif pinned is False:
        warn("marker-pdf not pinned (marker repair pins it)")
    else:
        warn("could not read the pipx pin state")
    try:
        import torch
        if torch.cuda.is_available():
            ok(f"torch {torch.__version__} on {torch.cuda.get_device_name(0)}")
        else:
            warn(f"torch {torch.__version__} has no CUDA: Surya's layout model runs on the CPU (see Windows, Install)")
    except Exception as e:
        bad(f"torch does not load: {e}")
    if shutil.which("marker_single"):
        ok("marker_single found")
    else:
        bad("marker_single not found in the marker-pdf venv")
    if md_server is None:
        bad(f"{SRV} does not load")
    else:
        try:
            ok(f"llama-server: {md_server.find_binary()}")
        except md_server.Fail as e:
            bad(str(e))
    if shutil.which("tesseract"):
        ok("tesseract found (image rotation)")
    else:
        warn("tesseract not installed: images are not turned upright")
    st = HOME / ".claude" / "settings.json"
    if st.is_file() and "mdconv" in st.read_text(encoding="utf-8-sig"):
        ok("mdconv Read hook in Claude Code")
    else:
        print("  info  mdconv not set up in Claude (marker setup-claude)")
    if shutil.which("pandoc"):
        ok("pandoc found (--docx, --txt ...)")
    else:
        print("  info  pandoc not installed (optional)")
    if SERVER:
        if not ssh_ok():
            warn(f"{SERVER} not reachable (Tailscale down?): --server does not work right now")
        else:
            ok(f"{SERVER} answers over SSH")
            if share_ok():
                ok(f"share writable: {SHARE}")
            else:
                warn(f"share not writable or not set: {SHARE or 'MARKER_SHARE unset'}")
            if subprocess.run(SSH_CHECK + [SERVER, f"test -x {RBIN}"], capture_output=True).returncode == 0:
                ok(f"remote marker found: {RBIN}")
            else:
                warn(f"remote marker missing on {SERVER}: {RBIN}")
    print("all good" if not fail else "something is broken: run marker repair")
    return 1 if fail else 0


# ---- remote ----------------------------------------------------------------------------

def ssh_ok():
    try:
        return subprocess.run(SSH_CHECK + [SERVER, "true"], capture_output=True, timeout=20).returncode == 0
    except subprocess.TimeoutExpired:
        return False


def share_ok():
    if not SHARE:
        return False
    probe = Path(SHARE) / f".marker-probe-{os.getpid()}"
    try:
        probe.write_text("x")
        probe.unlink()
        return True
    except OSError:
        return False


def remote_ready():
    if not (SERVER and SHARE and RSHARE):
        die(f"--server needs MARKER_SERVER, MARKER_SHARE and MARKER_REMOTE_SHARE in {CONFIG / 'env'}")
    if not ssh_ok():
        die(f"{SERVER} does not answer over SSH (Tailscale down?). Without --server it converts here.")
    if not share_ok():
        die(f"cannot write to {SHARE}")


def job_dirs(prefix=""):
    stamp = prefix + time.strftime("%Y%m%d-%H%M%S") + f"-{os.getpid()}"
    return Path(SHARE) / ".marker" / stamp, f"{RSHARE}/.marker/{stamp}"


def remote_cmd(args):
    return f"{RBIN} " + " ".join(shlex.quote(a) for a in args)


def remote_job(o, inputs):
    remote_ready()
    lj, rj = job_dirs()
    (lj / "out").mkdir(parents=True)
    try:
        rins = []
        for n, p in enumerate(inputs, 1):
            sub = f"in/{n}" if o.mode == "convert" else "in"
            (lj / sub).mkdir(parents=True, exist_ok=True)
            if p.is_dir():
                shutil.copytree(p, lj / sub / p.name)
            else:
                shutil.copy2(p, lj / sub / p.name)
            rins.append(f"{rj}/{sub}/{p.name}")
        args = ["--local"] + (["book", "--name", o.name] if o.mode == "book" else []) + o.fwd
        if o.mode == "convert" and len(inputs) > 1:
            args.append("--queue")
        args += ["--out", f"{rj}/out"] + rins + (["--"] + o.rest if o.rest else [])
        rout = shlex.quote(f"{rj}/out")
        cmd = remote_cmd(args) + "; rc=$?"
        if o.mode == "book":
            built = "~/Downloads/Marker/" + shlex.quote(o.name)
            cmd += f"; if [ ! -e {rout}/{shlex.quote(o.name)} ] && [ -d {built} ]; then cp -r {built} {rout}/ && rm -rf {built}; fi"
        cmd += f"; chcon -R --reference={shlex.quote(RSHARE)} {rout} 2>/dev/null; chmod -R a+rwX {rout} 2>/dev/null; exit $rc"
        print(f">> converting on {SERVER}", flush=True)
        rc = subprocess.run(["ssh", "-t", SERVER, cmd]).returncode
        o.out.mkdir(parents=True, exist_ok=True)
        shutil.copytree(lj / "out", o.out, dirs_exist_ok=True)
        return rc
    finally:
        shutil.rmtree(lj, ignore_errors=True)


# ---- local -----------------------------------------------------------------------------

def convert_local(o, files, out):
    out.mkdir(parents=True, exist_ok=True)
    flags = (["--force_ocr"] if o.ocr else []) + o.mflags + o.rest
    if os.environ.get("MD_PAGES", "1") != "0":
        flags.append("--MarkdownRenderer_paginate_output")
    env = dict(os.environ, MD_SERVER_KEEP="1")
    failed = []
    try:
        for f in files:
            print(f">> {f}", flush=True)
            rc = subprocess.run([PY, str(SRV), "run", "--", "marker_single", str(f), "--output_dir", str(out), *flags],
                                env=env).returncode
            if rc == 130:
                raise KeyboardInterrupt
            if rc:
                failed.append(f)
    finally:
        stop_server()
    if failed:
        print(f"marker: {len(failed)} of {len(files)} files failed:", file=sys.stderr)
        for f in failed:
            print(f"   {f}", file=sys.stderr)
    return 1 if failed else 0


def chandra(pdf, out, pages="", split=False):
    env = dict(os.environ, MD_CHANDRA_SPLIT="1" if split else "0")
    return subprocess.run([PY, str(TOOLS / "md_chandra.py"), str(pdf), str(out), pages], env=env).returncode


def svfix(md):
    if os.environ.get("MD_SVFIX", "1") == "1" and md.is_file():
        subprocess.run([PY, str(TOOLS / "md_svfix.py"), str(md)])


def handwriting_local(o, files):
    bad = [f for f in files if f.suffix.lower() != ".pdf"]
    if bad:
        die(f"--handwriting only takes PDFs: {bad[0]}")
    o.out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for f in files:
        if chandra(f, o.out, o.hwpages):
            print(f"marker: Chandra failed for {f}", file=sys.stderr)
            failed += 1
        svfix(o.out / f.stem / f"{f.stem}.md")
    print(f">> done: {o.out}")
    return 1 if failed else 0


def hw_auto(src, md):
    """Handwritten pages (no text layer, Surya read gibberish) get a second reading with Chandra, spliced in."""
    mode = os.environ.get("MD_AUTO_HW", "1")
    if mode == "0" or src.suffix.lower() != ".pdf":
        return
    r = subprocess.run([PY, str(TOOLS / "md_hw.py"), "check", str(md), str(src)], capture_output=True, text=True)
    pages = r.stdout.strip()
    if r.returncode or not pages:
        return
    print(f">> handwritten pages in {src.name}: {pages}")
    if mode == "dry":
        return
    if not shutil.which("chandra"):
        print("marker: chandra-ocr is not installed (marker repair installs it), keeping Surya's reading", file=sys.stderr)
        return
    tmp = Path(tempfile.mkdtemp(prefix="marker-hw-"))
    try:
        if chandra(src, tmp, pages, split=True):
            print("marker: Chandra failed, keeping Surya's reading", file=sys.stderr)
        if subprocess.run([PY, str(TOOLS / "md_hw.py"), "splice", str(md), str(tmp)]).returncode:
            print("marker: splice failed, keeping Surya's reading", file=sys.stderr)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def pdf_book_local(o, pdfs):
    tmp = Path(tempfile.mkdtemp(prefix="marker-book-"))
    try:
        convert_local(o, pdfs, tmp)
        dest = o.out / o.name
        dest.mkdir(parents=True, exist_ok=True)
        parts = []
        for i, pdf in enumerate(pdfs, 1):
            d = tmp / pdf.stem
            md = d / f"{pdf.stem}.md"
            if not md.is_file():
                print(f"marker: no output for {pdf}, left out", file=sys.stderr)
                continue
            text = md.read_text(encoding="utf-8")
            for img in d.iterdir():
                if img.name == md.name or img.name.endswith("_meta.json"):
                    continue
                new = f"{i:02d}_{img.name}"
                shutil.copy2(img, dest / new)
                text = text.replace(f"]({img.name})", f"]({new})").replace(f'src="{img.name}"', f'src="{new}"')
            parts.append(text.strip())
        if not parts:
            return 1
        (dest / f"{o.name}.md").write_text("\n\n".join(parts) + "\n", encoding="utf-8")
        print(f">> merged {len(parts)} of {len(pdfs)} PDFs into {dest / (o.name + '.md')}")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def trash(p):
    kind = "DeleteDirectory" if p.is_dir() else "DeleteFile"
    lit = str(p).replace("'", "''")
    ps = ("Add-Type -AssemblyName Microsoft.VisualBasic; "
          f"[Microsoft.VisualBasic.FileIO.FileSystem]::{kind}('{lit}', 'OnlyErrorDialogs', 'SendToRecycleBin')")
    if subprocess.run(["powershell", "-NoProfile", "-Command", ps], creationflags=0x08000000).returncode == 0:
        print(f">> trashed {p}")


def finish(o, mds, done):
    others = [f for f in o.fmts if f != "md"]
    for md in mds:
        d, base, good = md.parent, md.stem, True
        for f in others:
            if f == "txt":
                cmd = ["pandoc", "-f", "markdown", "-t", "plain", "--wrap=none", md.name, "-o", f"{base}.txt"]
            elif f == "html":
                cmd = ["pandoc", "-f", "markdown", "-s", "--embed-resources", "--metadata", f"title={base}",
                       md.name, "-o", f"{base}.html"]
            else:
                cmd = ["pandoc", "-f", "markdown", md.name, "-o", f"{base}.{f}"]
            if subprocess.run(cmd, cwd=d).returncode == 0:
                print(f">> wrote {d / (base + '.' + f)}")
            else:
                print(f"marker: {f} failed for {md}, kept the .md", file=sys.stderr)
                good = False
        if others and good and "md" not in o.fmts:
            md.unlink(missing_ok=True)
            (d / f"{base}_meta.json").unlink(missing_ok=True)
            for img in d.iterdir():
                if img.is_file() and img.suffix.lower() in {".jpeg", ".jpg", ".png", ".webp", ".gif"}:
                    img.unlink()
    if o.trash:
        for p in done:
            trash(p)


def convert(o):
    if o.name or o.dry:
        die("--name and --dry only work with marker book")
    files = []
    for p in o.inputs:
        if p.is_dir():
            got = collect(p, o.rec)
            if not got:
                die(f"no PDFs or images in {p} (add -r for subfolders, or use marker book for folders of page images)")
            files += got
        else:
            files.append(p)
    if len(files) > 1:
        if not o.queue:
            die(f"{len(files)} files to convert: add --queue (or MARKER_QUEUE=1 in {CONFIG / 'env'})")
        print(f">> queue: {len(files)} files, one at a time, each into its own folder")
    if o.hw and not o.server:
        return handwriting_local(o, files)
    if o.server:
        remote_job(o, files)
    elif o.chunks:
        die("--chunks is not ported to Windows yet, use it with --server")
    else:
        convert_local(o, files, o.out)
    mds, done = [], []
    for f in files:
        md = o.out / f.stem / f"{f.stem}.md"
        if md.is_file():
            if not o.server:
                hw_auto(f, md)
            mds.append(md)
            done.append(f)
        else:
            print(f"marker: no output for {f}", file=sys.stderr)
    finish(o, mds, done)
    if o.trash:
        for p in o.inputs:
            if p.is_dir():
                try:
                    p.rmdir()
                    print(f">> removed empty folder {p}")
                except OSError:
                    pass
    print(f">> done: {o.out}")
    return 0 if len(done) == len(files) else 1


def book(o):
    files, pdfbook = [], False
    for p in o.inputs:
        if p.is_file():
            pdfbook = True
            files.append(p)
        else:
            got = collect(p, o.rec)
            pdfbook = pdfbook or any(f.suffix.lower() == ".pdf" for f in got)
            files += got
    first = o.inputs[0]
    if not o.name:
        if pdfbook:
            o.name = first.name if first.is_dir() else first.parent.name
        else:
            o.name = first.name if len(o.inputs) == 1 else first.parent.name
    pdfs = []
    if pdfbook:
        pdfs = [f for f in files if f.suffix.lower() == ".pdf"]
        stems = [f.stem for f in pdfs]
        dupes = sorted({s for s in stems if stems.count(s) > 1})
        if dupes:
            die(f"two PDFs share a name, rename one: {', '.join(dupes)}")
        print(f'>> book "{o.name}", {len(pdfs)} PDFs in this order:')
        for n, f in enumerate(pdfs, 1):
            print(f"   {n:2d}  {f}")
        if o.dry:
            return 0
    elif o.dry:
        return subprocess.run([PY, str(TOOLS / "md_book.py"), o.name, *map(str, o.inputs)],
                              env=dict(os.environ, DRY_RUN="1")).returncode
    if o.server:
        if o.rec:
            o.fwd.append("-r")
        remote_job(o, o.inputs)
        res = o.out / o.name
    elif pdfbook:
        pdf_book_local(o, pdfs)
        res = o.out / o.name
    else:
        if o.mflags or o.rest:
            die("file options do not work with marker book on image folders")
        subprocess.run([PY, str(SRV), "run", "--", PY, str(TOOLS / "md_book.py"), o.name, *map(str, o.inputs)])
        res = HOME / "Downloads" / "Marker" / o.name
    mds = sorted(res.glob("*.md")) if res.is_dir() else []
    finish(o, mds, list(o.inputs) if mds else [])
    print(f">> done: {res}")
    return 0 if mds else 1


# ---- bench -----------------------------------------------------------------------------

def bench_sample():
    cache = HOME / ".cache" / "marker-bench"
    pdf, pages = cache / "attention-is-all-you-need-v7.pdf", cache / "pages"
    cache.mkdir(parents=True, exist_ok=True)
    if not pdf.is_file() or pdf.stat().st_size == 0:
        url = "https://arxiv.org/pdf/1706.03762v7"
        print(f">> downloading the bench sample: {url}", file=sys.stderr)
        part = pdf.with_suffix(".part")
        req = urllib.request.Request(url, headers={"User-Agent": "marker-bench"})
        import ssl
        try:
            import certifi
            ctx = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            ctx = ssl.create_default_context()
        with urllib.request.urlopen(req, timeout=120, context=ctx) as r, open(part, "wb") as f:
            shutil.copyfileobj(r, f)
        os.replace(part, pdf)
    if pdf.read_bytes()[:4] != b"%PDF":
        pdf.unlink()
        die("the download is not a PDF, try again")
    if not (pages / ".done").is_file():
        shutil.rmtree(pages, ignore_errors=True)
        pages.mkdir()
        print(">> rendering the sample pages", file=sys.stderr)
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(str(pdf))
        try:
            for i in range(len(doc)):
                doc[i].render(scale=150 / 72).to_pil().save(pages / f"page-{i + 1:02d}.png")
        finally:
            doc.close()
        (pages / ".done").write_text("")
    return pages


def bench_handwriting(args, server):
    own = []
    if len(args) >= 2 and Path(args[0]).is_file() and Path(args[1]).is_file():
        own, args = [Path(args[0]).resolve(), Path(args[1]).resolve()], args[2:]
    if not server:
        return subprocess.run([PY, str(TOOLS / "md_hwbench.py"), *map(str, own), *args]).returncode
    remote_ready()
    print(f">> benchmarking handwriting on {SERVER} (without --server it benchmarks this machine)")
    lj, rj = job_dirs("hwbench-")
    try:
        lj.mkdir(parents=True)
        for p in own:
            shutil.copy2(p, lj / p.name)
        rargs = [f"{rj}/{p.name}" for p in own] + args
        return subprocess.run(["ssh", "-t", SERVER, remote_cmd(["--local", "bench", "handwriting", *rargs])]).returncode
    finally:
        shutil.rmtree(lj, ignore_errors=True)


def bench(args, server):
    if args and args[0] == "handwriting":
        return bench_handwriting(args[1:], server)
    sample = not args or args[0] == "sample" or re.fullmatch(r"[0-9,]+", args[0])
    if server:
        remote_ready()
        print(f">> benchmarking {SERVER} (marker bench without --server benchmarks this machine)")
        if sample:
            return subprocess.run(["ssh", "-t", SERVER, remote_cmd(["--local", "bench", *args])]).returncode
        src = Path(args[0]).resolve()
        if not src.is_dir():
            die(f"not a folder: {src}")
        lj, rj = job_dirs("bench-")
        try:
            shutil.copytree(src, lj / src.name)
            return subprocess.run(["ssh", "-t", SERVER, remote_cmd(["--local", "bench", f"{rj}/{src.name}", *args[1:]])]).returncode
        finally:
            shutil.rmtree(lj, ignore_errors=True)
    if sample:
        if args and args[0] == "sample":
            args = args[1:]
        folder = bench_sample()
    else:
        folder = Path(args[0])
        args = args[1:]
        if not folder.is_dir():
            die(f"not a folder: {folder}")
    if not args or not re.fullmatch(r"[0-9,]+", args[0]):
        gb = md_server.memory_gb()[0]
        slots = "1,2,3,4" if gb < 9.5 else "2,4,6,8" if gb < 19 else "4,6,8,12"
        args = [slots] + args
        print(f">> no slot counts given, comparing {slots} slots (pick your own: marker bench 4,6,8)", file=sys.stderr)
    rc = subprocess.run([PY, str(TOOLS / "md_bench.py"), str(folder), *args]).returncode
    if rc:
        stop_server()
    return rc


# ---- command line ----------------------------------------------------------------------

def parse(argv):
    o = SimpleNamespace(server=os.environ.get("MARKER_REMOTE") == "1", mode="convert", inputs=[],
                        out=HOME / "Downloads" / "Marker", name=None, dry=False, rec=False, trash=False,
                        fmts=[], queue=os.environ.get("MARKER_QUEUE") == "1", chunks=False,
                        ocr=os.environ.get("FORCE_OCR", "1") != "0", mflags=[], fwd=[], rest=[], hw=False, hwpages="")
    i = 0

    def val():
        nonlocal i
        if i + 1 >= len(argv):
            die(f"{argv[i]} needs a value (see marker --help)")
        i += 1
        return argv[i]

    while i < len(argv):
        a = argv[i]
        if a == "--server":
            o.server = True
        elif a == "--local":
            o.server = False
        elif a == "book" and not o.inputs and o.mode == "convert":
            o.mode = "book"
        elif a == "--handwriting":
            o.hw = True
            o.fwd.append(a)
        elif a == "--hw-pages":
            o.hw, o.hwpages = True, val()
            o.fwd += [a, o.hwpages]
        elif a == "--no-ocr":
            o.ocr = False
            os.environ["FORCE_OCR"] = "0"
            o.fwd.append(a)
        elif a == "--pages":
            v = val()
            o.mflags += ["--page_range", v]
            o.fwd += [a, v]
        elif a == "--no-pages":
            os.environ["MD_PAGES"] = "0"
            o.fwd.append(a)
        elif a == "--first-page":
            v = val()
            if not v.isdigit():
                die("--first-page needs a page number")
            os.environ["MD_FIRST_PAGE"] = v
            o.fwd += [a, v]
        elif a == "--no-images":
            o.mflags += ["--MarkdownRenderer_extract_images", "False"]
            o.fwd.append(a)
        elif a == "--headers":
            os.environ["MD_HEADERS"] = "1"
            o.mflags += ["--keep_pagefooter_in_output"]
            o.fwd.append(a)
        elif a == "--out":
            o.out = Path(val()).expanduser()
        elif a == "--name":
            o.name = val()
        elif a == "--dry":
            o.dry = True
        elif a == "--eco":
            os.environ["MD_PROFILE"] = "eco"
            o.fwd.append(a)
        elif a in ("-r", "--recursive"):
            o.rec = True
        elif a == "--keep-logos":
            os.environ["MD_LOGOS"] = "0"
            o.fwd.append(a)
        elif a == "--trash":
            o.trash = True
        elif a.startswith("--") and a[2:] in FORMATS:
            o.fmts.append(a[2:])
        elif a == "--format":
            o.fmts += [f for f in val().split(",") if f]
        elif a in ("--queue", "--batch"):
            o.queue = True
        elif a == "--no-queue":
            o.queue = False
        elif a in ("--chunks", "--pause"):
            v = val()
            o.chunks = True
            o.fwd += [a, v]
        elif a == "--":
            o.rest = argv[i + 1:]
            break
        elif a.startswith("-"):
            die(f"unknown option: {a} (see marker --help)")
        else:
            o.inputs.append(Path(a))
        i += 1
    return o


def main(argv):
    setup_path()
    if not argv or argv[0] in ("-h", "--help"):
        print(USAGE)
        return 0 if argv else 1
    if argv[0] == "--marker-help":
        return subprocess.run(["marker_single", "--help"]).returncode
    if argv[0] == "repair":
        return repair()
    if argv[0] == "check":
        return check()
    if argv[0] == "setup-claude":
        return setup_claude()
    if md_server is None:
        die(f"{SRV} is missing: run marker_win.py repair")
    server = os.environ.get("MARKER_REMOTE") == "1"
    i = 0
    while i < len(argv) and argv[i] in ("--server", "--local"):
        server = argv[i] == "--server"
        i += 1
    if i < len(argv) and argv[i] == "bench":
        return bench(argv[i + 1:], server)
    o = parse(argv)
    if not o.inputs:
        die("nothing to convert (see marker --help)")
    for p in o.inputs:
        if not p.exists():
            die(f"no such file or folder: {p}")
    bad = [f for f in o.fmts if f not in FORMATS]
    if bad:
        die(f"unknown format: {', '.join(bad)} ({', '.join(FORMATS)})")
    if [f for f in o.fmts if f != "md"] and not shutil.which("pandoc"):
        die("other formats need pandoc: winget install -e --id JohnMacFarlane.Pandoc")
    o.inputs = [p.resolve() for p in o.inputs]
    o.out = o.out.resolve()
    return book(o) if o.mode == "book" else convert(o)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        stop_server()
        sys.exit(130)
