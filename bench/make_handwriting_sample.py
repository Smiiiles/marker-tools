#!/usr/bin/env python3
"""
Rebuild bench/handwriting-sample.pdf from three real handwritten pages in GNHK
(GoodNotes Handwriting Kollection, Lee, Chung and Lee, ICDAR 2021, CC BY 4.0,
https://github.com/GoodNotes/GNHK-dataset). Phone photos of real notebooks: uneven
light, ruled paper, ink showing through, slanted lines. English, since no open
set of modern Swedish handwriting exists. The answer key is
bench/handwriting-sample.txt (GNHK's labels, read-order fixed, unreadable words dropped).

usage: make_handwriting_sample.py [OUT.pdf]
"""
import io
import sys
import urllib.request
from pathlib import Path

from PIL import Image, ImageOps

REV = "904297760a9fec813fdc1ecb5f8055cb1ca03550"
URL = f"https://huggingface.co/datasets/aryaman27/goodnotes-handwritten-dataset/resolve/{REV}/test_data/test/"
PAGES = ["eng_EU_227.jpg", "eng_EU_094.jpg", "eng_EU_216.jpg"]
LONG = 2200


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("handwriting-sample.pdf"))
    imgs = []
    for name in PAGES:
        with urllib.request.urlopen(URL + name) as r:
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(r.read()))).convert("RGB")
        im.thumbnail((LONG, LONG), Image.LANCZOS)
        imgs.append(im)
    imgs[0].save(out, "PDF", save_all=True, append_images=imgs[1:], resolution=200, quality=80)
    print("wrote", out)


if __name__ == "__main__":
    main()
