#!/usr/bin/env python3
"""
md_bench.py - find the best slot count for THIS machine under your normal everyday load.

usage: md_bench.py PATH [SLOTS] [ROUNDS] [fresh]
  PATH    folder of page images, like for marker book. Use at least as many pages as the largest slot
          count, otherwise the extra slots just sit idle and look useless.
  SLOTS   comma list, default 4,8   (if 8 does not beat 4, nothing in between will)
  ROUNDS  default 1 = one pass through the slot counts, a quick look.
          How many SHOULD you run? 1 shows the trend but cannot tell a real gain from noise.
          3 is what you want before trusting a difference under ~5%. More than 3 rarely changes the answer.
  fresh   ignore saved results and start over

Every finished run is saved to ~/.cache/datalab/surya/md_bench.json. If the bench dies (Ctrl-C, crash,
out of memory), rerun the SAME command and it continues where it stopped. Rerun later with a bigger
ROUNDS and only the missing rounds are run, on top of the old results.

A short warm-up (2 pages, thrown away) loads the model into cache first. Slot order alternates every
round so heat and background load average out. Do not close your browser: the point is to measure
real conditions.
"""
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

HOME = Path.home()
if os.name == "nt":
    TOOLS = Path(os.environ.get("LOCALAPPDATA") or HOME / "AppData" / "Local") / "marker" / "tools"
    MARKER = TOOLS / "marker_win.py"
else:
    TOOLS = HOME / ".local" / "share" / "marker-tools"
    MARKER = HOME / ".local" / "bin" / "marker"
OUT_ROOT = HOME / "Downloads" / "Marker"
STATE = HOME / ".cache" / "datalab" / "surya" / "md_bench.json"
IMG = {".png", ".jpg", ".jpeg", ".webp"}
WARM_PAGES = 2


def avail_gb():
    if os.name == "nt":
        sys.path.insert(0, str(TOOLS))
        import md_server
        return md_server.memory_gb()[1]
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 2**20
    except OSError:
        pass
    if sys.platform == "darwin":
        try:
            out = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=5).stdout
            size = int(re.search(r"page size of (\d+)", out).group(1))
            pages = sum(int(re.search(k + r":\s+(\d+)", out).group(1))
                        for k in ("Pages free", "Pages inactive", "Pages speculative"))
            return pages * size / 2**30
        except (OSError, AttributeError, subprocess.SubprocessError):
            pass
    return None


def psi_some():
    try:
        m = re.search(r"some avg10=([0-9.]+)", Path("/proc/pressure/memory").read_text())
        return float(m.group(1)) if m else None
    except OSError:
        return None


def power_state():
    ac = "?"
    for d in Path("/sys/class/power_supply").glob("*"):
        try:
            if (d / "type").read_text().strip() == "Mains":
                ac = "AC" if (d / "online").read_text().strip() == "1" else "battery"
        except OSError:
            pass
    try:
        prof = subprocess.run(["powerprofilesctl", "get"], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        prof = ""
    if sys.platform == "darwin":
        try:
            batt = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=5).stdout
            ac = "AC" if "AC Power" in batt else "battery" if "Battery Power" in batt else ac
            m = re.search(r"lowpowermode\s+(\d)", subprocess.run(["pmset", "-g"], capture_output=True, text=True, timeout=5).stdout)
            if m:
                prof = "low-power" if m.group(1) == "1" else "normal"
        except (OSError, subprocess.SubprocessError):
            pass
    return f"{ac}/{prof or '?'}"


class Sampler(threading.Thread):
    """Tracks lowest free RAM and peak memory pressure; prints a heartbeat so a run does not look frozen."""

    def __init__(self, t0):
        super().__init__(daemon=True)
        self.t0 = t0
        self.halt = threading.Event()
        self.low = avail_gb()
        self.psi = 0.0

    def run(self):
        tick = 0
        while not self.halt.wait(1):
            tick += 1
            a, p = avail_gb(), psi_some()
            if a is not None and (self.low is None or a < self.low):
                self.low = a
            if p is not None and p > self.psi:
                self.psi = p
            if tick % 30 == 0:
                print(f"  ... {int(time.monotonic() - self.t0)}s", flush=True)


def load_state(path, slots, fresh):
    if not fresh and STATE.is_file():
        try:
            s = json.loads(STATE.read_text())
            if s.get("path") == path and s.get("slots") == slots:
                return s
        except (OSError, ValueError):
            pass
    return {"path": path, "slots": slots, "runs": []}


def save_state(s):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s))
    tmp.replace(STATE)


