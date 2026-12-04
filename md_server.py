"""
md_server.py - run llama-server for Marker/Surya ourselves instead of letting surya spawn it.

Why: surya's own spawn uses --parallel 8 and a 98k context (8 x 12288 KV cache) no matter how
much RAM the machine has, never restarts a dead server, and tears it down on every run.
This script sizes the server to the machine, keeps it alive, and restarts it if it dies.

usage:
  md_server.py run -- COMMAND [ARGS...]   ensure server, run COMMAND against it, retry on failure
  md_server.py ensure | start | stop | status | parallel

Environment (all optional):
  LLAMA_CPP_BINARY        path to llama-server (also read from ~/.config/marker/env)
  MD_PARALLEL=N           force the number of parallel slots
  MD_MAX_SLOTS=N          overrides the RAM tiers with the slot count md_bench.py found for this machine
  MD_PROFILE=eco          power-save: half the slots, half the CPU threads
  MD_CTX_PER_SLOT=12288   KV context per slot (surya recommends 12288; lower can truncate pages)
  MD_NGL=99               GPU layers (0 = CPU only)
  MD_NO_MMPROJ_OFFLOAD=1  keep the vision encoder off the GPU
  MD_LLAMA_ARGS="..."     extra llama-server flags
  MD_SERVER_KEEP=1        leave the server running after `run` finishes (default: stop it, frees RAM)
  MD_RETRIES=4            how often `run` retries COMMAND after a failure
  MD_HEARTBEAT=30         seconds between "... Ns" lines while a command runs (0 = off)
  MD_LOGOS=0              do not strip repeated logos after a marker_single run
  MD_HEADERS=1            keep running page headers (by default only real headings at the top of a page stay)
  MD_FIRST_PAGE=N         number a PDF's pages from N instead of its own page labels
  MD_PORT=18765
  MD_SERVER_MODEL=chandra serve Chandra OCR 2 (handwriting) instead of Surya: own port (CHANDRA_PORT, 18766),
                          state and log; CHANDRA_GGUF_REPO / _MODEL_FILE / _MMPROJ_FILE pick the model,
                          CHANDRA_PARALLEL the slots (default 1), CHANDRA_CTX the context per slot (16384),
                          CHANDRA_NGL forces GPU layers (default: llama.cpp fits them to free VRAM)
"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

HOST = "127.0.0.1"
PORT = int(os.environ.get("MD_PORT", "18765"))
BASE = f"http://{HOST}:{PORT}"
try:   # follow whatever model the installed surya expects, so upgrading surya-ocr upgrades the model too
    from surya.settings import settings as _ss
    _DEF = (_ss.SURYA_MODEL_CHECKPOINT, _ss.SURYA_GGUF_REPO, _ss.SURYA_GGUF_MODEL_FILE, _ss.SURYA_GGUF_MMPROJ_FILE)
except Exception:
    _DEF = ("datalab-to/surya-ocr-2.5", "datalab-to/surya-ocr-2.5-gguf", "surya-2.5.gguf", "surya-2.5-mmproj.gguf")
ALIAS = os.environ.get("SURYA_MODEL_CHECKPOINT", _DEF[0])   # surya refuses to attach if the model name differs
CHANDRA_DEF = ("prithivMLmods/chandra-ocr-2-GGUF", "chandra-ocr-2.Q4_K_M.gguf", "chandra-ocr-2.mmproj-f16.gguf")
PROFILE = "surya"


def apply_profile():
    """MD_SERVER_MODEL=chandra switches every per-server setting to the Chandra server."""
    global PROFILE, PORT, BASE, ALIAS, STATE_FILE, LOG_FILE
    PROFILE = os.environ.get("MD_SERVER_MODEL", "surya")
    if PROFILE == "chandra":
        PORT = int(os.environ.get("CHANDRA_PORT", "18766"))
        BASE = f"http://{HOST}:{PORT}"
        ALIAS = "chandra"
        STATE_FILE = STATE_DIR / "md_server_chandra.json"
        LOG_FILE = STATE_DIR / "md_server_chandra.log"


def save_env(values):
    """Write KEY=value lines into this machine's env file, replacing old lines for the same keys.
    Benches call this so their result applies without anyone copying it. MD_BENCH_SAVE=0 only prints."""
    f = config_dir() / "env"
    if os.environ.get("MD_BENCH_SAVE", "1") == "0":
        print(f"\nMD_BENCH_SAVE=0, so not saved. Add to {f}:")
        for k, v in values.items():
            print(f"{'' if os.name == 'nt' else 'export '}{k}={v}")
        return
    old = f.read_text(encoding="utf-8-sig").splitlines() if f.is_file() else []
    keep = [l for l in old if not re.match(r"\s*(?:export\s+)?(" + "|".join(map(re.escape, values)) + r")=", l)]
    keep += [f"{'' if os.name == 'nt' else 'export '}{k}={v}" for k, v in values.items()]
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("\n".join(keep) + "\n", encoding="utf-8")
    print(f"\nsaved to {f}:")
    for k, v in values.items():
        print(f"  {k}={v}")


def config_dir():
    if os.name == "nt":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "marker"
    return Path.home() / ".config" / "marker"


if os.name == "nt":
    STATE_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "marker" / "cache"
else:
    STATE_DIR = Path.home() / ".cache" / "datalab" / "surya"
STATE_FILE = STATE_DIR / "md_server.json"
LOG_FILE = STATE_DIR / "md_server.log"
LOCK = threading.RLock()


class Fail(Exception):
    pass


def say(msg):
    print(f"[md-server] {msg}", flush=True)


# ---- environment ----------------------------------------------------------------------
os.environ.setdefault("SURYA_INFERENCE_TIMEOUT_SECONDS", "1800")
os.environ.setdefault("SURYA_MAX_TOKENS_FULL_PAGE", "6144")
if os.name == "nt":
    os.environ.setdefault("PYTHONUTF8", "1")   # child processes write UTF-8 into our pipe, not cp1252

def load_env_file():
    f = config_dir() / "env"
    if not f.is_file():
        return
    for line in f.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        m = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$", line)
        if m:
            v = m.group(2).strip().strip("'\"")
            os.environ.setdefault(m.group(1), os.path.expandvars(os.path.expanduser(v)))


def memory_gb():
    """(total_gb, available_gb or None)"""
    if os.name == "nt":
        import ctypes

        class MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        s = MS()
        s.dwLength = ctypes.sizeof(MS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
        return s.ullTotalPhys / 2**30, s.ullAvailPhys / 2**30
    total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    avail = None
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                avail = int(line.split()[1]) / 2**20
    except OSError:
        pass
    return total, avail


def choose_parallel():
    if PROFILE == "chandra":   # one page needs a lot of context and compute: md_bench.py handwriting picks this
        return max(1, int(os.environ.get("CHANDRA_PARALLEL", "1")))
    if os.environ.get("MD_PARALLEL"):
        return max(1, int(os.environ["MD_PARALLEL"]))
    total, _ = memory_gb()
    # RAM tiers, unless md_bench.py found a better number for THIS machine (MD_MAX_SLOTS).
    # No free-RAM limiter: one slot costs well under 0.2 GB, so fewer slots would only make it slower.
    if os.environ.get("MD_MAX_SLOTS"):
        p = int(os.environ["MD_MAX_SLOTS"])
    else:
        p = 2 if total <= 9 else 4 if total <= 17 else 6 if total <= 24 else 8
    if os.environ.get("MD_PROFILE") == "eco":
        p = max(1, p // 2)
    return p


# ---- server state ---------------------------------------------------------------------

def get(path, timeout=2.0):
    try:
        with urllib.request.urlopen(BASE + path, timeout=timeout) as r:
            return r.status, r.read()
    except Exception:
        return None, b""


def healthy():
    return get("/health")[0] == 200


def model_ok():
    status, body = get("/v1/models")
    try:
        return status == 200 and ALIAS in [m.get("id") for m in json.loads(body).get("data", [])]
    except Exception:
        return False


def read_state():
    try:
        return json.loads(STATE_FILE.read_text())
    except Exception:
        return {}


def pid_alive(pid):
    if os.name == "nt":   # never os.kill on Windows: it terminates the process
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        done, _ = os.waitpid(pid, os.WNOHANG)   # reap if it is our child
        if done == pid:
            return False
    except ChildProcessError:
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def log_tail(n=40):
    try:
        return "\n".join(LOG_FILE.read_text(errors="replace").splitlines()[-n:])
    except OSError:
        return "(no log)"


# ---- starting / stopping --------------------------------------------------------------

def find_binary():
    b = os.environ.get("LLAMA_CPP_BINARY") or "llama-server"
    if os.path.isfile(b):
        return b
    found = shutil.which(b)
    if found:
        return found
    raise Fail("llama-server not found. Set LLAMA_CPP_BINARY (e.g. in ~/.config/marker/env).")


def gguf_paths():
    from huggingface_hub import hf_hub_download
    if PROFILE == "chandra":
        repo = os.environ.get("CHANDRA_GGUF_REPO", CHANDRA_DEF[0])
        files = (os.environ.get("CHANDRA_GGUF_MODEL_FILE", CHANDRA_DEF[1]),
                 os.environ.get("CHANDRA_GGUF_MMPROJ_FILE", CHANDRA_DEF[2]))
    else:
        m, p = os.environ.get("SURYA_GGUF_LOCAL_MODEL_PATH"), os.environ.get("SURYA_GGUF_LOCAL_MMPROJ_PATH")
        if m and p and os.environ.get("MD_MODEL") != "f16":
            return m, p
        repo = os.environ.get("SURYA_GGUF_REPO", _DEF[1])
        files = (os.environ.get("SURYA_GGUF_MODEL_FILE", _DEF[2]),
                 os.environ.get("SURYA_GGUF_MMPROJ_FILE", _DEF[3]))
    out = []
    for fn in files:
        try:
            out.append(hf_hub_download(repo_id=repo, filename=fn, local_files_only=True))
        except Exception:
            out.append(hf_hub_download(repo_id=repo, filename=fn))
    return tuple(out)


def help_text(binary):
    try:
        r = subprocess.run([binary, "--help"], capture_output=True, text=True, timeout=60)
        return (r.stdout or "") + (r.stderr or "")
    except Exception:
        return ""


def guard(cmd):
    """Linux: soft memory ceiling (throttles, never kills). Best effort - silently skipped if unavailable."""
    if sys.platform.startswith("linux") and shutil.which("systemd-run"):
        high = f"MemoryHigh={int(memory_gb()[0] * 0.7 * 1024)}M"
        pre = ["systemd-run", "--user", "--scope", "--quiet", "-p", high]
        if subprocess.run(pre + ["true"], capture_output=True).returncode == 0:
            return pre + cmd
    return cmd


def kill_pid(pid):
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    for _ in range(30):
        if not pid_alive(pid):
            return
        time.sleep(0.5)
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def stop(surya=False):
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    with LOCK:
        pid = read_state().get("pid")
        if pid and pid_alive(pid):
            kill_pid(pid)
            say(f"stopped server (pid {pid})")
        STATE_FILE.unlink(missing_ok=True)
        if surya:
            for spid in surya_pids():
                kill_pid(spid)
                say(f"stopped surya server (pid {spid})")


def start():
    with LOCK:
        binary = find_binary()
        model, mmproj = gguf_paths()
        parallel = choose_parallel()
        chandra = PROFILE == "chandra"
        ctx = parallel * int(os.environ.get("CHANDRA_CTX" if chandra else "MD_CTX_PER_SLOT", "16384" if chandra else "12288"))
        helptxt = help_text(binary)
        ngl = os.environ.get("CHANDRA_NGL") if chandra else os.environ.get("MD_NGL", "99")
        cmd = [binary, "-m", model, "--mmproj", mmproj] + (["-ngl", ngl] if ngl else []) + [
               "--host", HOST, "--port", str(PORT), "--parallel", str(parallel),
               "--ctx-size", str(ctx), "--alias", ALIAS, "--jinja"]
        if chandra:   # Chandra is Qwen3.5-based: answer directly (no thinking), and give it enough image tokens
            if "--reasoning-format" in helptxt:
                cmd += ["--reasoning-format", "none"]
            if "--chat-template-kwargs" in helptxt:
                cmd += ["--chat-template-kwargs", '{"enable_thinking":false}']
            if "--image-min-tokens" in helptxt:
                cmd += ["--image-min-tokens", "1024"]
        if "--cache-ram" in helptxt:   # host-RAM prompt cache (default 8 GiB in recent builds); useless for OCR
            cmd += ["--cache-ram", "0"]
        if os.environ.get("MD_NO_MMPROJ_OFFLOAD") == "1" and "--no-mmproj-offload" in helptxt:
            cmd.append("--no-mmproj-offload")
        if os.environ.get("MD_PROFILE") == "eco":
            cmd += ["-t", str(max(1, (os.cpu_count() or 2) // 2))]
        cmd += os.environ.get("MD_LLAMA_ARGS", "").split()
        cmd = guard(cmd)

        STATE_DIR.mkdir(parents=True, exist_ok=True)
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > 5_000_000:
            LOG_FILE.unlink()
        fp = open(LOG_FILE, "ab")
        fp.write(f"\n=== {time.ctime()} ===\n{' '.join(cmd)}\n".encode())
        fp.flush()
        kw = {"creationflags": 0x00000008 | 0x00000200} if os.name == "nt" else {"start_new_session": True}
        proc = subprocess.Popen(cmd, stdout=fp, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **kw)
        state = {"pid": proc.pid, "port": PORT, "parallel": parallel, "ctx": ctx}
        STATE_FILE.write_text(json.dumps(state))
        say(f"starting llama-server: {parallel} slots, ctx {ctx}, pid {proc.pid}")

        deadline = time.time() + int(os.environ.get("MD_STARTUP_TIMEOUT", "600"))
        while time.time() < deadline:
            if proc.poll() is not None:
                STATE_FILE.unlink(missing_ok=True)
                raise Fail(f"llama-server exited during startup (code {proc.returncode}). Log tail:\n{log_tail()}")
            if healthy():
                say("server ready")
                return state
            time.sleep(1)
        kill_pid(proc.pid)
        STATE_FILE.unlink(missing_ok=True)
        raise Fail(f"llama-server not healthy after startup timeout. Log tail:\n{log_tail()}")


def ensure():
    """Returns (state, started_now)."""
    with LOCK:
        if healthy() and model_ok():
            st = read_state()
            if not st.get("parallel"):
                raise Fail(f"something else already serves on port {PORT}; stop it or set MD_PORT")
            return st, False
        pid = read_state().get("pid")
        if pid and pid_alive(pid):   # alive but not answering: hung, replace it
            say("server not answering, replacing it")
            stop()
        return start(), True


def surya_pids():
    """Surya's own layout/ocr_error servers, which surya starts and never stops."""
    if os.name == "nt":
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Get-CimInstance Win32_Process | Where-Object Name -eq 'python.exe' | "
                            "ForEach-Object { '{0} {1}' -f $_.ProcessId, $_.CommandLine }"],
                           capture_output=True, text=True, errors="replace", creationflags=0x08000000)
        pids = set()
        for line in r.stdout.splitlines():
            pid, _, cmd = line.strip().partition(" ")
            if pid.isdigit() and re.search(r"surya[\\/.][a-z_]+[\\/.]server", cmd):
                pids.add(int(pid))
        return pids
    r = subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", r"surya\.[a-z_]+\.server"], capture_output=True, text=True)
    return {int(x) for x in r.stdout.split()}


