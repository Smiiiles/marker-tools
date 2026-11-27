"""
md_rotate.py - turn extracted images upright, so text in them reads the right way.

usage:  md_rotate.py FOLDER [--dry]

Every image in FOLDER (as marker_single wrote it) is read with tesseract in all four
orientations. When it reads clearly better turned 90, 180 or 270 degrees, for example a figure
from a book that was scanned turned sideways, it is rotated in place. Images without readable
text are left alone. --dry only prints what would be rotated.

Needs tesseract (Fedora: sudo dnf install tesseract). Language data for swe, eng and deu is
used when installed. MD_ROTATE=0 turns it off.
md_server.py run calls this after every marker_single run, marker book and --chunks at the end.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

IMAGES = {".jpeg", ".jpg", ".png"}
UPRIGHT_WORDS = 8   # this many clear words upright: the other orientations are not tried
MIN_WORDS = 3       # a rotation needs at least this many clear words
MARGIN = 2.0        # and this many times more than upright


def languages():
    r = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True)
    have = set((r.stdout + r.stderr).split())
    return "+".join(l for l in ("swe", "eng", "deu") if l in have) or "eng"


def clear_words(im, lang, tmp):
    """Number of words tesseract reads with high confidence in this image."""
    im.save(tmp)
    r = subprocess.run(["tesseract", tmp, "-", "--psm", "11", "-l", lang, "tsv"],
                       capture_output=True, text=True, timeout=120)
    n = 0
    for line in r.stdout.splitlines()[1:]:
        cols = line.split("\t")
        if len(cols) < 12:
            continue
        try:
            conf = float(cols[10])
        except ValueError:
            continue
        word = cols[11].strip()
        if conf >= 70 and len(word) >= 3 and word.isalpha():
            n += 1
    return n


def best_rotation(path, lang, tmp):
    """(degrees to turn clockwise, clear words per orientation). 0 when upright or unclear."""
    with Image.open(path) as im:
        im = im.convert("L")
    if max(im.size) < 1200:
        f = 1200 / max(im.size)
        im = im.resize((round(im.width * f), round(im.height * f)), Image.Resampling.LANCZOS)
    words = {0: clear_words(im, lang, tmp)}
    if words[0] >= UPRIGHT_WORDS:
        return 0, words
    for deg in (90, 180, 270):
        words[deg] = clear_words(im.rotate(-deg, expand=True), lang, tmp)
    best = max(words, key=words.get)
    if best and words[best] >= MIN_WORDS and words[best] >= MARGIN * max(words[0], 1):
        return best, words
    return 0, words


def rotate(folder, dry=False):
    """Rotate the sideways images in FOLDER. Returns how many were rotated (or found, with dry)."""
    if os.environ.get("MD_ROTATE") == "0":
        return 0
    if not shutil.which("tesseract"):
        print("md_rotate: tesseract not found, images not checked (Fedora: sudo dnf install tesseract)")
        return 0
    lang = languages()
    n = 0
    with tempfile.TemporaryDirectory() as td:
        tmp = os.path.join(td, "page.png")
        for img in sorted(Path(folder).iterdir()):
            if not img.is_file() or img.suffix.lower() not in IMAGES:
                continue
            try:
                deg, words = best_rotation(img, lang, tmp)
            except (OSError, subprocess.SubprocessError):
                continue
            if deg == 0:
                continue
            print(f"   rotated {deg} degrees clockwise (clear words per orientation {words}): {img.name}")
            n += 1
            if dry:
                continue
            with Image.open(img) as im:
                im.load()
                fmt = im.format
                out = im.rotate(-deg, expand=True)
            if fmt == "JPEG":
                out.save(img, format=fmt, quality=95)
            else:
                out.save(img, format=fmt)
    if n:
        print(f"md_rotate: {'would rotate' if dry else 'rotated'} {n} images")
    elif dry:
        print("md_rotate: no sideways images found")
    return n


def main(argv):
    args = [a for a in argv if a != "--dry"]
    if len(args) != 1 or not Path(args[0]).is_dir():
        print(__doc__)
        return 2
    rotate(args[0], "--dry" in argv)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
