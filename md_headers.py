"""md_headers.py - a real heading at the top of a page must not vanish.

Marker hides the top line of a page when it looks like a running header: the layout model's
PageHeader, or MarginaliaProcessor's rule (a short line in the top 8% of the page). A real
heading that starts a page ("Exercise 3 (4 points)") then disappears without a trace.

md_server.py, marker_chunks.sh and md_book.py run Marker with --keep_pageheader_in_output
whenever pages are separated and call fix() on the result, which
  1. drops the real running headers: lines that start many pages (running, drop_running)
  2. compares bold or large lines in the PDF's own text layer with the Markdown (guard): a missing
     one near the top of its page is put back, any other missing one is reported, never silent

MD_HEADERS=1 keeps running headers too (marker --headers).
"""
import difflib
import os
import re
import sys
import unicodedata
from collections import defaultdict

PAGE_SEP = re.compile(r"^\{(\d+)\}-{3,}[ \t]*$", re.M)
SEP_SPLIT = re.compile(r"(^\{\d+\}-{3,}[ \t]*$)", re.M)
KEEP = "--keep_pageheader_in_output"
RUN_MIN_PAGES = 3      # a running header starts at least this many pages ...
RUN_MIN_SHARE = 0.3    # ... and at least this share of them
TOP_ZONE = 0.15        # a missing heading this close to the top of its page is put back
MATCH = 0.85           # fuzzy match for OCR'd text (l/I, lost accents); digits must still match exactly


def say(msg):
    print(f"[headings] {msg}", file=sys.stderr, flush=True)


def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if c.isalnum())


def key(s):
    """Running headers often carry a page number: compare them without digits."""
    return re.sub(r"\d", "", norm(s))


def bodies(parts):
    return range(2, len(parts), 2)


def heads(lines, n=2):
    """Indexes of the first n non-empty lines of a page that could be a running header."""
    out = []
    for j, line in enumerate(lines):
        s = line.strip()
        if s:
            if len(s) <= 150 and not s.startswith(("!", "|", "$$")):
                out.append(j)
            n -= 1
            if not n:
                break
    return out


def need(total):
    return max(RUN_MIN_PAGES, RUN_MIN_SHARE * total)


def running(texts, veto=frozenset()):
    """Lines that start many pages: (exact, numbered). exact: the same text on every page. numbered: the
    same text apart from a number that climbs page by page (a printed page number). veto: bold or large
    PDF lines, real headings that are numbered ("Exercise 3"), never running."""
    exact, num, total = defaultdict(set), defaultdict(list), 0
    for t in texts:
        parts = SEP_SPLIT.split(t)
        for i in bodies(parts):
            total += 1
            pg = int(PAGE_SEP.match(parts[i - 1]).group(1))
            lines = parts[i].split("\n")
            for j in heads(lines):
                c, d = norm(lines[j]), re.findall(r"\d+", lines[j])
                if not c:
                    continue
                exact[c].add(total)
                if d and c not in veto:
                    num[key(lines[j])].append((total, pg, int(d[-1])))
    ex = {c for c, n in exact.items() if len(n) >= need(total)}
    nu = set()
    for k, occ in num.items():
        nums = [x for _, _, x in sorted(occ)]
        if len(occ) >= need(total) and all(a < b for a, b in zip(nums, nums[1:])):
            nu.add(k)
    return ex, nu


def is_running(line, ex, nu):
    return norm(line) in ex or (bool(re.search(r"\d", line)) and key(line) in nu)


def drop_running(text, ex, nu):
    if not (ex or nu) or os.environ.get("MD_HEADERS") == "1":
        return text, 0
    parts, n = SEP_SPLIT.split(text), 0
    for i in bodies(parts):
        lines = parts[i].split("\n")
        for j in heads(lines):
            if is_running(lines[j], ex, nu):
                lines[j] = ""
                n += 1
        parts[i] = "\n".join(lines)
    return "".join(parts), n


