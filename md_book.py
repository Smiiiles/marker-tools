"""
md_book.py - convert folders of page images into ONE ordered Markdown file with Marker.

usage:  md_book.py NAME PATH [PATH ...]

PATH is a folder of page images (one part, e.g. a chapter) or a parent folder whose
subfolders are the parts. Parts are ordered automatically:
  cover/title -> front matter (foreword, contents ...) -> chapters -> back matter (appendix, index ...)
Pages inside a part follow the same rule, so titel.png comes before 1.png, 2.png ... 10.png.
Keywords work in English, Swedish and German. Accents are ignored (forord == förord).

Environment:
  FORCE_OCR=0     skip --force_ocr (only useful for PDFs with a real text layer)
  KEEP_ALIVE=1    keep llama-server running between parts, stop it at the end
  DRY_RUN=1       only print the detected order
  MD_PAGES=0      no page numbers (default: an image named with a number 1-10000 marks that page)
Logos to strip: put sample images (e.g. the extracted crop) in ~/.config/marker/skip/
"""
import functools
import hashlib
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

import numpy as np
from PIL import Image

import md_headers

IMG_EXT = {".png", ".jpg", ".jpeg", ".webp"}
if os.name == "nt":
    SKIP_DIR = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "marker" / "skip"
else:
    SKIP_DIR = Path.home() / ".config" / "marker" / "skip"
LOGO_MAX_DIFF = 12          # mean gray difference (0-255) at 64x64, after cropping to content, to count as the same image
LOGO_MAX_RATIO_DIFF = 0.08  # allowed relative difference in aspect ratio of the cropped content
LOGO_MIN_PAGES = 3          # an image that repeats on at least this many different pages is a logo
LOGO_MAX_AREA = 160_000     # logos are small: bigger images (slide graphs reused on several slides) never group as logos
INK_MAX_DIFF = 40           # mean gray difference (0-255) on the drawn pixels at 128x128: second test before images group as a logo
LOGO_MAX_SIZE_DIFF = 0.15   # copies of one logo are extracted at nearly the same pixel width (the height varies with the crop)

# (rank, keywords). Lower rank = earlier in the book. Anything not listed gets rank 10
# (chapters, numbered pages). Keywords: English, Swedish, German.
GROUPS = [
    (0,  "cover, front cover, frontispiece, omslag, framsida, försättsblad, pärm, "
         "umschlag, einband, deckblatt, buchcover"),
    (1,  "title, title page, half title, titel, titelsida, titelblad, halvtitel, "
         "titelseite, titelblatt, schmutztitel"),
    (2,  "copyright, colophon, imprint, dedication, upphovsrätt, tillägnan, impressum, widmung"),
    (3,  "contents, table of contents, toc, innehåll, innehållsförteckning, inhalt, "
         "inhaltsverzeichnis, inhaltsübersicht"),
    (4,  "foreword, preface, acknowledgements, acknowledgments, förord, tack, vorwort, danksagung"),
    (5,  "introduction, intro, prologue, inledning, prolog, einleitung"),
    (20, "epilogue, conclusion, afterword, epilog, slutord, efterord, slutsats, "
         "nachwort, schlusswort, fazit"),
    (21, "appendix, appendices, bilaga, bilagor, tillägg, anhang, anlage"),
    (22, "glossary, ordlista, glossar"),
    (23, "bibliography, references, sources, litteratur, litteraturförteckning, referenser, "
         "källor, literatur, literaturverzeichnis, quellen, quellenverzeichnis"),
    (24, "index, register, sakregister, personregister, sachregister, stichwortverzeichnis"),
    (25, "back cover, baksida, rückseite"),
]


def fold(text):
    """Lower-case, strip accents (ö -> o, å -> a, ü -> u, works for macOS and Linux
    filenames), turn _ - . into spaces."""
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[\s_.\-]+", " ", text).strip()