# ---- running a command against the server ---------------------------------------------

class Watchdog(threading.Thread):
    """Restarts the server if its process dies mid-run. Checks the PID, not /health,
    because /health can time out under heavy load and must never trigger a false restart."""

    def __init__(self):
        super().__init__(daemon=True)
        self.halt = threading.Event()
        self.restarts = 0

    def run(self):
        while not self.halt.wait(5):
            with LOCK:
                pid = read_state().get("pid")
                if pid and not pid_alive(pid) and self.restarts < int(os.environ.get("MD_MAX_RESTARTS", "5")):
                    self.restarts += 1
                    say(f"SERVER DIED. Log tail:\n{log_tail(15)}\nrestarting ({self.restarts})...")
                    try:
                        ensure()
                    except Exception as e:
                        say(f"restart failed: {e}")


def marker_folder(cmd):
    """Folder marker_single writes to for this command (OUTPUT_DIR/NAME), or None."""
    if len(cmd) < 2 or Path(cmd[0]).stem != "marker_single":
        return None
    out = None
    for i, a in enumerate(cmd):
        if a == "--output_dir" and i + 1 < len(cmd):
            out = cmd[i + 1]
        elif a.startswith("--output_dir="):
            out = a.split("=", 1)[1]
    if out is None:
        return None
    return Path(out).expanduser() / Path(cmd[1]).stem


