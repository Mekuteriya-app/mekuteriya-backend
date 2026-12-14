"""Reads the Amharic column of the scanned Synaxarium (ethiopianorthodox.org) with OCR.

A one-time tool, not part of the server. It needs `tesseract-ocr`, `tesseract-ocr-amh`
and `poppler-utils` (pdftoppm, pdfinfo):

    uv run --with pillow python scripts/ocr_synaxarium_am.py BOOKS_DIR OUT_DIR

BOOKS_DIR holds the 13 month PDFs ("ስንክሳር ዘመስከረም.pdf" ...). For every scan it writes
OUT_DIR/<month>/<scan>-<page>.txt. Finished scans are skipped, so it can be stopped and
started again. Then make the review files:

    uv run python -m mekuteriya_backend.load_content review-am OUT_DIR data/synaxarium_am

How one scan is read:
1. Render it at 300 dpi and turn it upright (the angle at which tesseract is most sure).
2. A landscape scan is two book pages: cut it at the line between them.
3. Every book page has Ge'ez and Amharic columns: cut at the line between them and keep
   the column that looks Amharic (common Amharic words win over common Ge'ez words).
"""

import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from itertools import repeat
from pathlib import Path

from PIL import Image, ImageOps

MONTH_FILES = [
    "ስንክሳር ዘመስከረም", "ስነክሳር ዘጥቅምት", "ስንክሳር ዘኅዳር", "ስንክሳር ዘታኅሣሥ",
    "ስንክሳር ዘጥር", "ስንክሳር ዘየካቲት", "ስንክሳር ዘመጋቢት", "ስንክሳር ዘሚያዚያ",
    "ስንክሳር ዘግንቦት", "ስንክሳር ዘሰኔ", "ስንክሳር ዘሐምሌ", "ስንክሳር ዘነሐሴ", "ስንክሳር ዘጳጉሜን",
]
AMHARIC = ("ነው", "ዘንድ", "ይህ", "በዚች", "እርሱ", "ሆነ", "ጊዜ", "ሁሉ", "ውስጥ", "ወደ", "አለ")
GEEZ = ("ወእምዝ", "በዛቲ", "ውእቱ", "ዘንተ", "ኀበ", "ወይቤ", "እምድኅረ", "ወሶበ", "ለዓለመ", "ኮነ")
# one tesseract per CPU core, each using one core (more threads each only slows it down)
ENV = {**os.environ, "OMP_THREAD_LIMIT": "1"}


def tesseract(img: Image.Image, *options: str) -> str:
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        img.save(f.name)
        return subprocess.run(
            ["tesseract", f.name, "-", "-l", "amh", *options],
            check=True, capture_output=True, text=True, env=ENV,
        ).stdout


def upright_angle(img: Image.Image) -> int:
    """0, 90, 180 or 270: the angle at which a sample of the page reads best."""
    small = img.copy()
    small.thumbnail((1800, 1800))
    best, best_conf = 0, -1.0
    for angle in (0, 90, 180, 270):
        turned = small.rotate(-angle, expand=True)
        w, h = turned.size
        tsv = tesseract(turned.crop((w // 8, h // 4, w * 7 // 8, h // 2)), "--psm", "6", "tsv")
        confs = [
            float(cols[10])
            for cols in (row.split("\t") for row in tsv.splitlines()[1:])
            if len(cols) >= 12 and cols[11].strip()
        ]
        conf = sum(confs) / len(confs) if confs else 0
        if conf > best_conf:
            best, best_conf = angle, conf
        if angle == 0 and conf >= 75:
            break  # upright reads well: no need to try the others
    return best


def find_split(img: Image.Image, lo: float, hi: float) -> int:
    """x of the line between two columns, searched between lo and hi (parts of the width).
    A printed line is dark on almost every row; if there is none, take the emptiest gap."""
    px = img.load()
    w, h = img.size
    rows = range(int(h * 0.12), int(h * 0.92), 3)
    xs = range(int(w * lo), int(w * hi))
    dark = {x: sum(1 for y in rows if px[x, y] < 150) / len(rows) for x in xs}
    rule = max(xs, key=lambda x: dark[x])
    if dark[rule] > 0.6:
        return rule
    band = {x: sum(dark.get(x + d, 1) for d in range(-7, 8)) for x in xs}
    return min(xs, key=lambda x: band[x])


def amharic_score(text: str) -> int:
    return sum(text.count(w) for w in AMHARIC) - sum(text.count(w) for w in GEEZ)


def read_column(col: Image.Image) -> str:
    col = ImageOps.autocontrast(col, cutoff=1)
    if col.width < 1400:  # the 150 dpi scans: enlarge
        col = col.resize((col.width * 2, col.height * 2), Image.Resampling.LANCZOS)
    return tesseract(col, "--psm", "4")


def amharic_pages(img: Image.Image) -> list[str]:
    """The Amharic text of each book page on one scan."""
    angle = upright_angle(img)
    if angle:
        img = img.rotate(-angle, expand=True)
    w, h = img.size
    if w > h:  # two book pages side by side
        x = find_split(img, 0.4, 0.6)
        pages = [img.crop((0, 0, x, h)), img.crop((x, 0, w, h))]
    else:
        pages = [img]
    texts = []
    for page in pages:
        pw, ph = page.size
        x = find_split(page, 0.35, 0.65)
        right = read_column(page.crop((x + 4, 0, pw, ph)))  # usually the Amharic one
        if amharic_score(right) >= 5:
            texts.append(right)
            continue
        left = read_column(page.crop((0, 0, x - 4, ph)))
        texts.append(right if amharic_score(right) >= amharic_score(left) else left)
    return texts


def do_scan(pdf: Path, number: int, out: Path) -> None:
    base = out / f"{number:03d}"
    if base.with_suffix(".done").exists():
        return
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "scan"
        subprocess.run(
            ["pdftoppm", "-f", str(number), "-l", str(number), "-r", "300", "-gray",
             "-png", "-singlefile", str(pdf), str(png)],
            check=True,
        )
        img = Image.open(png.with_suffix(".png")).convert("L")
        for n, text in enumerate(amharic_pages(img)):
            Path(f"{base}-{n}.txt").write_text(text, encoding="utf-8")
    base.with_suffix(".done").touch()


def main() -> None:
    books, out_root = Path(sys.argv[1]), Path(sys.argv[2])
    for month, name in enumerate(MONTH_FILES, start=1):
        pdf = books / f"{name}.pdf"
        out = out_root / f"{month:02d}"
        out.mkdir(parents=True, exist_ok=True)
        info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True)
        scans = int(next(l.split()[1] for l in info.stdout.splitlines() if l.startswith("Pages:")))
        with ThreadPoolExecutor(max_workers=os.cpu_count()) as pool:
            list(pool.map(do_scan, repeat(pdf), range(1, scans + 1), repeat(out)))
        print(f"{name}: {scans} scans done", flush=True)


if __name__ == "__main__":
    main()