RANKED = [
    (r, re.compile(r"^(?:%s)(?![a-z])" % "|".join(re.escape(fold(k.strip())) for k in kws.split(","))))
    for r, kws in GROUPS
]


def rank(name):
    n = fold(name)
    for r, rx in RANKED:
        if rx.match(n):
            return r
    return 10


def natural(name):
    # "kap 10" sorts after "kap 2"; the list alternates str, int, str ... so it always compares
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", fold(name))]


def order_key(name):
    return (rank(name), natural(name))


def page_images(folder):
    files = [f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in IMG_EXT]
    return sorted(files, key=lambda f: order_key(f.stem))


def find_parts(paths):
    parts = []
    for p in (Path(x).expanduser() for x in paths):
        if not p.is_dir():
            sys.exit(f"not a folder: {p}")
        if page_images(p):
            parts.append(p)
        else:
            parts += [d for d in p.iterdir()
                      if d.is_dir() and not d.name.startswith(".") and page_images(d)]
    if not parts:
        sys.exit("no folders with images found")
    return sorted(parts, key=lambda d: order_key(d.name))


# ---- logo stripping -------------------------------------------------------------------

def signature(path):
    with Image.open(path) as im:
        g = np.asarray(im.convert("L"), dtype=np.float32)
    bg = float(np.median(g))
    ys, xs = np.where(np.abs(g - bg) > 25)       # crop to the content, so padding differences do not matter
    if len(ys):
        g = g[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = g.shape
    small = Image.fromarray(g.astype(np.uint8)).resize((64, 64), Image.Resampling.LANCZOS)
    return np.asarray(small, dtype=np.float32), w / h


def load_skip_refs():
    if not SKIP_DIR.is_dir():
        return []
    return [(*signature(f), f) for f in sorted(SKIP_DIR.iterdir()) if f.suffix.lower() in IMG_EXT]


def is_skipped(path, refs):
    sig, ratio = signature(path)
    return any(abs(ratio / r - 1) < LOGO_MAX_RATIO_DIFF and float(np.abs(sig - rs).mean()) < LOGO_MAX_DIFF
               and copies(path, rp) for rs, r, rp in refs)


@functools.lru_cache(maxsize=None)
def ink_view(path):
    """(128x128 gray image cropped to its content, mask of its drawn pixels, original pixel size)."""
    with Image.open(path) as im:
        size = im.size
        g = np.asarray(im.convert("L"), dtype=np.float32)
    bg = float(np.median(g))
    ys, xs = np.where(np.abs(g - bg) > 25)
    if len(ys):
        g = g[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    small = np.asarray(Image.fromarray(g.astype(np.uint8)).resize((128, 128), Image.Resampling.LANCZOS), dtype=np.float32)
    return small, np.abs(small - bg) > 40, size


def ink_diff(a, b):
    """Mean gray difference on the pixels drawn in either image. Copies of one logo stay low. Different
    plots or diagrams on the same white background do not, even when their 64x64 signatures look alike."""
    x, mx, _ = ink_view(str(a))
    y, my, _ = ink_view(str(b))
    mask = mx | my
    if mask.sum() < 20:
        return 0.0
    return float(np.abs(x - y)[mask].mean())


def copies(a, b):
    """True when two images are copies of one logo: about the same pixel width and the same drawn pixels."""
    wa, wb = ink_view(str(a))[2][0], ink_view(str(b))[2][0]
    if abs(wa / wb - 1) > LOGO_MAX_SIZE_DIFF:
        return False
    return ink_diff(a, b) < INK_MAX_DIFF


def find_logos(parts, work):
    """Logos repeat on page after page and look the same. Body text and real figures do not.
    Returns {(part number, file name)} of every image in a group that repeats on enough pages."""
    items = []
    for i, _ in enumerate(parts, 1):
        n = f"{i:02d}"
        for img in sorted((work / "out" / n).iterdir()):
            if img.suffix.lower() not in {".jpeg", ".jpg", ".png"}:
                continue
            m = re.match(r"_page_(\d+)_", img.name)
            sig, ratio = signature(img)
            items.append((n, img.name, (n, m.group(1) if m else img.name), sig, ratio))
    groups = []   # [first image's signature, its ratio, members]
    for it in items:
        for g in groups:
            if (abs(it[4] / g[1] - 1) < LOGO_MAX_RATIO_DIFF and float(np.abs(it[3] - g[0]).mean()) < LOGO_MAX_DIFF
                    and copies(work / "out" / it[0] / it[1], work / "out" / g[2][0][0] / g[2][0][1])):
                g[2].append(it)
                break
        else:
            groups.append([it[3], it[4], [it]])
    logos = set()
    for g in groups:
        pages = {it[2] for it in g[2]}
        if len(pages) >= LOGO_MIN_PAGES:
            logos |= {(it[0], it[1]) for it in g[2]}
            print(f"   logo group: {len(g[2])} images on {len(pages)} pages, e.g. c{g[2][0][0]}{g[2][0][1]}")
    return logos


# ---- conversion -----------------------------------------------------------------------

def build_pdf(images, pdf):
    ims = [Image.open(f).convert("RGB") for f in images]
    ims[0].save(pdf, "PDF", save_all=True, append_images=ims[1:], resolution=192, quality=95)


IMG_LINK = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)")


STRIP_MIN_W = 400       # a body-text strip spans the column, so it is at least this wide
STRIP_MIN_RATIO = 3     # and at least this many times wider than tall
STRIP_MAX_H = 1800      # runs of strips are stitched in chunks of at most this height (px)


LIST_NUM2 = re.compile(r"^(\s*)\d+[.)]\s+(\d+[.)])\s+")
LIST_BUL2 = re.compile(r"^(\s*[-*+])\s+[▪•●■◦○▫‣⁃·▸►\u2013\u2014]\s+")


def fix_lists(text):
    """Marker writes a list item's printed number or bullet again after the Markdown marker
    ('1. 1. text', '- ▪ text'). Keep only the printed one, so '1. 4. text' becomes '4. text'."""
    out, fenced = [], False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced:
            line = LIST_NUM2.sub(r"\1\2 ", line)
            line = LIST_BUL2.sub(r"\1 ", line)
        out.append(line)
    text = "\n".join(out)
    return re.sub(r"(?m)^(\d{1,2})\n\n(#{1,6}) ", r"\2 \1. ", text)   # slide card number on its own line before a heading


PAGE_SEP = re.compile(r"^\{(\d+)\}-{3,}[ \t]*$", re.M)


SPREAD = re.compile(r"(\d+)\s*[-–]\s*(\d+)\s*$")


def spread(stem):
    """(A, B) when an image name ends in two facing pages 'A-B' with B = A + 1 (a two-page screenshot), else None."""
    m = SPREAD.search(stem)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if 1 <= a <= 10000 and b == a + 1:
            return a, b
    return None


def name_page(stem):
    """Page label from an image name: 'A-B' for two facing pages, else its last number if that is 1-10000
    ('s. 85', 'IMG_0085'), else None."""
    s = spread(stem)
    if s:
        return f"{s[0]}-{s[1]}"
    nums = re.findall(r"\d+", stem)
    n = int(nums[-1]) if nums else 0
    return str(n) if 1 <= n <= 10000 else None


def split_spread(img, a, b, out):
    """Split a two-page screenshot at the gutter, the middle of the blank columns in the middle 40% of the width.
    Returns [left, right] page images, or None when there is no clear gutter (then it stays one image)."""
    left, right = out / f"{a}.png", out / f"{b}.png"
    if left.exists() and right.exists():
        return [left, right]
    with Image.open(img) as im:
        im = im.convert("RGB")
    g = np.asarray(im.convert("L"), dtype=np.float32)
    h, w = g.shape
    ink = (np.abs(g - float(np.median(g))) > 40).sum(axis=0)
    lo, hi = int(w * 0.3), int(w * 0.7)
    mid = ink[lo:hi]
    if mid.min() > 0.005 * h:
        return None
    blank = np.flatnonzero(mid <= mid.min() + 0.002 * h) + lo
    x = int(np.median(blank))
    out.mkdir(parents=True, exist_ok=True)
    im.crop((0, 0, x, h)).save(left)
    im.crop((x, 0, w, h)).save(right)
    return [left, right]


def part_pages(d, work, n):
    """The part's page images, with two-page screenshots split into one image per page (cached in .work/split/)."""
    pages = []
    for f in page_images(d):
        s = spread(f.stem)
        halves = split_spread(f, s[0], s[1], work / "split" / n) if s else None
        if s and halves is None:
            print(f"   [{n}] no clear gutter in {f.name}, kept as one page")
        pages += halves or [f]
    return pages


def pdf_labels(pdf):
    """The PDF's own printed page labels (/PageLabels) as {page index: label}, {} when it has none."""
    try:
        import ctypes
        import pypdfium2 as pdfium
        import pypdfium2.raw as raw
        doc = pdfium.PdfDocument(str(pdf))
        labels = {}
        try:
            for i in range(len(doc)):
                n = raw.FPDF_GetPageLabel(doc.raw, i, None, 0)
                if n > 2:
                    buf = ctypes.create_string_buffer(n)
                    raw.FPDF_GetPageLabel(doc.raw, i, ctypes.cast(buf, ctypes.c_void_p), n)
                    label = buf.raw[:n - 2].decode("utf-16-le").strip()
                    if label:
                        labels[i] = label
        finally:
            doc.close()
        return labels
    except Exception:
        return {}


def page_label_fn(src, first=None):
    """Page index -> printed page number for one marker_single input. A PDF uses FIRST, else its own
    page labels, else index + 1. An image uses the number in its name (name_page), else none."""
    src = Path(src)
    if src.suffix.lower() in IMG_EXT | {".tif", ".tiff", ".gif", ".bmp"}:
        n = name_page(src.stem)
        return lambda i: n
    labels = {} if first is not None else (pdf_labels(src) if src.suffix.lower() == ".pdf" else {})
    start = 1 if first is None else first
    return lambda i: labels.get(i, str(start + i))


def page_marks(text, label):
    """Marker's page separators ('{N}' plus dashes, from paginate_output) become '**[s. X]**' with X = label(N),
    or disappear where label(N) is None. MD_PAGE_MARK changes the format, e.g. '**[S. {}]**'."""
    mark = os.environ.get("MD_PAGE_MARK", "**[s. {}]**")

    def sub(m):
        x = label(int(m.group(1)))
        return "" if x is None else mark.format(x)

    return re.sub(r"\n{3,}", "\n\n", PAGE_SEP.sub(sub, text)).lstrip("\n")


def strip_info(src, name):
    """(page, width, height) if this is a wide, short Picture that may be a strip of body text, else None."""
    m = re.match(r"_page_(\d+)_Picture_\d+\.(?:jpe?g|png)$", name)
    f = src / name
    if not m or not f.is_file():
        return None
    with Image.open(f) as im:
        w, h = im.size
    if w < STRIP_MIN_W or w / h < STRIP_MIN_RATIO:
        return None
    return m.group(1), w, h


def ocr_strips(files, work):
    """Stitch strips into one tall image and OCR it with Marker (same server, same OCR as the pages).
    Returns the text, or None if the result does not look like text. Results are cached in .work/strips/."""
    sdir = work / "strips"
    sdir.mkdir(exist_ok=True)
    ims = [Image.open(f).convert("RGB") for f in files]
    w = min(i.width for i in ims)
    tall = Image.new("RGB", (w, sum(i.height for i in ims)), "white")
    y = 0
    for i in ims:
        tall.paste(i.crop((0, 0, w, i.height)), (0, y))
        y += i.height
    key = hashlib.sha1(tall.tobytes()).hexdigest()[:12]
    cached, failed = sdir / f"{key}.txt", sdir / f"{key}.keep"
    if cached.exists():
        return cached.read_text(encoding="utf-8")
    if failed.exists():
        return None
    png, pdf = sdir / f"{key}.png", sdir / f"{key}.pdf"
    tall.save(png)
    build_pdf([png], pdf)
    r = subprocess.run(["marker_single", str(pdf), "--output_dir", str(sdir / "out"), "--force_ocr"],
                       capture_output=True, text=True)
    md = sdir / "out" / key / f"{key}.md"
    (sdir / "out" / key / f"{key}_meta.json").unlink(missing_ok=True)
    text = md.read_text(encoding="utf-8").strip() if r.returncode == 0 and md.is_file() else ""
    letters = sum(c.isalpha() for c in text)
    if "![" in text or len(text) < 15 or letters < 0.6 * len(text):
        failed.write_text("not text", encoding="utf-8")
        return None
    cached.write_text(text, encoding="utf-8")
    return text


def norm_text(s):
    return re.sub(r"[\W_]+", "", s.lower())


def textify_strips(raw, src, drop, work, n):
    """Surya sometimes labels 2-3 line strips of body text as Picture, so that text is never OCR'd.
    Find runs of such strips in a part's Markdown, stitch each run, OCR it and put the text in place of the strips.
    Returns (new Markdown, names of the images that became text)."""
    raw = IMG_LINK.sub(lambda m: "" if m.group(1) in drop else m.group(0), raw)
    runs, cur = [], []
    for m in IMG_LINK.finditer(raw):
        info = strip_info(src, m.group(1))
        if (info and cur and raw[cur[-1][1]:m.start()].strip() == "" and info[0] == cur[-1][3][0]
                and abs(info[1] / cur[-1][3][1] - 1) < 0.03
                and sum(c[3][2] for c in cur) + info[2] <= STRIP_MAX_H):
            cur.append((m.start(), m.end(), m.group(1), info))
            continue
        if cur:
            runs.append(cur)
        cur = [(m.start(), m.end(), m.group(1), info)] if info else []
    if cur:
        runs.append(cur)
    done, edits = set(), []
    for run in runs:
        names = [c[2] for c in run]
        text = ocr_strips([src / nm for nm in names], work)
        if text is None:
            print(f"   [{n}] left as image (no clean text from OCR): {names[0]} and {len(names) - 1} more")
            continue
        print(f"   [{n}] strips to text: {len(names)} from {names[0]}")
        edits.append((run[0][0], run[-1][1], text))
        done |= set(names)
    for s, e, text in reversed(edits):
        tail = raw[e:]
        nxt = re.match(r"\s*([^\n]+(?:\n[^\n]+)*)", tail)
        if nxt:                                   # Marker often also emits the same paragraph as plain text right after the strips
            nt, nb = norm_text(text), norm_text(nxt.group(1))
            if len(nb) >= 40 and nt[:40] == nb[:40]:
                if len(nb) <= 1.15 * len(nt):
                    tail = tail[nxt.end():]
                    print(f"   [{n}] dropped a duplicate of the strip text: {nxt.group(1)[:50]}...")
                else:
                    from difflib import SequenceMatcher
                    if SequenceMatcher(None, nt, nb[:len(nt)]).ratio() >= 0.9:
                        text = ""                 # the longer paragraph already contains the strip text (cut at a hyphen), keep it
                        print(f"   [{n}] strip text covered by the longer paragraph, kept the paragraph: {nxt.group(1)[:50]}...")
                    else:
                        print(f"   [{n}] WARNING: the paragraph after the strips starts the same but is longer, kept both: {nxt.group(1)[:50]}...")
        raw = raw[:s] + "\n\n" + text + "\n\n" + tail.lstrip("\n")
    return raw, done


PAGE_MIN_W = 400        # a picture this big that is not a strip may be a whole page of text
PAGE_MIN_H = 500
PAGE_MIN_WORDS = 80     # the OCR result must be real prose before it replaces the picture
PAGE_MIN_SENTENCES = 3


def page_info(src, name):
    """(page, width, height) if this is a big Picture (not a strip) that may be a whole page of text, else None."""
    m = re.match(r"_page_(\d+)_Picture_\d+\.(?:jpe?g|png)$", name)
    f = src / name
    if not m or not f.is_file():
        return None
    with Image.open(f) as im:
        w, h = im.size
    if w < PAGE_MIN_W or h < PAGE_MIN_H or w / h >= STRIP_MIN_RATIO:
        return None
    return m.group(1), w, h


def is_prose(text):
    body = IMG_LINK.sub("", text)
    words = re.findall(r"[^\W\d_]{2,}", body)
    sentences = re.findall(r"[.!?](?:\s|$)", body)
    letters = sum(c.isalpha() for c in body)
    dense = len(body.replace(" ", "").replace("\n", ""))
    return len(words) >= PAGE_MIN_WORDS and len(sentences) >= PAGE_MIN_SENTENCES and letters >= 0.6 * dense


def ocr_page(f, work):
    """OCR one big picture with Marker (same server, same OCR as the pages). If Marker sees a picture
    in it again, retry with the whole image forced to one text block. Returns (text, folder with the
    figures Marker found in it), or None if it is not prose. Cached in .work/pages/."""
    pdir = work / "pages"
    pdir.mkdir(exist_ok=True)
    with Image.open(f) as im:
        rgb = im.convert("RGB")
    key = hashlib.sha1(rgb.tobytes()).hexdigest()[:12]
    failed = pdir / f"{key}.keep"
    if failed.exists():
        return None
    png = pdir / f"{key}.png"
    if not png.is_file():
        rgb.save(png)
    for stem, extra in ((key, []), (key + "t", ["--force_layout_block", "Text"])):
        od = pdir / "out" / stem
        md = od / f"{stem}.md"
        if not md.is_file():
            pdf = pdir / f"{stem}.pdf"
            build_pdf([png], pdf)
            subprocess.run(["marker_single", str(pdf), "--output_dir", str(pdir / "out"), "--force_ocr", *extra],
                           capture_output=True, text=True)
            (od / f"{stem}_meta.json").unlink(missing_ok=True)
        if md.is_file():
            text = md.read_text(encoding="utf-8").strip()
            if is_prose(text):
                return text, od
    failed.write_text("not prose", encoding="utf-8")
    return None


def textify_pages(raw, src, drop, work, n):
    """Surya sometimes labels a whole page of text as one Picture, so that text is never OCR'd.
    OCR each big picture on its own and put the text in its place when it is real prose.
    Figures Marker finds inside it are copied into src under new names.
    Returns (new Markdown, names of the pictures that became text, names of the new figures)."""
    done, extra = set(), []

    def sub(m):
        name = m.group(1)
        if name in drop:
            return m.group(0)
        info = page_info(src, name)
        if not info:
            return m.group(0)
        res = ocr_page(src / name, work)
        if res is None:
            print(f"   [{n}] big picture left as image (not prose): {name}")
            return m.group(0)
        text, od = res
        j = 0
        for img in sorted(od.iterdir()):
            if img.suffix.lower() not in {".jpeg", ".jpg", ".png"}:
                continue
            j += 1
            new = f"{Path(name).stem}_inner{j}{img.suffix}"
            shutil.copy2(img, src / new)
            text = text.replace(f"({img.name})", f"({new})")
            extra.append(new)
        done.add(name)
        print(f"   [{n}] whole-page picture to text: {name}" + (f" ({j} figures kept)" if j else ""))
        return "\n\n" + text + "\n\n"

    raw = IMG_LINK.sub(sub, raw)
    return raw, done, extra


def merge(parts, root, work, refs):
    chunks, stripped = [], 0
    logos = find_logos(parts, work)
    for i, d in enumerate(parts, 1):
        n = f"{i:02d}"
        src = work / "out" / n
        keep, drop = set(), set()
        for img in sorted(src.iterdir()):
            if img.suffix.lower() not in {".jpeg", ".jpg", ".png"}:
                continue
            if (n, img.name) in logos or (refs and is_skipped(img, refs)):
                drop.add(img.name)
                print(f"   [{n}] stripped logo: {img.name}")
            else:
                shutil.copy2(img, root / f"c{n}{img.name}")   # prefix avoids name clashes between parts
                keep.add(img.name)

        raw = md_headers.fix((src / f"{n}.md").read_text(encoding="utf-8"))
        imgs = part_pages(d, work, n)
        raw = page_marks(raw, lambda i: name_page(imgs[i].stem) if i < len(imgs) else None)
        raw, texted = textify_strips(raw, src, drop, work, n)
        raw, paged, inner = textify_pages(raw, src, drop, work, n)
        for name in texted | paged:
            keep.discard(name)
            (root / f"c{n}{name}").unlink(missing_ok=True)
        for name in inner:
            if refs and is_skipped(src / name, refs):
                drop.add(name)
                print(f"   [{n}] stripped logo: {name}")
            else:
                shutil.copy2(src / name, root / f"c{n}{name}")
                keep.add(name)

        def fix(m):
            t = m.group(1)
            if t in drop:
                return ""
            if t in keep:
                return m.group(0).replace(t, f"c{n}{t}")
            return m.group(0)

        text = IMG_LINK.sub(fix, raw)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        text = fix_lists(text)
        chunks.append(f"<!-- {d.name} -->\n\n{text}\n")
        stripped += len(drop)
    out = root / f"{root.name}.md"
    out.write_text("\n\n".join(chunks), encoding="utf-8")
    try:
        import md_rotate
        md_rotate.rotate(root)
    except Exception as e:
        print(f"image rotation skipped: {e}")
    print(f"done: {out} ({stripped} logo images stripped)")


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    book, paths = sys.argv[1], sys.argv[2:]
    root = Path.home() / "Downloads" / "Marker" / book
    work = root / ".work"
    parts = find_parts(paths)

    print("order:")
    for i, d in enumerate(parts, 1):
        imgs = page_images(d)
        names = [f.stem for f in imgs]
        shown = names if len(names) <= 8 else names[:4] + ["..."] + names[-3:]
        print(f"  {i:02d} {d.name} (rank {rank(d.name)}, {len(imgs)} pages): {', '.join(shown)}")
    if os.environ.get("DRY_RUN") == "1":
        return

    (work / "pdf").mkdir(parents=True, exist_ok=True)
    (work / "out").mkdir(exist_ok=True)
    force_ocr = os.environ.get("FORCE_OCR", "1") != "0"
    keep_alive = os.environ.get("KEEP_ALIVE", "0") == "1"
    if keep_alive:
        os.environ["SURYA_INFERENCE_KEEP_ALIVE"] = "true"
    refs = load_skip_refs()

    try:
        for i, d in enumerate(parts, 1):
            n = f"{i:02d}"
            print(f">> [{n}] {d.name}")
            if (work / "out" / n / f"{n}.md").exists():
                print("   already converted, skipping")
                continue
            pdf = work / "pdf" / f"{n}.pdf"
            build_pdf(part_pages(d, work, n), pdf)
            cmd = ["marker_single", str(pdf), "--output_dir", str(work / "out")]
            if force_ocr:
                cmd.append("--force_ocr")
            if os.environ.get("MD_PAGES", "1") != "0":
                cmd += ["--MarkdownRenderer_paginate_output", "--keep_pageheader_in_output"]
            subprocess.run(cmd, check=True)
            (work / "out" / n / f"{n}_meta.json").unlink(missing_ok=True)
    finally:
        if keep_alive:
            subprocess.run(["pkill", "-f", "llama-server.*surya-2"], check=False)
    merge(parts, root, work, refs)


if __name__ == "__main__":
    main()
