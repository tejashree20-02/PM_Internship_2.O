import os
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import pymupdf
import pytesseract

from app.resume_text import extract_page_text

MAX_EXTRACTED_TEXT_CHARS = 80_000
MAX_PDF_PAGES = 25
MAX_OCR_PAGE_PIXELS = 18_000_000
OCR_DPI = 150
OCR_PAGE_TIMEOUT_SECONDS = 10
MAX_PROCESSING_SECONDS = 60
MIN_USABLE_ALPHANUMERIC_CHARS = 20
MIN_USABLE_WORDS = 4


@dataclass
class ProcessingResult:
    status: str
    extracted_text: str | None
    error_category: str | None
    message: str


def has_usable_text(text: str) -> bool:
    alphanumeric_count = sum(character.isalnum() for character in text)
    word_count = len(re.findall(r"[A-Za-z0-9]{2,}", text))
    return (
        alphanumeric_count >= MIN_USABLE_ALPHANUMERIC_CHARS
        and word_count >= MIN_USABLE_WORDS
    )


def configure_tesseract() -> tuple[str, set[str]]:
    configured_command = os.getenv("TESSERACT_CMD")
    if configured_command:
        pytesseract.pytesseract.tesseract_cmd = configured_command

    language = os.getenv("RESUME_OCR_LANGUAGE", "eng").strip() or "eng"
    try:
        pytesseract.get_tesseract_version()
        installed_languages = set(pytesseract.get_languages(config=""))
    except pytesseract.TesseractNotFoundError as exc:
        raise RuntimeError("ocr_engine_unavailable") from exc
    except pytesseract.TesseractError as exc:
        raise RuntimeError("ocr_engine_unavailable") from exc

    if language not in installed_languages:
        raise RuntimeError("ocr_language_unavailable")
    return language, installed_languages


def recognize_page_text(page: pymupdf.Page, language: str, timeout: int) -> str:
    scale = OCR_DPI / 72
    width_pixels = int(page.rect.width * scale)
    height_pixels = int(page.rect.height * scale)
    if width_pixels <= 0 or height_pixels <= 0:
        raise RuntimeError("page_dimensions_invalid")
    if width_pixels * height_pixels > MAX_OCR_PAGE_PIXELS:
        raise RuntimeError("page_resolution_limit")

    pixmap = page.get_pixmap(
        matrix=pymupdf.Matrix(scale, scale),
        alpha=False,
    )
    if pixmap.width * pixmap.height > MAX_OCR_PAGE_PIXELS:
        raise RuntimeError("page_resolution_limit")

    with tempfile.TemporaryDirectory(prefix="pm-internship-ocr-") as temporary_directory:
        image_path = Path(temporary_directory) / "page.png"
        pixmap.save(image_path)
        return pytesseract.image_to_string(
            str(image_path),
            lang=language,
            config="--psm 6",
            timeout=timeout,
        )


def _message_for_failure(category: str) -> str:
    if category == "ocr_engine_unavailable":
        return (
            "Resume uploaded, but OCR is unavailable on this server. "
            "Please upload a text-based PDF or contact support."
        )
    if category == "ocr_language_unavailable":
        return (
            "Resume uploaded, but the configured OCR language data is unavailable. "
            "Please upload a text-based PDF."
        )
    if category == "no_text_found":
        return "Resume uploaded, but text could not be extracted. Please upload a clearer PDF."
    if category == "complex_pdf":
        return "Resume uploaded, but the PDF exceeds processing limits. Please upload a simpler PDF."
    if category == "processing_timeout":
        return "Resume uploaded, but processing took too long. Please upload a smaller or simpler PDF."
    if category == "corrupt_pdf":
        return "Resume uploaded, but the PDF could not be read. Please upload a valid PDF."
    return "Resume uploaded, but text could not be extracted. Please upload a clearer PDF."


