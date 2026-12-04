#!/usr/bin/env python3
"""
md_hwbench.py - pick the Chandra model (quantization) and slot count for handwriting on THIS machine.

usage: md_hwbench.py [SAMPLE.pdf ANSWERS.txt] [ROUNDS] [fresh]
  SAMPLE   default: bench/handwriting-sample.pdf, three real handwritten notebook pages (GNHK,
           CC BY 4.0, English) with the text in bench/handwriting-sample.txt. Your own pages work too: a PDF
           plus a .txt with exactly what is written on them, line by line.
  ROUNDS   default 1. Accuracy barely moves between rounds (temperature 0), speed does: 3 before
           trusting a speed difference under ~10%.
  fresh    ignore saved results

Each model that fits this machine's RAM is run on the sample with 1 slot: seconds per page and a
character score against the answer key (100 = every character right, after dropping Markdown and
spacing). The model within 1 point of the best score that is fastest wins, then 2 slots are tried
with it. Results are kept in ~/.cache/datalab/surya/md_hwbench.json, so an aborted bench continues
where it stopped. Every model is downloaded once (Q4 3 GB, Q5 3.5, Q6 4, Q8 5.2, BF16 9.7).
"""
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
TOOLS = Path(__file__).resolve().parent
STATE = HOME / ".cache" / "datalab" / "surya" / "md_hwbench.json"
QUANTS = [("Q4_K_M", 3.1), ("Q5_K_M", 3.5), ("Q6_K", 4.0), ("Q8_0", 5.2), ("BF16", 9.7)]
MMPROJ = 0.7


def total_ram_gb():
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) / 2**20
    except OSError:
        pass
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30


EN = set("the a an and of is are with shows showing diagram graph curve curves axis labeled line lines which this to in on at".split())


def drop_figure_text(text):
    """Chandra follows a figure with an English description of it. That is not handwriting it read,
    and whether a model writes one changes from page to page, so it is left out of the score."""
    out, skip = [], False
    for para in re.split(r"\n\s*\n", text):
        if re.match(r"\s*!\[", para):
            skip = True
            continue
        words = re.findall(r"[a-zA-Z']+", para.lower())
        if skip and sum(w in EN for w in words) >= 4:
            continue
        skip = False
        out.append(para)
    return "\n\n".join(out)


def norm(text):
    text = drop_figure_text(text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("\\cdot", "·").replace("\\,", " ")
    text = re.sub(r"[#*_`$\\{}|>~\[\]^]", " ", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def score(out_dir, stem, pages, answer):
    got = []
    for n in range(1, pages + 1):
        f = out_dir / f"p{n}" / stem / f"{stem}.md"
        got.append(f.read_text(encoding="utf-8") if f.exists() else "")
    a, b = norm(answer), norm("\n".join(got))
    return round(100 * difflib.SequenceMatcher(None, a, b, autojunk=False).ratio(), 1)


def pdf_pages(pdf):
    try:
        out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
        return int(re.search(r"Pages:\s+(\d+)", out).group(1))
    except Exception:
        return 2


def run(pdf, answer, quant, slots, pages):
    out = HOME / ".cache" / "marker-hwbench" / f"{quant}-{slots}"
    shutil.rmtree(out, ignore_errors=True)
    env = dict(os.environ, CHANDRA_GGUF_MODEL_FILE=f"chandra-ocr-2.{quant}.gguf", CHANDRA_PARALLEL=str(slots),
               MD_CHANDRA_SPLIT="1", MD_HEARTBEAT="0", MD_SERVER_MODEL="chandra")
    # download outside the timing
    subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import md_server as m; "
                    "m.load_env_file(); m.apply_profile(); m.gguf_paths()",
                    str(TOOLS)], env=env, check=False)
    t0 = time.monotonic()
    r = subprocess.run([str(TOOLS / "md_chandra.sh"), str(pdf), str(out), f"1-{pages}"], env=env)
    secs = time.monotonic() - t0
    s = score(out, pdf.stem, pages, answer) if r.returncode == 0 else 0.0
    return round(secs / pages, 1), s


def main(argv):
    fresh = "fresh" in argv
    argv = [a for a in argv if a != "fresh"]
    rounds = int(argv.pop()) if argv and argv[-1].isdigit() else 1
    if len(argv) >= 2:
        pdf, ans = Path(argv[0]).expanduser().resolve(), Path(argv[1]).expanduser().resolve()
    else:
        pdf, ans = TOOLS / "bench" / "handwriting-sample.pdf", TOOLS / "bench" / "handwriting-sample.txt"
    if not pdf.exists() or not ans.exists():
        sys.exit(f"md_hwbench: missing {pdf} or {ans}")
    answer = ans.read_text(encoding="utf-8")
    pages = pdf_pages(pdf)
    ram = total_ram_gb()
    cands = [q for q, gb in QUANTS if gb + MMPROJ <= ram * 0.6]
    print(f">> {ram:.0f} GB RAM: testing {', '.join(cands)} on {pdf.name} ({pages} pages), {rounds} round(s)")
    key = f"{pdf}|{pages}"
    st = {} if fresh or not STATE.exists() else json.loads(STATE.read_text())
    res = st.setdefault(key, {})

    def measure(quant, slots):
        k = f"{quant}x{slots}"
        res.setdefault(k, [])
        while len(res[k]) < rounds:
            print(f">> {quant}, {slots} slot(s), round {len(res[k]) + 1}/{rounds}")
            res[k].append(run(pdf, answer, quant, slots, pages))
            STATE.parent.mkdir(parents=True, exist_ok=True)
            STATE.write_text(json.dumps(st))
        sp = sorted(x[0] for x in res[k])[len(res[k]) // 2]
        sc = max(x[1] for x in res[k])
        return sp, sc

    # Quantization barely changes what Chandra reads, so start with the smallest and the largest model:
    # if the small one is within 1 point, the ones in between can't win (they are slower) and are skipped.
    table = {q: measure(q, 1) for q in dict.fromkeys([cands[0], cands[-1]])}
    if table[cands[0]][1] < table[cands[-1]][1] - 1.0:
        for q in cands[1:-1]:
            table[q] = measure(q, 1)
    table = {q: table[q] for q in cands if q in table}
    best = max(sc for _, sc in table.values())
    ok = [q for q, (sp, sc) in table.items() if sc >= best - 1.0 and sc > 0]
    pick = min(ok, key=lambda q: table[q][0]) if ok else cands[-1]
    two = measure(pick, 2)
    slots = 2 if two[1] >= table[pick][1] - 1.0 and two[0] < table[pick][0] * 0.9 else 1

    print("\nmodel      s/page   score")
    for q, (sp, sc) in table.items():
        print(f"{q:<10} {sp:>6}   {sc:>5}{'  <- pick' if q == pick else ''}")
    print(f"{pick} with 2 slots: {two[0]} s/page, score {two[1]}")
    sys.path.insert(0, str(TOOLS))
    import md_server
    md_server.save_env({"CHANDRA_GGUF_MODEL_FILE": f"chandra-ocr-2.{pick}.gguf", "CHANDRA_PARALLEL": slots})


if __name__ == "__main__":
    main(sys.argv[1:])