def prune_meta(cmd):
    """marker_single always writes NAME_meta.json next to the .md and has no flag to skip it.
    Nothing here reads it, so remove it after a successful run."""
    folder = marker_folder(cmd)
    if folder is None:
        return
    try:
        (folder / f"{folder.name}_meta.json").unlink(missing_ok=True)
    except OSError as e:
        say(f"could not remove {folder.name}_meta.json: {e}")


def strip_logos(cmd):
    """Remove images that repeat on several pages (logos) from the output folder of a successful
    marker_single run, see md_logos.py. A failure here never fails the run. MD_LOGOS=0 turns it off."""
    folder = marker_folder(cmd)
    if folder is None or os.environ.get("MD_LOGOS") == "0" or not folder.is_dir():
        return
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import md_logos
        md_logos.strip(folder)
    except Exception as e:   # numpy or Pillow missing, unreadable image, ...
        say(f"logo stripping skipped: {e}")


def rotate_images(cmd):
    """Turn sideways or upside-down images upright (md_rotate.py). A failure here never fails the run."""
    folder = marker_folder(cmd)
    if folder is None or os.environ.get("MD_ROTATE") == "0" or not folder.is_dir():
        return
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import md_rotate
        md_rotate.rotate(folder)
    except Exception as e:
        say(f"image rotation skipped: {e}")


