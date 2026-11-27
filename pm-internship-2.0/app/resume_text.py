from pathlib import Path

import pymupdf

MAX_EXTRACTED_TEXT_CHARS = 80_000


def extract_page_text(page: pymupdf.Page) -> str:
    return page.get_text("text")


def extract_text_from_pdf(
    pdf_path: Path,
    max_characters: int = MAX_EXTRACTED_TEXT_CHARS,
) -> tuple[str, bool]:
    text_parts = []
    total_characters = 0

    with pymupdf.open(pdf_path) as document:
        for page in document:
            page_text = extract_page_text(page)
            if not page_text:
                continue

            separator = "\n\n" if text_parts else ""
            available_characters = max_characters - total_characters - len(separator)
            if len(page_text) > available_characters:
                if available_characters > 0:
                    text_parts.append(separator + page_text[:available_characters])
                return "".join(text_parts), True

            text_parts.append(separator + page_text)
            total_characters += len(separator) + len(page_text)

    return "".join(text_parts), False