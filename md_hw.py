#!/usr/bin/env python3
"""
md_hw.py - find handwritten pages in a Surya/Marker result and splice in Chandra's reading of them.

  md_hw.py check FILE.md SOURCE.pdf   prints the handwritten pages (counted from 1, e.g. "3,7") or nothing
  md_hw.py splice FILE.md DIR         replaces those pages' text with DIR/p<N>/<stem>/<stem>.md (from
                                      MD_CHANDRA_SPLIT=1 md_chandra.sh), after md_svfix's word repair

A page counts as handwritten when the PDF has no text layer there (a photo or scan) and most of what
Surya read there is not a real word: handwriting comes out as gibberish, a printed scan does not.
Pages are the '**[s. X]**' sections of the Markdown, in order. MD_HW_RATIO (default 0.3) is the share
of unknown words that flags a page, MD_HW_MIN_WORDS (default 6) the fewest words worth judging.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import md_svfix as sv  # noqa: E402

MARK = re.compile(r"^\*\*\[[sS]\. [^\]]*\]\*\*[ \t]*$", re.M)


def sections(text):
    """[(start, end)] of each page body, in page order; empty when the file has no page marks."""
    marks = list(MARK.finditer(text))
    return [(m.end(), marks[i + 1].start() if i + 1 < len(marks) else len(text)) for i, m in enumerate(marks)]


def has_text_layer(pdf, page):
    if shutil.which("pdftotext"):
        try:
            r = subprocess.run(["pdftotext", "-f", str(page), "-l", str(page), "-layout", str(pdf), "-"],
                               capture_output=True, text=True, timeout=30)
            return len(sv.WORD.findall(r.stdout)) >= 5
        except (OSError, subprocess.TimeoutExpired):
            return True   # cannot tell: never flag
    try:   # no poppler (Windows): pypdfium2 comes with marker-pdf
        import pypdfium2
        doc = pypdfium2.PdfDocument(str(pdf))
        text = doc[page - 1].get_textpage().get_text_range()
        doc.close()
        return len(sv.WORD.findall(text)) >= 5
    except Exception:
        return True


def check(md, pdf):
    text = Path(md).read_text(encoding="utf-8")
    secs = sections(text)
    if not secs:
        return []
    general = sv.load_general()
    known = set(general) | set(sv.load_domain({Path(md).resolve()})) | sv.EN
    ratio = float(os.environ.get("MD_HW_RATIO", "0.3"))
    least = int(os.environ.get("MD_HW_MIN_WORDS", "6"))
    flagged = []
    for n, (a, b) in enumerate(secs, 1):
        body = sv.PROTECT.sub(" ", text[a:b])
        words = [w.lower() for w in sv.WORD.findall(body) if len(w) >= 3]
        if len(words) < least:
            continue
        unknown = sum(w not in known for w in words) / len(words)
        if unknown >= ratio and not has_text_layer(pdf, n):
            flagged.append(n)
    return flagged


def splice(md, folder):
    md, folder = Path(md), Path(folder)
    text = md.read_text(encoding="utf-8")
    secs = sections(text)
    pages = sorted(int(p.name[1:]) for p in folder.glob("p[0-9]*") if p.name[1:].isdigit())
    got = {}
    fixed = []
    for n in pages:
        hits = list((folder / f"p{n}").glob("*/*.md"))
        if not hits or n > len(secs):
            continue
        fixed.append(hits[0])
        for img in hits[0].parent.iterdir():
            if img.suffix.lower() in (".webp", ".png", ".jpg", ".jpeg"):
                shutil.copy2(img, md.parent / img.name)
    if fixed:
        general = sv.load_general()
        domain = sv.load_domain(set(f.resolve() for f in fixed) | {md.resolve()})
        known = set(general) | set(domain)
        dom = sv.Index({w: f for w, f in domain.items() if len(w) >= 5}, 2)
        gen = sv.Index({w: f for w, f in general.items() if len(w) >= 5}, 1) if general else None
        for f in fixed:
            sv.fix_file(f, known, dom, gen)
    for n in pages:
        hits = list((folder / f"p{n}").glob("*/*.md"))
        if hits and n <= len(secs):
            got[n] = hits[0].read_text(encoding="utf-8").strip()
    for n in sorted(got, reverse=True):
        a, b = secs[n - 1]
        text = text[:a] + "\n\n" + got[n] + "\n\n" + text[b:].lstrip("\n")
    md.write_text(text, encoding="utf-8")
    print(f"md_hw: pages {','.join(map(str, sorted(got)))} replaced with Chandra's reading in {md.name}")


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "check":
        print(",".join(map(str, check(sys.argv[2], sys.argv[3]))))
    elif len(sys.argv) == 4 and sys.argv[1] == "splice":
        splice(sys.argv[2], sys.argv[3])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
