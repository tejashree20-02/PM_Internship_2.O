import tempfile
import unittest
from pathlib import Path

import pymupdf

from app.resume_text import extract_text_from_pdf


class ResumeTextExtractionTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.pdf_path = Path(self.temporary_directory.name) / "resume.pdf"

    def tearDown(self):
        self.temporary_directory.cleanup()

    def write_pdf(self, text: str | None = None):
        document = pymupdf.open()
        page = document.new_page()
        if text:
            page.insert_textbox(pymupdf.Rect(50, 50, 500, 700), text)
        document.save(self.pdf_path)
        document.close()

    def test_extracts_text_from_pdf(self):
        self.write_pdf("Student resume text")

        text, truncated = extract_text_from_pdf(self.pdf_path)

        self.assertIn("Student resume text", text)
        self.assertFalse(truncated)

    def test_empty_pdf_returns_empty_text(self):
        self.write_pdf()

        text, truncated = extract_text_from_pdf(self.pdf_path)

        self.assertEqual(text, "")
        self.assertFalse(truncated)

    def test_extracted_text_is_limited(self):
        self.write_pdf("Resume text " * 200)

        text, truncated = extract_text_from_pdf(self.pdf_path, max_characters=100)

        self.assertLessEqual(len(text), 100)
        self.assertTrue(truncated)

    def test_corrupt_pdf_raises_an_error_for_route_to_handle(self):
        self.pdf_path.write_bytes(b"%PDF-1.7\nnot a real PDF")

        with self.assertRaises(Exception):
            extract_text_from_pdf(self.pdf_path)


if __name__ == "__main__":
    unittest.main()