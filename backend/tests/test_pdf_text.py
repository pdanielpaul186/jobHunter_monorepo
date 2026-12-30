"""PDF text extraction fallbacks."""

from pathlib import Path
from unittest.mock import MagicMock, patch

from app.utils import pdf_text


def test_extract_pdf_text_fitz_failure_falls_back_to_pdfplumber(tmp_path):
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")

    with patch("fitz.open", side_effect=RuntimeError("corrupt page")), patch(
        "pdfplumber.open"
    ) as mock_open:
        mock_pdf = MagicMock()
        mock_page = MagicMock()
        mock_page.extract_text.return_value = "fallback text"
        mock_pdf.pages = [mock_page]
        mock_open.return_value.__enter__.return_value = mock_pdf

        out = pdf_text.extract_pdf_text(pdf)
        assert "fallback text" in out
        mock_open.assert_called_once()