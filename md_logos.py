"""
md_logos.py - remove logos (images that repeat on several pages) from a finished Marker output folder.

usage:  md_logos.py FOLDER [--dry]

FOLDER holds <name>.md and its images, as marker_single wrote them (for example
~/Downloads/Marker/<name>). An image that looks the same on LOGO_MIN_PAGES or more different
pages is a logo: its file is deleted and its link is removed from the .md. Sample crops in
~/.config/marker/skip/ are removed too (same close-match rule as marker book).
--dry only prints what would be removed.
--diag [SHEET.png] explains a missed logo: prints the best match of every small image and writes a
contact sheet (default: the system temp dir). Changes nothing in FOLDER.

Needs numpy and Pillow, so run it with the marker venv's python:
  "$(pipx environment --value PIPX_LOCAL_VENVS)/marker-pdf/bin/python" md_logos.py FOLDER

md_server.py run calls this after every marker_single run. MD_LOGOS=0 turns that off.
The thresholds are the ones md_book.py uses for marker book.
"""
import re
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from md_book import IMG_LINK, LOGO_MAX_AREA, LOGO_MAX_DIFF, LOGO_MAX_RATIO_DIFF, LOGO_MIN_PAGES, copies, load_skip_refs, signature

IMAGES = {".jpeg", ".jpg", ".png"}
SMALL_PX = 300      # both sides under this: shape matching (logos, icons) instead of plain pixel difference
SHAPE_MIN_NCC = 0.80   # absolute correlation of the 64x64 signatures, 1.0 = same shape
SHAPE_MAX_RATIO_DIFF = 0.12   # variants of one logo crop a bit differently


BLANK_MAX_INK = 0.001   # share of pixels that differ from the background, under this the image is an empty page


def blank(path):
    with Image.open(path) as im:
        g = np.asarray(im.convert("L"), dtype=np.float32)
    return float((np.abs(g - np.median(g)) > 25).mean()) < BLANK_MAX_INK


def same(sig_a, ratio_a, sig_b, ratio_b):
    return abs(ratio_a / ratio_b - 1) < LOGO_MAX_RATIO_DIFF and float(np.abs(sig_a - sig_b).mean()) < LOGO_MAX_DIFF


def ncc(a, b):
    a = a - a.mean()
    b = b - b.mean()
    den = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return abs(float((a * b).sum()) / den) if den > 1e-6 else 0.0


