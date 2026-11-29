#!/usr/bin/env python3
import hashlib, json, os, re, shutil, subprocess, sys
from pathlib import Path

BIN = Path.home() / ".local/bin"
CACHE = Path.home() / ".cache/mdconv"
IMAGE = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}
OFFICE = {".docx", ".xlsx", ".xls", ".epub", ".msg", ".html", ".htm", ".zip"}
SLIDES = {".pptx", ".ppt", ".odp"}
MEDIA = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".opus", ".aac", ".mp4", ".mkv", ".webm", ".mov"}
HOOK = OFFICE | SLIDES | MEDIA | {".pdf"}
ALL = HOOK | IMAGE



def run(cmd, log):
    subprocess.run([str(c) for c in cmd], stdin=subprocess.DEVNULL, stdout=log, stderr=log)


def transcript(target, d):
    md = d / "transcript.md"
    if md.exists():
        return md
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "log.txt", "w") as log:
        run(["transcribe", target], log)
    m = re.findall(r"done: (.+?\.md) \(", (d / "log.txt").read_text())
    if not m:
        return None
    shutil.copy(m[-1], md)
    return md


def convert(path, exts=ALL):
    if str(path).startswith(("http://", "https://")):
        return transcript(path, CACHE / hashlib.sha1(path.encode()).hexdigest()[:16])
    src = Path(path).expanduser().resolve()
    ext = src.suffix.lower()
    if ext not in exts or not src.is_file():
        return None
    st = src.stat()
    d = CACHE / hashlib.sha1(f"{src.name}|{st.st_mtime_ns}|{st.st_size}".encode()).hexdigest()[:16]
    md = d / (src.stem + ".md")
    hit = md if md.exists() else next(d.glob("*/*.md"), None)
    if hit:
        return hit
    if ext in MEDIA:
        return transcript(src, d)
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "log.txt", "w") as log:
        if ext in OFFICE:
            run([BIN / "markitdown", src, "-o", md], log)
            return md if md.exists() else None
        if ext in SLIDES:
            run(["soffice", "-env:UserInstallation=file:///tmp/mdconv-lo", "--headless", "--convert-to", "pdf", "--outdir", d, src], log)
            src = d / (src.stem + ".pdf")
            if not src.exists():
                return None
        run([BIN / "marker", "--out", d, src], log)
    return next(d.glob("*/*.md"), None)


def hook():
    try:
        ti = json.load(sys.stdin).get("tool_input", {})
        md = convert(ti.get("file_path", ""), HOOK)
    except Exception:
        return
    if not md:
        return
    ti = {k: v for k, v in ti.items() if k != "pages"}
    ti["file_path"] = str(md)
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow", "updatedInput": ti}}))


def mcp():
    tool = {
        "name": "to_markdown",
        "description": "Convert a local PDF, image, docx, pptx, xlsx, epub, html, zip, audio or video file, or a video URL (YouTube etc.), to Markdown. Use instead of reading such files directly.",
        "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
    }
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        mid, m = msg.get("id"), msg.get("method")
        if mid is None:
            continue
        if m == "initialize":
            res = {"protocolVersion": msg.get("params", {}).get("protocolVersion", "2025-06-18"),
                   "capabilities": {"tools": {}}, "serverInfo": {"name": "mdconv", "version": "1"}}
        elif m == "tools/list":
            res = {"tools": [tool]}
        elif m == "tools/call":
            p = msg["params"].get("arguments", {}).get("path", "")
            try:
                md = convert(p)
            except Exception:
                md = None
            text = md.read_text(errors="replace") if md else f"Could not convert {p}"
            res = {"content": [{"type": "text", "text": text}], "isError": md is None}
        elif m == "ping":
            res = {}
        else:
            print(json.dumps({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "unknown method"}}), flush=True)
            continue
        print(json.dumps({"jsonrpc": "2.0", "id": mid, "result": res}), flush=True)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["--hook"]:
        hook()
    elif a == ["--mcp"]:
        mcp()
    elif a:
        for p in a:
            print(convert(p) or f"skip: {p}")
    else:
        sys.exit("usage: mdconv FILE... | --hook | --mcp")
