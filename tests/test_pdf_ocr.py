"""Scanned PDFs (image-only, no text layer) must yield text via OCR.

Regression guard for the silent OCR no-op: pymupdf4llm resolves its OCR
function at runtime and returns None when no engine is found, which makes
`use_ocr=True` a no-op and turns scanned PDFs into empty output.
"""

from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw

from docuflow.processing.converters.document_converter import convert_pdf_to_markdown


def _make_scanned_pdf(tmp_path: Path) -> Path:
    """Build a PDF whose only content is a bitmap, so it has no text layer."""
    png = tmp_path / "scan.png"
    img = Image.new("RGB", (1200, 400), "white")
    draw = ImageDraw.Draw(img)
    draw.text((60, 120), "INVOICE 2024-0042 TOTAL 1500 USD", fill="black", size=48)
    img.save(png)

    pdf = tmp_path / "scan.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=200)
    page.insert_image(page.rect, filename=str(png))
    doc.save(pdf)
    doc.close()
    return pdf


def test_scanned_pdf_produces_text(tmp_path: Path) -> None:
    pdf = _make_scanned_pdf(tmp_path)

    with pymupdf.open(pdf) as doc:
        assert "".join(page.get_text() for page in doc).strip() == "", "fixture is not a true scan"

    markdown = convert_pdf_to_markdown(pdf)

    assert markdown.strip() != "", "image-only PDF produced no text: OCR did not run"
    assert "INVOICE" in markdown.upper()