def process_resume_pdf(pdf_path: Path) -> ProcessingResult:
    started_at = time.monotonic()
    try:
        document = pymupdf.open(pdf_path)
    except Exception:
        return ProcessingResult("failed", None, "corrupt_pdf", _message_for_failure("corrupt_pdf"))

    with document:
        if document.page_count == 0:
            return ProcessingResult("no_text", None, "no_text_found", _message_for_failure("no_text_found"))
        if document.page_count > MAX_PDF_PAGES:
            return ProcessingResult("failed", None, "complex_pdf", _message_for_failure("complex_pdf"))

        page_texts: list[str] = []
        image_pages: list[int] = []
        for page_number, page in enumerate(document):
            if time.monotonic() - started_at > MAX_PROCESSING_SECONDS:
                return ProcessingResult(
                    "failed", None, "processing_timeout", _message_for_failure("processing_timeout")
                )
            try:
                page_texts.append(extract_page_text(page)[:MAX_EXTRACTED_TEXT_CHARS])
                if page.get_images(full=True):
                    image_pages.append(page_number)
            except Exception:
                return ProcessingResult(
                    "failed", None, "corrupt_pdf", _message_for_failure("corrupt_pdf")
                )

        base_text = "\n\n".join(text.strip() for text in page_texts if text.strip())
        base_was_truncated = len(base_text) > MAX_EXTRACTED_TEXT_CHARS
        base_text = base_text[:MAX_EXTRACTED_TEXT_CHARS]
        usable_base_text = has_usable_text(base_text)

        ocr_pages = [
            page_number
            for page_number in image_pages
            if not has_usable_text(page_texts[page_number])
        ]
        if not usable_base_text and not ocr_pages:
            return ProcessingResult("no_text", None, "no_text_found", _message_for_failure("no_text_found"))
        if not ocr_pages:
            return ProcessingResult("processed", base_text, None, "Resume processed successfully.")

        try:
            language, _ = configure_tesseract()
        except RuntimeError as exc:
            category = str(exc) or "ocr_engine_unavailable"
            if usable_base_text:
                return ProcessingResult(
                    "partial",
                    base_text,
                    category,
                    "Resume partially processed. Some scanned pages could not be read because OCR is unavailable.",
                )
            return ProcessingResult("failed", None, category, _message_for_failure(category))

        page_texts = [text.strip() for text in page_texts]
        failed_pages = 0
        error_category = None
        for page_number in ocr_pages:
            remaining_seconds = MAX_PROCESSING_SECONDS - (time.monotonic() - started_at)
            if remaining_seconds <= 0:
                failed_pages += len(ocr_pages) - ocr_pages.index(page_number)
                error_category = "processing_timeout"
                break
            timeout = max(1, min(OCR_PAGE_TIMEOUT_SECONDS, int(remaining_seconds)))
            try:
                recognized_text = recognize_page_text(
                    document[page_number],
                    language,
                    timeout,
                ).strip()
                if has_usable_text(recognized_text):
                    page_texts[page_number] = "\n".join(
                        part for part in (page_texts[page_number], recognized_text) if part
                    )
                else:
                    failed_pages += 1
                    error_category = error_category or "no_text_found"
            except pytesseract.TesseractNotFoundError:
                failed_pages += 1
                error_category = "ocr_engine_unavailable"
            except RuntimeError as exc:
                failed_pages += 1
                known_categories = {
                    "page_dimensions_invalid",
                    "page_resolution_limit",
                    "processing_timeout",
                }
                error_category = str(exc) if str(exc) in known_categories else "ocr_failed"
            except pytesseract.TesseractError:
                failed_pages += 1
                error_category = "ocr_failed"

        combined_text = "\n\n".join(part for part in page_texts if part)
        text_was_truncated = base_was_truncated or len(combined_text) > MAX_EXTRACTED_TEXT_CHARS
        combined_text = combined_text[:MAX_EXTRACTED_TEXT_CHARS]
        if not has_usable_text(combined_text):
            category = error_category or "no_text_found"
            return ProcessingResult("failed", None, category, _message_for_failure(category))
        if failed_pages:
            return ProcessingResult(
                "partial",
                combined_text,
                error_category or "ocr_failed",
                "Resume partially processed. Some pages could not be read.",
            )

        message = "Resume processed successfully."
        if text_was_truncated:
            message += " Text was limited for safe processing."
        return ProcessingResult("processed", combined_text, None, message)