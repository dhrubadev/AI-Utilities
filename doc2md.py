#!/usr/bin/env python3
"""
doc2md.py — Convert PDFs, images, and Word docs to clean markdown
before you attach them to a Claude conversation.

Why this exists:
markitdown's PDF converter (pdfplumber/pdfminer) only pulls text that is
already encoded in the file. It does NOT run OCR. Its image converter only
does LLM captioning (via an OpenAI-style client) — also not OCR.
So a scanned PDF or a photo of a document comes out empty or as a caption,
not as text. This script detects that case and runs real OCR (tesseract)
as a fallback, then hands everything to markitdown for final formatting.

Install (macOS):
    brew install tesseract
    pip install markitdown[all] pytesseract pymupdf pillow

Usage:
    python3 doc2md.py input.pdf                 -> prints markdown to stdout
    python3 doc2md.py input.pdf -o out.md        -> writes to file
    python3 doc2md.py photo.jpg -o out.md         -> OCRs the image
    python3 doc2md.py contract.docx -o out.md     -> plain markitdown, no OCR needed
    python3 doc2md.py input.pdf --force-ocr       -> OCR every page regardless
"""

import argparse
import sys
from pathlib import Path

from markitdown import MarkItDown

OCR_LANG = "eng"
# If a PDF page yields fewer than this many characters of native text,
# treat it as scanned/image-only and OCR it instead.
MIN_CHARS_PER_PAGE = 40


def ocr_image_file(path: Path) -> str:
    """Run tesseract OCR on a standalone image file."""
    import pytesseract
    from PIL import Image

    img = Image.open(path)
    text = pytesseract.image_to_string(img, lang=OCR_LANG)
    return text.strip()


def ocr_pdf(path: Path, force: bool = False) -> str:
    """
    Walk each page of a PDF. If a page has little or no extractable text
    (i.e. it's a scanned image), rasterize it and OCR it. Otherwise keep
    the native text. Returns one combined markdown-ish text blob.
    """
    import fitz  # pymupdf
    import pytesseract
    from PIL import Image
    import io

    doc = fitz.open(path)
    pages_out = []

    for page_num, page in enumerate(doc, start=1):
        native_text = page.get_text().strip()

        needs_ocr = force or len(native_text) < MIN_CHARS_PER_PAGE

        if needs_ocr:
            # Render page to an image at 2x zoom for better OCR accuracy
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            text = pytesseract.image_to_string(img, lang=OCR_LANG).strip()
            source = "ocr"
        else:
            text = native_text
            source = "native"

        pages_out.append(f"<!-- page {page_num} ({source}) -->\n\n{text}")

    doc.close()
    return "\n\n---\n\n".join(pages_out)


def needs_ocr_pass(path: Path) -> bool:
    """Quick check: does this PDF have essentially no extractable text?"""
    import fitz

    doc = fitz.open(path)
    page_count = doc.page_count
    total_chars = sum(len(p.get_text().strip()) for p in doc)
    doc.close()
    # Very low text-per-page average = almost certainly scanned
    return total_chars < MIN_CHARS_PER_PAGE * max(1, page_count)


def convert(path: Path, force_ocr: bool = False) -> str:
    suffix = path.suffix.lower()

    if suffix in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tiff"):
        ocr_text = ocr_image_file(path)
        if ocr_text:
            return f"# {path.name}\n\n{ocr_text}\n"
        return f"# {path.name}\n\n*(no text detected by OCR)*\n"

    if suffix == ".pdf":
        if force_ocr or needs_ocr_pass(path):
            text = ocr_pdf(path, force=force_ocr)
            return f"# {path.name}\n\n{text}\n"
        # Has real embedded text — let markitdown's PDF converter handle
        # tables and structure, it does a better job than raw OCR here.
        md = MarkItDown()
        result = md.convert(str(path))
        return result.markdown

    # docx, pptx, xlsx, etc. — markitdown handles these natively, no OCR needed
    md = MarkItDown()
    result = md.convert(str(path))
    return result.markdown


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="Path to pdf/image/docx file")
    parser.add_argument("-o", "--output", help="Write markdown to this file instead of stdout")
    parser.add_argument("--force-ocr", action="store_true",
                         help="OCR every PDF page even if native text exists (use for garbled PDFs)")
    args = parser.parse_args()

    in_path = Path(args.input).expanduser()
    if not in_path.exists():
        print(f"File not found: {in_path}", file=sys.stderr)
        sys.exit(1)

    markdown = convert(in_path, force_ocr=args.force_ocr)

    if args.output:
        out_path = Path(args.output).expanduser()
        out_path.write_text(markdown)
        print(f"Wrote {len(markdown)} chars to {out_path}")
    else:
        print(markdown)


if __name__ == "__main__":
    main()