def shape_groups(folder, items):
    """Small images that look alike in shape on enough different pages (single-link groups)."""
    small = []
    for it in items:
        with Image.open(folder / it[0]) as im:
            if max(im.size) < SMALL_PX:
                small.append(it)
    parent = list(range(len(small)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(small)):
        for j in range(i + 1, len(small)):
            a, b = small[i], small[j]
            if abs(a[3] / b[3] - 1) < SHAPE_MAX_RATIO_DIFF and ncc(a[2], b[2]) >= SHAPE_MIN_NCC:
                parent[find(i)] = find(j)
    groups = {}
    for i, it in enumerate(small):
        groups.setdefault(find(i), []).append(it)
    return list(groups.values())


def find_logos(folder):
    """Names of the images in FOLDER that are logos: groups that look the same on enough pages,
    plus anything that closely matches a sample in ~/.config/marker/skip/."""
    items = []   # (file name, page, signature, aspect ratio)
    blanks = set()
    for img in sorted(folder.iterdir()):
        if img.suffix.lower() not in IMAGES:
            continue
        try:
            sig, ratio = signature(img)
        except Exception as e:
            print(f"   skipping unreadable image {img.name}: {e}")
            continue
        if blank(img):
            blanks.add(img.name)
            print(f"   blank page: {img.name}")
            continue
        m = re.match(r"_page_(\d+)_", img.name)
        with Image.open(img) as im:
            area = im.size[0] * im.size[1]
        items.append((img.name, m.group(1) if m else img.name, sig, ratio, area))
    groups = []   # [first image's signature, its ratio, members]
    for it in items:
        for g in groups:
            if same(it[2], it[3], g[0], g[1]) and copies(folder / it[0], folder / g[2][0][0]):
                g[2].append(it)
                break
        else:
            groups.append([it[2], it[3], [it]])
    drop = set(blanks)
    for g in groups:
        pages = {it[1] for it in g[2]}
        if len(pages) >= LOGO_MIN_PAGES and max(it[4] for it in g[2]) < LOGO_MAX_AREA:
            drop |= {it[0] for it in g[2]}
            print(f"   logo group: {len(g[2])} images on {len(pages)} pages: {', '.join(it[0] for it in g[2])}")
    for g in shape_groups(folder, items):
        pages = {it[1] for it in g}
        if len(pages) >= LOGO_MIN_PAGES:
            new = {it[0] for it in g} - drop
            if new:
                print(f"   logo variants (shape match): {len(g)} images on {len(pages)} pages: {', '.join(it[0] for it in g)}")
            drop |= {it[0] for it in g}
    refs = load_skip_refs()
    for it in items:
        if it[0] not in drop and any(same(it[2], it[3], rs, r) and copies(folder / it[0], rp) for rs, r, rp in refs):
            drop.add(it[0])
            print(f"   matches a sample in the skip folder: {it[0]}")
    return drop


def strip(folder, dry=False):
    """Remove the logos from FOLDER. Returns the number of images removed (or found, with dry)."""
    folder = Path(folder)
    md = folder / f"{folder.name}.md"
    if not md.is_file():
        found = sorted(folder.glob("*.md"))
        if len(found) != 1:
            print(f"md_logos: no single .md file in {folder}, nothing done")
            return 0
        md = found[0]
    drop = find_logos(folder)
    if not drop:
        print("md_logos: no logos found")
        return 0
    if dry:
        print(f"md_logos: dry run, would remove {len(drop)} images from {md.name}")
        return len(drop)
    text = md.read_text(encoding="utf-8")
    links = sum(1 for m in IMG_LINK.finditer(text) if m.group(1) in drop)
    text = IMG_LINK.sub(lambda m: "" if m.group(1) in drop else m.group(0), text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    md.write_text(text, encoding="utf-8")        # the links go first, so a crash never leaves a link to a missing file
    for name in drop:
        (folder / name).unlink(missing_ok=True)
    print(f"md_logos: removed {len(drop)} logo images and {links} links from {md.name}")
    return len(drop)


def diag(folder, sheet=None):
    """Why is a logo missed? Prints every small image's best match on another page (plain diff and
    shape correlation) and writes a labelled contact sheet to look at. Changes nothing in FOLDER."""
    from PIL import ImageDraw
    folder = Path(folder)
    data = {}
    for f in sorted(folder.iterdir()):
        if f.suffix.lower() not in IMAGES:
            continue
        with Image.open(f) as im:
            if max(im.size) >= SMALL_PX:
                continue
        data[f.name] = signature(f)

    def page(n):
        m = re.match(r"_page_(\d+)_", n)
        return int(m.group(1)) if m else -1

    def short(n):
        return n.replace("_page_", "p").replace(".jpeg", "").replace(".jpg", "").replace(".png", "").replace("Picture_", "P")

    names = sorted(data, key=lambda n: (page(n), n))
    print(f"{len(names)} small images. plain diff needs < {LOGO_MAX_DIFF}, shape correlation needs >= {SHAPE_MIN_NCC}\n")
    print(f"{'image':22} {'ratio':>6}  {'best plain diff':>22}  {'best shape corr':>22}")
    for n in names:
        sig, ratio = data[n]
        bd, bc = (1e9, ""), (-1.0, "")
        for o in names:
            if o == n or page(o) == page(n):
                continue
            d = float(np.abs(sig - data[o][0]).mean())
            c = ncc(sig, data[o][0])
            if d < bd[0]:
                bd = (d, short(o))
            if c > bc[0]:
                bc = (c, short(o))
        print(f"{short(n):22} {ratio:6.3f}  {bd[0]:8.1f} {bd[1]:>13}  {bc[0]:8.2f} {bc[1]:>13}")
    out = Path(sheet) if sheet else Path(tempfile.gettempdir()) / "logos_sheet.png"
    cw, ch, cols = 170, 190, 6
    img = Image.new("RGB", (cols * cw, ((len(names) + cols - 1) // cols or 1) * ch), (200, 200, 200))
    d = ImageDraw.Draw(img)
    for i, n in enumerate(names):
        x, y = (i % cols) * cw, (i // cols) * ch
        with Image.open(folder / n) as im:
            im = im.convert("RGB")
            im.thumbnail((cw - 10, ch - 40))
            img.paste(im, (x + 5, y + 5))
        d.text((x + 5, y + ch - 28), short(n), fill=(0, 0, 0))
    img.save(out)
    print(f"\ncontact sheet: {out}")


def main(argv):
    flags = ("--dry", "--diag")
    args = [a for a in argv if a not in flags]
    if "--diag" in argv:
        if not 1 <= len(args) <= 2 or not Path(args[0]).is_dir():
            print(__doc__)
            return 2
        diag(args[0], args[1] if len(args) > 1 else None)
        return 0
    if len(args) != 1 or not Path(args[0]).is_dir():
        print(__doc__)
        return 2
    strip(args[0], "--dry" in argv)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
