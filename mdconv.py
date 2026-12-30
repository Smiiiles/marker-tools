#!/usr/bin/env python3
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, threading
from pathlib import Path

BIN = Path.home() / ".local/bin"
if os.name == "nt":   # Windows: marker_win.py runs with the same marker-pdf python as this script
    LOCAL = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "marker"
    CACHE = LOCAL / "mdconv"
    MARKER = [sys.executable, LOCAL / "tools/marker_win.py"]
    SOFFICE = Path(os.environ.get("ProgramFiles") or r"C:\Program Files") / "LibreOffice/program/soffice.exe"
else:
    CACHE = Path.home() / ".cache/mdconv"
    MARKER = [BIN / "marker"]
    SOFFICE = Path("soffice")
IMAGE = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}
OFFICE = {".docx", ".xlsx", ".xls", ".epub", ".msg", ".html", ".htm", ".zip"}
SLIDES = {".pptx", ".ppt", ".odp"}
MEDIA = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".opus", ".aac", ".mp4", ".mkv", ".webm", ".mov"}
HOOK = OFFICE | SLIDES | MEDIA | {".pdf"}
ALL = HOOK | IMAGE
WAIT = 45   # seconds per MCP call, under the clients' tool timeouts
JOBS = {}



def which(name, fallback):
    return shutil.which(name, path=os.pathsep.join([str(BIN), os.environ.get("PATH", "")])) or fallback


def run(cmd, log):
    subprocess.run([str(c) for c in cmd], stdin=subprocess.DEVNULL, stdout=log, stderr=log)


def read_log(d):
    """transcribe 1.0.2 and older write the log in the Windows code page, newer ones in UTF-8."""
    raw = (d / "log.txt").read_bytes()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def transcript(target, d, opts=()):
    md = d / "transcript.md"
    if md.exists():
        return md
    tr = which("transcribe", None)
    if tr is None:
        return None
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "log.txt", "w", encoding="utf-8", errors="replace") as log:
        run([tr, *opts, target], log)
    text = read_log(d)
    m = re.findall(r"done: (.+?\.md) \(", text)
    if not m:
        raise RuntimeError("\n".join(text.strip().splitlines()[-5:])[-1500:])
    shutil.copy(m[-1], md)
    return md


def convert(path, exts=ALL, opts=()):
    tag = "|".join(opts)
    if str(path).startswith(("http://", "https://")):
        return transcript(path, CACHE / hashlib.sha1((path + tag).encode()).hexdigest()[:16], opts)
    src = Path(path).expanduser().resolve()
    ext = src.suffix.lower()
    if ext not in exts or not src.is_file():
        return None
    st = src.stat()
    if ext not in MEDIA:
        tag = ""
    d = CACHE / hashlib.sha1(f"{src.name}|{st.st_mtime_ns}|{st.st_size}{tag}".encode()).hexdigest()[:16]
    md = d / (src.stem + ".md")
    hit = md if md.exists() else next(d.glob("*/*.md"), None)
    if hit:
        return hit
    if ext in MEDIA:
        return transcript(src, d, opts)
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "log.txt", "w", encoding="utf-8", errors="replace") as log:
        if ext in OFFICE:
            run([which("markitdown", BIN / "markitdown"), src, "-o", md], log)
            return md if md.exists() else None
        if ext in SLIDES:
            lo = (Path(tempfile.gettempdir()) / "mdconv-lo").as_uri()
            run([which("soffice", SOFFICE), f"-env:UserInstallation={lo}", "--headless", "--convert-to", "pdf", "--outdir", d, src], log)
            src = d / (src.stem + ".pdf")
            if not src.exists():
                return None
        run([*MARKER, "--out", d, src], log)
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


def start(path, opts):
    """Run convert in the background. Returns (finished, md); calling again picks up the same job."""
    key = (path, opts)
    if key not in JOBS:
        out = []

        def work():
            try:
                out.append(convert(path, opts=opts))
            except Exception as e:
                out.append(e)

        t = threading.Thread(target=work, daemon=True)
        t.start()
        JOBS[key] = t, out
    t, out = JOBS[key]
    t.join(WAIT)
    if t.is_alive():
        return False, None
    del JOBS[key]
    return True, out[0]


def mcp():
    again = " Long jobs return 'Still running': call again with the same arguments until the text comes back."
    tools = [{
        "name": "to_markdown",
        "description": "Convert a local PDF, image, docx, pptx, xlsx, epub, html or zip file to Markdown. Use instead of reading such files directly." + again,
        "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
    }, {
        "name": "transcribe",
        "description": "Transcribe a video or audio file, or a video URL (YouTube etc.), to text. Use this to transcribe, summarize or quote a video, instead of running the transcribe command in a shell." + again,
        "inputSchema": {"type": "object", "properties": {
            "path": {"type": "string", "description": "Video URL or local file path"},
            "language": {"type": "string", "pattern": "^[a-z]{2,3}$", "description": "Spoken language code (sv, en, de). Default: detected"},
            "track": {"type": "integer", "minimum": 0, "description": "Local video only: audio track number. Default: best English track"}}, "required": ["path"]},
    }]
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
            res = {"tools": tools}
        elif m == "tools/call":
            args = msg["params"].get("arguments", {})
            p, lang, track = args.get("path", ""), args.get("language"), args.get("track")
            opts = ()
            if re.fullmatch("[a-z]{2,3}", str(lang)):
                opts += ("-l", lang)
            if isinstance(track, int) and track >= 0:
                opts += ("-a", str(track))
            done, md = start(p, opts)
            if not done:
                text = f"Still running: {p}. Call again with the same arguments to get the result."
            elif isinstance(md, Path):
                text = md.read_text(encoding="utf-8", errors="replace")
            else:
                text = f"Could not convert {p}" + (f"\n{md}" if md else "")
            res = {"content": [{"type": "text", "text": text}], "isError": done and not isinstance(md, Path)}
        elif m == "ping":
            res = {}
        else:
            print(json.dumps({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "unknown method"}}), flush=True)
            continue
        print(json.dumps({"jsonrpc": "2.0", "id": mid, "result": res}), flush=True)


if __name__ == "__main__":
    for f in (sys.stdin, sys.stdout):
        f.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    if a == ["--hook"]:
        hook()
    elif a == ["--mcp"]:
        mcp()
    elif a:
        for p in a:
            try:
                print(convert(p) or f"skip: {p}")
            except (OSError, RuntimeError) as e:
                print(f"failed: {p}\n{e}")
    else:
        sys.exit("usage: mdconv FILE... | --hook | --mcp")