def fix_lists_md(cmd):
    """Marker repeats a list item's printed bullet or number after the Markdown marker ('- • text', '1. 1. text').
    Clean the .md of a successful marker_single run with md_book.fix_lists. A failure here never fails the run."""
    folder = marker_folder(cmd)
    if folder is None or not folder.is_dir():
        return
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from md_book import fix_lists
        for md in folder.glob("*.md"):
            md.write_text(fix_lists(md.read_text(encoding="utf-8")), encoding="utf-8")
    except Exception as e:
        say(f"list cleanup skipped: {e}")


def header_flags(cmd):
    """Marker hides the top line of a page when it looks like a running header, and a real heading there
    goes with it. Keep page headers and let md_headers.py drop the real running ones, which needs page
    separators: pagination is always on, page_numbers removes it again when the run did not ask for it.
    Returns (cmd, pagination asked for)."""
    if marker_folder(cmd) is None:
        return cmd, True
    asked = "--MarkdownRenderer_paginate_output" in cmd
    extra = [f for f in ("--keep_pageheader_in_output", "--MarkdownRenderer_paginate_output") if f not in cmd]
    return cmd + extra, asked


def headers_md(cmd):
    """Drop real running headers and put back headings Marker hid (md_headers.py). Never fails the run."""
    folder = marker_folder(cmd)
    if folder is None or not folder.is_dir():
        return
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import md_headers
        for md in folder.glob("*.md"):
            md.write_text(md_headers.fix(md.read_text(encoding="utf-8"), cmd[1]), encoding="utf-8")
    except Exception as e:
        say(f"heading check skipped: {e}")