def run_once(n, tag, path):
    name = f"bench-{n}-{tag}"
    root = OUT_ROOT / name
    shutil.rmtree(root, ignore_errors=True)
    time.sleep(5)   # let the previous server's memory settle
    base = avail_gb()
    t0 = time.monotonic()
    s = Sampler(t0)
    s.start()
    try:
        cmd = [sys.executable, str(MARKER), "--local"] if os.name == "nt" else [str(MARKER)]
        p = subprocess.run(cmd + ["book", "--name", name, path], env=dict(os.environ, MD_PARALLEL=str(n)),
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    finally:
        s.halt.set()
        s.join()
        shutil.rmtree(root, ignore_errors=True)
    wall = time.monotonic() - t0
    out = p.stdout + p.stderr
    m = re.search(r"Total time: ([0-9.]+)", re.sub(r"Total time: (?:(\d+)h )?(?:(\d+)m )?(\d+(?:\.\d+)?)s", lambda x: f"Total time: {int(x.group(1) or 0) * 3600 + int(x.group(2) or 0) * 60 + float(x.group(3)):.1f}", out))
    if p.returncode != 0 or not m:
        print(f"  run FAILED (exit {p.returncode}), last output:\n{out[-500:]}")
        return None
    drop = (base - s.low) if base is not None and s.low is not None else None
    return {"n": n, "marker": float(m.group(1)), "wall": wall, "drop": drop, "psi": s.psi, "pw": power_state()}


def summary(st):
    runs = st["runs"]
    res = {n: [r for r in runs if r["n"] == n] for n in st["slots"]}
    print("\nslots | marker s (runs)                 | median | spread | worst RAM drop | peak PSI")
    med, noise, repeated = {}, 0.0, True
    for n in st["slots"]:
        rs = res[n]
        if not rs:
            continue
        t = [r["marker"] for r in rs]
        med[n] = statistics.median(t)
        if len(t) > 1:
            noise = max(noise, (max(t) - min(t)) / med[n])
        else:
            repeated = False
        d = [r["drop"] for r in rs if r["drop"] is not None]
        print(f"{n:5d} | {', '.join(f'{x:.0f}' for x in t):31s} | {med[n]:6.1f} | "
              f"{((max(t) - min(t)) / med[n] * 100):5.1f}% | {(max(d) if d else 0):13.2f}  | "
              f"{max(r['psi'] for r in rs):.1f}")
    if not med:
        print("no successful runs")
        return
    if len({r["pw"] for r in runs}) > 1:
        print(f"WARNING: power state changed during the runs: {sorted({r['pw'] for r in runs})}")
    best = min(med.values())
    thr = max(0.03 if repeated else 0.05, noise)
    pick = min(n for n in med if med[n] <= best * (1 + thr))
    if repeated:
        print(f"\nnoise floor {noise * 100:.1f}%, anything within {thr * 100:.1f}% of the best counts as a tie")
    else:
        print("\nOnly one run per slot count, so the noise floor is unknown. Differences under ~5% mean nothing.\n"
              "Rerun the same command with ROUNDS 3 to add rounds on top of these results.")
    print(f"smallest slot count within that: {pick}")
    if os.name == "nt":
        print(f"\nadd to %APPDATA%\\marker\\env (overrides the RAM tiers on this machine):\nMD_MAX_SLOTS={pick}")
    else:
        print(f"\nadd to ~/.config/marker/env (overrides the RAM tiers on this machine):\nexport MD_MAX_SLOTS={pick}")


def main(argv):
    args = [a for a in argv if a != "fresh"]
    fresh = len(args) != len(argv)
    if not args or not Path(args[0]).is_dir():
        print(__doc__)
        return 2
    path = str(Path(args[0]).resolve())
    slots = sorted({int(x) for x in (args[1] if len(args) > 1 else "4,8").split(",")})
    rounds = int(args[2]) if len(args) > 2 else 1
    if not MARKER.is_file() or not (TOOLS / "md_server.py").is_file():
        print(f"missing {MARKER} or {TOOLS / 'md_server.py'}")
        return 1
    imgs = sorted(f for f in Path(path).rglob("*") if f.suffix.lower() in IMG)
    st = load_state(path, slots, fresh)
    print(f"{len(imgs)} page images, slots {slots}, {rounds} round(s), power {power_state()}, "
          f"{len(st['runs'])} saved run(s)")
    if len(imgs) < max(slots):
        print(f"WARNING: only {len(imgs)} pages, slots above {len(imgs)} will idle and look useless. Use a bigger folder.")

    warm = STATE.parent / "bench_warm"
    shutil.rmtree(warm, ignore_errors=True)
    warm.mkdir(parents=True, exist_ok=True)
    for f in imgs[:WARM_PAGES]:
        shutil.copy2(f, warm / f.name)
    print(f"== warm-up ({min(WARM_PAGES, len(imgs))} pages, result thrown away, it only loads the model into cache)")
    try:
        run_once(slots[0], "warm", str(warm))
        for k in range(1, rounds + 1):
            for n in (slots if k % 2 else slots[::-1]):
                if any(r["n"] == n and r["round"] == k for r in st["runs"]):
                    continue
                print(f"== round {k}/{rounds}, {n} slots")
                r = run_once(n, k, path)
                if r:
                    r["round"] = k
                    st["runs"].append(r)
                    save_state(st)
                    print(f"  marker {r['marker']:.1f}s  wall {r['wall']:.1f}s  lowest free "
                          f"{(r['drop'] or 0):.2f} GB below start  peak PSI {r['psi']:.1f}  {r['pw']}")
    except KeyboardInterrupt:
        print("\ninterrupted. Finished runs are saved, rerun the same command to continue.")
    finally:
        shutil.rmtree(warm, ignore_errors=True)
    summary(st)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
