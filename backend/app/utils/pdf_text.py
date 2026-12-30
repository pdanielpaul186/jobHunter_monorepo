"""Extract plain text from PDF files (ATS checks, validation)."""

from __future__ import annotations

from pathlib import Path


def extract_pdf_text(filepath: str | Path) -> str:
    path = Path(filepath)
    if not path.is_file():
        return ""
    try:
        import fitz

        doc = fitz.open(str(path))
        try:
            parts = [page.get_text() for page in doc]
        finally:
            doc.close()
        text = "\n".join(parts)
        if text.strip():
            return text
    except Exception:
        pass

    try:
        import pdfplumber

        chunks = []
        with pdfplumber.open(str(path)) as pdf:
            for page in pdf.pages:
                chunks.append(page.extract_text() or "")
        return "\n".join(chunks)
    except Exception:
        return ""