def page_numbers(cmd, asked=True):
    """Turn Marker's page separators into printed page numbers (md_book.page_marks), or remove them when
    the run did not ask for pagination. A failure here never fails the run."""
    folder = marker_folder(cmd)
    if folder is None or "--MarkdownRenderer_paginate_output" not in cmd or not folder.is_dir():
        return
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from md_book import page_label_fn, page_marks
        first = os.environ.get("MD_FIRST_PAGE")
        fn = page_label_fn(cmd[1], int(first) if first else None) if asked else (lambda n: None)
        for md in folder.glob("*.md"):
            md.write_text(page_marks(md.read_text(encoding="utf-8"), fn), encoding="utf-8")
    except Exception as e:
        say(f"page numbers skipped: {e}")


class Heartbeat(threading.Thread):
    """Prints an elapsed-time line every MD_HEARTBEAT seconds (default 30), so a long run visibly lives."""

    def __init__(self, every):
        super().__init__(daemon=True)
        self.every = every
        self.halt = threading.Event()
        self.t0 = time.monotonic()

    def run(self):
        while not self.halt.wait(self.every):
            say(f"... {int(time.monotonic() - self.t0)}s")


TOTAL_TIME = re.compile(r"(Total time: )(\d+(?:\.\d+)?)(?![\d.shm])")


