#!/usr/bin/env python3
"""
md_chandra.py - OCR pages with Chandra OCR 2 (better at handwriting than Surya). Linux, macOS, Windows.

usage: md_chandra.py FILE.pdf [OUTDIR] [PAGES]   PAGES like "1-3,7", counted from 1 (default: all pages)
MD_CHANDRA_SPLIT=1: one result per page in OUTDIR/p<N>/ (used to splice pages into a Surya result)

The server runs under md_server.py (MD_SERVER_MODEL=chandra): sized to the machine, restarted if it
dies, memory-capped, stopped afterwards. Model and slots: CHANDRA_GGUF_MODEL_FILE, CHANDRA_PARALLEL
(`marker bench handwriting` picks them). Needs the chandra CLI (pipx install chandra-ocr; the
installers add it). Run it with the marker-pdf venv's Python.
"""
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import md_server  # noqa: E402


def die(msg):
    print(f"md_chandra: {msg}", file=sys.stderr)
    sys.exit(1)


def page_list(spec):
    out = []
    for r in filter(None, spec.split(",")):
        m = re.fullmatch(r"(\d+)-(\d+)", r.strip())
        if m:
            out += range(int(m.group(1)), int(m.group(2)) + 1)
        elif re.fullmatch(r"[1-9]\d*", r.strip()):
            out.append(int(r))
        else:
            die(f"bad page list (count from 1): {spec}")
    return out


def inner(pdf, out, pages):
    exe = shutil.which("chandra") or die("chandra CLI missing: pipx install chandra-ocr")
    api = ["--method", "vllm", "--vllm-api-base", os.environ["SURYA_INFERENCE_URL"], "--vllm-model-name", "chandra"]
    par = max(1, int(os.environ.get("SURYA_INFERENCE_PARALLEL", "1")))
    stem = Path(pdf).stem
    if os.environ.get("MD_CHANDRA_SPLIT") == "1" and pages:
        def done(p):
            f = out / f"p{p}" / stem / f"{stem}.md"
            return f.is_file() and f.stat().st_size > 0

        def one(p):
            print(f">> page {p}", flush=True)
            subprocess.run([exe, pdf, str(out / f"p{p}"), *api, "--page-range", str(p)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if not done(p):
                print(f"md_chandra: no output for page {p}", file=sys.stderr)
            return done(p)

        todo = [p for p in pages if not done(p)]   # a retry skips finished pages
        with ThreadPoolExecutor(par) as ex:
            ok = all(list(ex.map(one, todo)))
        return 0 if ok else 1
    args = [exe, pdf, str(out), *api, "--max-workers", str(par)]
    if pages:
        args += ["--page-range", ",".join(map(str, pages))]
    subprocess.run(args)
    md = out / stem / f"{stem}.md"
    if not (md.is_file() and md.stat().st_size > 0):
        die(f"chandra wrote no Markdown for {pdf} (see the error above)")
    return 0


def main(argv):
    md_server.load_env_file()
    if argv and argv[0] == "--inner":
        pdf, out, spec = argv[1], Path(argv[2]), argv[3] if len(argv) > 3 else ""
        return inner(pdf, out, [int(p) for p in spec.split(",") if p])
    if not argv or not Path(argv[0]).is_file():
        die("usage: md_chandra.py FILE.pdf [OUTDIR] [PAGES]")
    pdf = str(Path(argv[0]).resolve())
    out = Path(argv[1]).expanduser() if len(argv) > 1 else Path.home() / "Downloads" / "Marker"
    pages = page_list(argv[2]) if len(argv) > 2 else []
    shutil.which("chandra") or die("chandra CLI missing: pipx install chandra-ocr")
    srv = str(HERE / "md_server.py")
    subprocess.run([sys.executable, srv, "stop"], capture_output=True)   # free the GPU from Surya first
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, MD_SERVER_MODEL="chandra", MD_HEARTBEAT=os.environ.get("MD_HEARTBEAT", "60"))
    rc = subprocess.run([sys.executable, srv, "run", "--", sys.executable, str(HERE / "md_chandra.py"), "--inner",
                         pdf, str(out), ",".join(map(str, pages))], env=env).returncode
    if rc == 0:
        print(f">> done: {out}")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