def pdf_lines(pdf, page_range=None):
    """[(page, share of the page height from the top, text, heading-like)] from the PDF's text layer."""
    from pdftext.extraction import dictionary_output
    raw, sizes = [], defaultdict(int)
    for p in dictionary_output(str(pdf), page_range=page_range):
        h = p["height"] or 1
        for b in p["blocks"]:
            for line in b["lines"]:
                spans = [s for s in line["spans"] if s["text"].strip()]
                if not spans:
                    continue
                t = " ".join("".join(s["text"] for s in line["spans"]).split())
                size = max(s["font"]["size"] or 0 for s in spans)
                bold = all((s["font"]["weight"] or 0) >= 600 or "bold" in (s["font"]["name"] or "").lower()
                           for s in spans)
                sizes[round(size)] += len(t)
                raw.append((p["page"], line["bbox"][1] / h, t, bold, size))
    body = max(sizes, key=sizes.get) if sizes else 0
    return [(pg, y, t, bool((bold or (body and size >= 1.2 * body)) and 3 <= len(t) <= 120
                            and re.search(r"[^\W\d_]{2}", t)))
            for pg, y, t, bold, size in raw]


def digits(s):
    return re.sub(r"\D", "", s)


def found(c, nm, lo=0, hi=None):
    for L in nm[lo:hi]:
        if c in L:
            return True
        w = L[:len(c)]
        if digits(w) == digits(c) and difflib.SequenceMatcher(None, c, w).ratio() >= MATCH:
            return True
    return False


def page_span(md, pg):
    """Line range of page pg in the Markdown, or the whole document without page separators."""
    starts = {int(m.group(1)): j for j, l in enumerate(md) for m in [PAGE_SEP.match(l)] if m}
    if pg not in starts:
        return 0, len(md)
    after = [j for j in starts.values() if j > starts[pg]]
    return starts[pg], min(after) if after else len(md)


def anchor(lines, i, md, nm):
    """Markdown line where the text that follows PDF line i starts, on the same page."""
    pg = lines[i][0]
    lo, hi = page_span(md, pg)
    for npg, _, t, _ in lines[i + 1:]:
        if npg != pg:
            break
        c = norm(t)[:40]
        if len(c) < 12:
            continue
        for j in range(lo, hi):
            if c in nm[j]:
                return j
    return None


def guard(text, lines, ex=frozenset(), nu=frozenset()):
    """Put back bold or large PDF lines (pdf_lines) near the top of a page that the Markdown lost.
    Returns (text, restored lines, other missing lines)."""
    if not lines:
        return text, [], []   # no text layer (a scan): nothing to compare with
    reps = defaultdict(set)
    for pg, _, t, _ in lines:
        reps[norm(t)].add(pg)
    npages = len({pg for pg, *_ in lines})
    md = text.split("\n")
    nm = [norm(l) for l in md]
    restored, missing = [], []
    for i, (pg, y, t, h) in enumerate(lines):
        c = norm(t)
        if not h or len(c) < 4 or "=" in t or is_running(t, ex, nu) or len(reps[c]) >= need(npages):
            continue   # "=": formulas come back as LaTeX
        if found(c, nm, *page_span(md, pg)) or found(c, nm):
            continue
        at = anchor(lines, i, md, nm) if y <= TOP_ZONE else None
        if at is None:
            missing.append(t)
            continue
        md[at:at] = [f"### {t}", ""]
        nm[at:at] = [c, ""]
        restored.append(t)
    return "\n".join(md), restored, missing


def fix(text, pdf=None):
    """Drop real running headers, then put back headings Marker hid. Says what it did."""
    lines = []
    if pdf and str(pdf).lower().endswith(".pdf"):
        try:
            lines = pdf_lines(pdf)
        except Exception as e:
            say(f"heading check skipped: {e}")
    ex, nu = running([text], {norm(t) for _, _, t, h in lines if h})
    text, n = drop_running(text, ex, nu)
    if n:
        say(f"dropped {n} running header line(s)")
    text, restored, missing = guard(text, lines, ex, nu)
    for t in restored:
        say(f"restored a heading Marker dropped: {t}")
    if missing:
        more = " ..." if len(missing) > 5 else ""
        say(f"WARNING: {len(missing)} bold or large PDF line(s) are not in the Markdown "
            f"(labels inside figures are normal): {'; '.join(missing[:5])}{more}")
    return text


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit("usage: md_headers.py FILE.md [FILE.pdf]   check (and fix) one converted file in place")
    p = sys.argv[1]
    with open(p, encoding="utf-8") as f:
        new = fix(f.read(), sys.argv[2] if len(sys.argv) == 3 else None)
    with open(p, "w", encoding="utf-8") as f:
        f.write(new)
