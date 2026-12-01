import subprocess
from pathlib import Path

import pandas as pd
import pymupdf
import pymupdf.layout  # noqa: F401
import pymupdf4llm
from rapidocr import RapidOCR

from docuflow.interfaces import BaseConverter
from docuflow.schemas import RawDocument
from docuflow.utils import get_logger

logger = get_logger(__name__)

# DPI used when rasterising a PDF page for OCR. 200 is enough for body text
# while keeping the render fast.
OCR_DPI = 200


def _ocr_pages_without_text(pdf_file: Path) -> str:
    """OCR only the pages that carry no text layer (i.e. scanned pages).

    pymupdf4llm's own `use_ocr` path does not reliably trigger on image-only
    pages, so pages with an empty text layer are rasterised and read with
    RapidOCR directly. Pages that already have a text layer are left alone.
    """
    ocr: RapidOCR | None = None
    page_texts: list[str] = []

    with pymupdf.open(pdf_file) as doc:  # type: ignore[no-untyped-call]
        for page in doc:
            if page.get_text().strip():
                continue

            if ocr is None:
                ocr = RapidOCR()

            pix = page.get_pixmap(dpi=OCR_DPI)
            result = ocr(pix.tobytes("png"))
            lines = list(getattr(result, "txts", None) or [])

            if lines:
                page_texts.append("\n".join(lines))
                logger.info("OCR recovered %s line(s) from page %s", len(lines), page.number + 1)
            else:
                logger.warning(
                    "OCR found no text on page %s of %s; the page may be blank or unreadable",
                    page.number + 1,
                    pdf_file.name,
                )

    return "\n\n".join(page_texts)


def convert_pdf_to_markdown(pdf_file: Path) -> str:
    """Convert a PDF file into markdown, OCR'ing pages with no text layer."""
    pdf_file = pdf_file.expanduser().resolve()
    try:
        markdown_text = str(pymupdf4llm.to_markdown(pdf_file))

        ocr_text = _ocr_pages_without_text(pdf_file)
        if ocr_text:
            markdown_text = f"{markdown_text}\n\n{ocr_text}".strip()

        if not markdown_text.strip():
            logger.warning("PDF %s produced no text; it may be a blank or unreadable scan", pdf_file)
        else:
            logger.info("Converted PDF %s into %s characters of markdown", pdf_file, len(markdown_text))
        return markdown_text
    except Exception as exc:
        logger.exception("Failed to convert PDF %s", pdf_file)
        raise RuntimeError(f"PDF conversion failed for {pdf_file}") from exc


def convert_docx_to_markdown(docx_file: Path) -> str:
    """Convert a DOCX file into markdown using pandoc."""
    docx_file = docx_file.expanduser().resolve()
    try:
        result = subprocess.run(
            ["pandoc", str(docx_file), "-t", "markdown", "--wrap=none"],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        logger.info("Converted DOCX %s into %s characters of markdown", docx_file, len(result.stdout))
        return result.stdout
    except Exception as exc:
        logger.exception("Failed to convert DOCX %s", docx_file)
        raise RuntimeError(f"DOCX conversion failed for {docx_file}") from exc


def extract_text_content(file_path: Path) -> str:
    """Read plain-text or markdown files as UTF-8 text."""
    return file_path.expanduser().resolve().read_text(encoding="utf-8")


def convert_spreadsheet_to_markdown(file_path: Path) -> str:
    """Convert spreadsheet (XLS, XLSX, CSV, TSV) to markdown table."""
    file_path = file_path.expanduser().resolve()
    try:
        # Try reading with xlrd for .xls, openpyxl for .xlsx
        if file_path.suffix.lower() == ".xls":
            df = pd.read_excel(file_path, engine="xlrd")
        elif file_path.suffix.lower() == ".xlsx":
            df = pd.read_excel(file_path, engine="openpyxl")
        elif file_path.suffix.lower() in {".csv", ".tsv"}:
            sep = "\t" if file_path.suffix.lower() == ".tsv" else ","
            df = pd.read_csv(file_path, sep=sep)
        else:
            raise ValueError(f"Unsupported spreadsheet format: {file_path.suffix}")

        # Convert to markdown table
        markdown = df.to_markdown(index=False)
        logger.info("Converted spreadsheet %s into %s characters of markdown", file_path, len(markdown))
        return markdown

    except Exception as exc:
        logger.exception("Failed to convert spreadsheet %s", file_path)
        raise RuntimeError(f"Spreadsheet conversion failed for {file_path}") from exc


class DocumentConverter(BaseConverter):
    """Convert document files into normalized markdown or text."""

    SUPPORTED_EXTENSIONS = (".pdf", ".docx", ".txt", ".md", ".xls", ".xlsx", ".csv", ".tsv")

    def convert(self, raw_document: RawDocument) -> str:
        source_path = Path(raw_document.source)
        file_format = raw_document.metadata.get("format", source_path.suffix.lower()).lower()

        if file_format == ".pdf":
            return convert_pdf_to_markdown(source_path)
        if file_format == ".docx":
            return convert_docx_to_markdown(source_path)
        if file_format in {".txt", ".md"}:
            return extract_text_content(source_path)
        if file_format in {".xls", ".xlsx", ".csv", ".tsv"}:
            return convert_spreadsheet_to_markdown(source_path)

        raise ValueError(f"Unsupported document format: {file_format}")