def hms(t):
    """74.05 -> '1m 14.1s', 4189.7 -> '1h 9m 49.7s'."""
    t = round(float(t), 1)
    h, rest = divmod(t, 3600)
    m, s = divmod(rest, 60)
    if h:
        return f"{int(h)}h {int(m)}m {s:.1f}s"
    if m:
        return f"{int(m)}m {s:.1f}s"
    return f"{s:.1f}s"


def tidy(text):
    """Marker prints 'Total time: 4189.70545'. Show it as 'Total time: 1h 9m 49.7s'."""
    return TOTAL_TIME.sub(lambda m: f"{m.group(1)}{hms(m.group(2))}", text)


def run_filtered(cmd, env):
    """Run COMMAND and pass its output through with tidy(). Output goes on at every newline or
    carriage return, so progress bars still update live."""
    p = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out = sys.stdout.buffer
    buf = b""
    try:
        while True:
            chunk = os.read(p.stdout.fileno(), 4096)
            if not chunk:
                break
            buf += chunk
            cut = max(buf.rfind(b"\n"), buf.rfind(b"\r"))
            if cut >= 0:
                out.write(tidy(buf[:cut + 1].decode("utf-8", "replace")).encode("utf-8"))
                out.flush()
                buf = buf[cut + 1:]
        if buf:
            out.write(tidy(buf.decode("utf-8", "replace")).encode("utf-8"))
            out.flush()
        return p.wait()
    except KeyboardInterrupt:
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()
        raise


def run(cmd):
    if not cmd:
        raise Fail("usage: md_server.py run -- COMMAND [ARGS...]")
    attempts = int(os.environ.get("MD_RETRIES", "4"))
    keep = os.environ.get("MD_SERVER_KEEP") == "1"
    pre_surya = surya_pids()
    started = False
    dog = Watchdog()
    beat = Heartbeat(int(os.environ.get("MD_HEARTBEAT", "30")))
    if beat.every > 0:
        beat.start()
    rc = 1
    cmd, asked = header_flags(cmd)
    try:
        for n in range(1, attempts + 1):
            st, s = ensure()
            started = started or s
            if not dog.is_alive():
                dog.start()
            env = dict(os.environ, SURYA_INFERENCE_URL=f"{BASE}/v1", SURYA_INFERENCE_PARALLEL=str(st["parallel"]),
                       SURYA_INFERENCE_KEEP_ALIVE="0", KEEP_ALIVE="0",
                       MD_PY=sys.executable)   # KEEP_ALIVE=0: md_book would pkill our server
            before = dog.restarts
            try:
                rc = run_filtered(cmd, env)
            except KeyboardInterrupt:
                say("interrupted")
                return 130
            if rc == 0:
                break
            if rc > 0 and dog.restarts == before and healthy():
                say(f"command failed (exit {rc}) but the server is fine, so this is not retried")
                break
            say(f"command failed (exit {rc}), attempt {n}/{attempts}")
        if dog.restarts:
            say(f"WARNING: server died and was restarted {dog.restarts}x during this run. "
                "Pages in flight at that moment may be wrong or empty - skim the output, and delete "
                "the affected part's folder under .work/out/ and rerun to redo it.")
        if rc == 0 and PROFILE != "chandra":
            prune_meta(cmd)
            strip_logos(cmd)
            rotate_images(cmd)
            fix_lists_md(cmd)
            headers_md(cmd)
            page_numbers(cmd, asked)
        return rc
    finally:
        dog.halt.set()
        beat.halt.set()
        if started and not keep:
            stop()
        if not keep:
            for pid in surya_pids() - pre_surya:
                kill_pid(pid)
                say(f"stopped surya server (pid {pid})")


def main():
    load_env_file()
    apply_profile()
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        return 2
    c = a[0]
    try:
        if c == "run":
            return run(a[2:] if len(a) > 1 and a[1] == "--" else a[1:])
        if c == "ensure":
            st, _ = ensure()
            print(json.dumps(st))
        elif c == "start":
            print(json.dumps(start()))
        elif c == "stop":
            stop(surya=True)
        elif c == "status":
            st = read_state()
            print(f"healthy={healthy()} model_ok={model_ok()} state={st}")
            print(f"would use {choose_parallel()} slots on this machine now")
            print("--- log tail ---\n" + log_tail(15))
        elif c == "parallel":
            print(choose_parallel())
        else:
            print(__doc__)
            return 2
    except Fail as e:
        print(f"[md-server] ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
