import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from PIL import Image

from app import resume_processing
from app.resume_processing import process_resume_pdf


class ResumeProcessingTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.pdf_path = Path(self.temporary_directory.name) / "resume.pdf"

    def tearDown(self):
        self.temporary_directory.cleanup()

    def save_document(self, document):
        document.save(self.pdf_path)
        document.close()
        return self.pdf_path

    def text_page(self, document, text):
        page = document.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 500, 700), text)
        return page

    def image_page(self, document):
        page = document.new_page()
        image = Image.new("RGB", (500, 200), "white")
        image_bytes = io.BytesIO()
        image.save(image_bytes, format="PNG")
        page.insert_image(pymupdf.Rect(50, 50, 550, 250), stream=image_bytes.getvalue())
        return page

    def test_text_pdf_processes_without_invoking_ocr(self):
        document = pymupdf.open()
        self.text_page(
            document,
            "Student resume with education experience and several meaningful qualifications.",
        )
        self.save_document(document)

        with patch("app.resume_processing.configure_tesseract") as configure_ocr:
            result = process_resume_pdf(self.pdf_path)

        self.assertEqual(result.status, "processed")
        self.assertIn("meaningful qualifications", result.extracted_text)
        configure_ocr.assert_not_called()

    def test_image_only_pdf_uses_ocr_fallback(self):
        document = pymupdf.open()
        self.image_page(document)
        self.save_document(document)

        with (
            patch("app.resume_processing.configure_tesseract", return_value=("eng", {"eng"})),
            patch(
                "app.resume_processing.recognize_page_text",
                return_value="Scanned resume with education experience and useful skills.",
            ) as recognize_page,
        ):
            result = process_resume_pdf(self.pdf_path)

        self.assertEqual(result.status, "processed")
        self.assertIn("Scanned resume", result.extracted_text)
        recognize_page.assert_called_once()

    def test_mixed_pdf_ocr_runs_only_for_image_page(self):
        document = pymupdf.open()
        self.text_page(
            document,
            "Student resume with education experience and several meaningful qualifications.",
        )
        self.image_page(document)
        self.save_document(document)
        recognized_page_numbers = []

        def recognize_image_page(page, language, timeout):
            recognized_page_numbers.append(page.number)
            return "Scanned project experience with useful skills."

        with (
            patch("app.resume_processing.configure_tesseract", return_value=("eng", {"eng"})),
            patch("app.resume_processing.recognize_page_text", side_effect=recognize_image_page) as recognize_page,
        ):
            result = process_resume_pdf(self.pdf_path)

        self.assertEqual(result.status, "processed")
        self.assertIn("Student resume", result.extracted_text)
        self.assertIn("Scanned project experience", result.extracted_text)
        self.assertEqual(recognize_page.call_count, 1)
        self.assertEqual(recognized_page_numbers, [1])

    def test_blank_pdf_returns_no_text_without_invoking_ocr(self):
        document = pymupdf.open()
        document.new_page()
        self.save_document(document)

        with patch("app.resume_processing.configure_tesseract") as configure_ocr:
            result = process_resume_pdf(self.pdf_path)

        self.assertEqual(result.status, "no_text")
        self.assertEqual(result.error_category, "no_text_found")
        configure_ocr.assert_not_called()

    def test_missing_ocr_engine_is_reported_without_false_success(self):
        document = pymupdf.open()
        self.image_page(document)
        self.save_document(document)

        with patch(
            "app.resume_processing.configure_tesseract",
            side_effect=RuntimeError("ocr_engine_unavailable"),
        ):
            result = process_resume_pdf(self.pdf_path)

        self.assertEqual(result.status, "failed")
        self.assertEqual(result.error_category, "ocr_engine_unavailable")
        self.assertIsNone(result.extracted_text)
        self.assertIn("OCR is unavailable", result.message)

    def test_corrupt_pdf_returns_safe_failure(self):
        self.pdf_path.write_bytes(b"%PDF-1.7\nnot a valid document")

        result = process_resume_pdf(self.pdf_path)

        self.assertEqual(result.status, "failed")
        self.assertEqual(result.error_category, "corrupt_pdf")
        self.assertNotIn("not a valid document", result.message)

    def test_pdf_over_page_limit_is_rejected(self):
        document = pymupdf.open()
        for _ in range(26):
            document.new_page()
        self.save_document(document)

        result = process_resume_pdf(self.pdf_path)

        self.assertEqual(result.status, "failed")
        self.assertEqual(result.error_category, "complex_pdf")

    def test_ocr_uses_a_bounded_page_timeout(self):
        document = pymupdf.open()
        self.image_page(document)
        self.save_document(document)

        with (
            patch("app.resume_processing.configure_tesseract", return_value=("eng", {"eng"})),
            patch(
                "app.resume_processing.recognize_page_text",
                return_value="Scanned resume with useful education and experience details.",
            ) as recognize,
        ):
            process_resume_pdf(self.pdf_path)

        self.assertLessEqual(
            recognize.call_args.args[2],
            resume_processing.OCR_PAGE_TIMEOUT_SECONDS,
        )

    def test_oversized_render_dimensions_fail_safely(self):
        document = pymupdf.open()
        self.image_page(document)
        self.save_document(document)

        with (
            patch("app.resume_processing.configure_tesseract", return_value=("eng", {"eng"})),
            patch("app.resume_processing.MAX_OCR_PAGE_PIXELS", 1),
        ):
            result = process_resume_pdf(self.pdf_path)

        self.assertEqual(result.status, "failed")
        self.assertEqual(result.error_category, "page_resolution_limit")

    def test_total_processing_time_limit_is_enforced(self):
        document = pymupdf.open()
        document.new_page()
        document.new_page()
        self.save_document(document)

        with patch("app.resume_processing.time.monotonic", side_effect=[0, 61]):
            result = process_resume_pdf(self.pdf_path)

        self.assertEqual(result.status, "failed")
        self.assertEqual(result.error_category, "processing_timeout")


if __name__ == "__main__":
    unittest.main()