#!/usr/bin/env python3
"""
md_svfix.py - fast Swedish word repair for handwriting OCR output (Chandra), no model involved.

OCR of handwriting often splits or misreads Swedish compounds ("Väl förds för lust" for
"Välfärdsförlust", "Lämvikt" for "jämvikt"). This script only touches plain-text words that are
not real words, and only replaces them with a word it knows within a small edit distance:
- a general Swedish frequency list (downloaded once to ~/.cache/marker-tools/sv_50k.txt)
- your own vocabulary: ~/.config/marker/lexicon.txt (one word per line) plus every word of 6+
  letters in the Markdown folders listed in MD_SVFIX_CORPUS (default ~/Downloads/Marker and
  ~/Downloads/Transcripts), so subject terms from typed slides and transcripts are known.
Math ($...$), code, image lines and table separators are left alone. Every change is logged to
<file>_svfix.log next to the file. Runs in well under a second per document.

usage: md_svfix.py FILE.md [FILE.md ...]
"""
import os
import re
import sys
import urllib.request
from pathlib import Path

HOME = Path.home()
CACHE = HOME / ".cache" / "marker-tools"
FREQ_URL = "https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/sv/sv_50k.txt"
WORD = re.compile(r"[A-Za-zÅÄÖåäöÉé]+")
# Chandra describes figures in English: lines that read as English are left alone
EN = set("the a an and of to in is are on at by with for from between above below left right this that which "
         "shows represents represent line curve curves axis graph area areas price quantity demand supply "
         "labeled divided into horizontal vertical upward downward sloping".split())
PROTECT = re.compile(r"(\$\$.*?\$\$|\$[^$]*\$|`[^`]*`|!\[[^\]]*\]\([^)]*\)|<[^>]+>|\[[^\]]*\]\([^)]*\))", re.S)


def load_general():
    f = CACHE / "sv_50k.txt"
    if not f.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        try:
            urllib.request.urlretrieve(FREQ_URL, f)
        except Exception as e:
            print(f"md_svfix: could not download the word list ({e}), using only your own vocabulary", file=sys.stderr)
            return {}
    out = {}
    for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
        p = line.split()
        if len(p) == 2 and p[1].isdigit():
            out[p[0].lower()] = int(p[1])
    return out


def load_domain(skip):
    words = {}
    cfg = Path(os.environ.get("APPDATA") or HOME / "AppData" / "Roaming") / "marker" if os.name == "nt" else HOME / ".config" / "marker"
    lex = cfg / "lexicon.txt"
    if lex.exists():
        for w in lex.read_text(encoding="utf-8").split():
            words[w.lower()] = 10**9
    dirs = os.environ.get("MD_SVFIX_CORPUS")
    dirs = dirs.split(os.pathsep) if dirs else [str(HOME / "Downloads" / "Marker"), str(HOME / "Downloads" / "Transcripts")]
    for d in dirs:
        p = Path(d).expanduser()
        if not p.is_dir():
            continue
        for md in list(p.glob("*.md")) + list(p.glob("*/*.md")):
            if md.resolve() in skip or md.name.endswith("_svfix.log"):
                continue
            try:
                text = md.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for w in WORD.findall(PROTECT.sub(" ", text)):
                if len(w) >= 6:
                    w = w.lower()
                    words[w] = words.get(w, 0) + 1
    return words


def deletes(w, d):
    out, layer = {w}, {w}
    for _ in range(d):
        layer = {x[:i] + x[i + 1:] for x in layer for i in range(len(x))}
        out |= layer
    return out


def lev(a, b, cap):
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        if min(cur) > cap:
            return cap + 1
        prev = cur
    return prev[-1]


class Index:
    def __init__(self, words, dist):
        self.words, self.dist, self.idx = words, dist, {}
        for w in words:
            for k in deletes(w, dist):
                self.idx.setdefault(k, []).append(w)

    def best(self, w, cap):
        seen, best = set(), None
        for k in deletes(w, min(cap, self.dist)):
            for c in self.idx.get(k, ()):
                if c in seen:
                    continue
                seen.add(c)
                d = lev(w, c, cap)
                if d <= cap:
                    key = (d, -self.words[c])
                    if best is None or key < best[0]:
                        best = (key, c)
        return best[1] if best else None


def cap_like(src, new):
    return new[:1].upper() + new[1:] if src[:1].isupper() else new


def fix_text(seg, known, dom, gen, log):
    toks = list(WORD.finditer(seg))
    repl, i = [], 0
    while i < len(toks):
        done = False
        # join 2-4 tokens split by spaces or a hyphen ("Väl förds för lust", "Efter fröye- överskott")
        for n in (4, 3, 2):
            if i + n > len(toks):
                continue
            grp = toks[i:i + n]
            gaps = [seg[grp[k].end():grp[k + 1].start()] for k in range(n - 1)]
            if not all(re.fullmatch(r"-?\s{1,3}|-", g) for g in gaps):
                continue
            if any(len(t.group()) < 2 for t in grp) or all(t.group().lower() in known for t in grp):
                continue
            joined = "".join(t.group() for t in grp).lower()
            if len(joined) < 8:
                continue
            c = dom.best(joined, 2 if len(joined) >= 10 else 1)
            if c:
                repl.append((grp[0].start(), grp[-1].end(), cap_like(grp[0].group(), c)))
                i += n
                done = True
                break
        if done:
            continue
        t = toks[i]
        w = t.group()
        lw = w.lower()
        if len(lw) >= 5 and lw not in known:
            c = dom.best(lw, 2 if len(lw) >= 7 else 1) or (gen.best(lw, 1) if gen and len(lw) >= 6 else None)
            if c and c != lw:
                repl.append((t.start(), t.end(), cap_like(w, c)))
        i += 1
    for s, e, new in reversed(repl):
        log.append(f"{seg[s:e]!r} -> {new!r}")
        seg = seg[:s] + new + seg[e:]
    return seg


def fix_file(path, known, dom, gen):
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"-[ \t]*\n[ \t]*(?=[a-zåäö])", "- ", text)   # "fröye-  \növerskott" -> one line
    log, out = [], []
    for line in text.split("\n"):
        if line.lstrip().startswith(("![", "|", "```", "<")) or re.fullmatch(r"\s*[-|: ]+\s*", line):
            out.append(line)
            continue
        words = [w.lower() for w in WORD.findall(line)]
        if words and sum(w in EN for w in words) >= max(2, len(words) // 5):
            out.append(line)
            continue
        parts = PROTECT.split(line)
        out.append("".join(p if PROTECT.fullmatch(p) else fix_text(p, known, dom, gen, log) for p in parts))
    path.write_text("\n".join(out), encoding="utf-8")
    logf = path.with_name(path.stem + "_svfix.log")
    logf.write_text("\n".join(log) + ("\n" if log else ""), encoding="utf-8")
    print(f"md_svfix: {len(log)} words fixed in {path.name} (see {logf.name})")


def main():
    files = [Path(a).resolve() for a in sys.argv[1:] if a.endswith(".md")]
    if not files:
        sys.exit(__doc__)
    general = load_general()
    domain = load_domain(set(files))
    known = set(general) | set(domain)
    dom = Index({w: f for w, f in domain.items() if len(w) >= 5}, 2)
    gen = Index({w: f for w, f in general.items() if len(w) >= 5}, 1) if general else None
    for f in files:
        fix_file(f, known, dom, gen)


if __name__ == "__main__":
    main()
