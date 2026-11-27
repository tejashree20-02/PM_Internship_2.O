from pathlib import Path
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app.models import Resume
from app.resume_processing import process_resume_pdf
from app.resume_structured import STRUCTURED_SCHEMA_VERSION, extract_structured_resume


def process_resume_record(
    database_sessions: sessionmaker,
    upload_directory: Path,
    max_file_size_bytes: int,
    resume_id: int,
    student_id: int,
) -> None:
    with database_sessions() as db:
        claim = db.execute(
            update(Resume)
            .where(
                Resume.id == resume_id,
                Resume.student_id == student_id,
                Resume.extraction_status.in_(("queued", "pending")),
            )
            .values(
                extraction_status="processing",
                extraction_message="Resume uploaded and processing.",
                extracted_text=None,
                processing_error=None,
                structured_data=None,
                structured_status="pending",
                structured_error_category=None,
                structured_schema_version=None,
                structured_at=None,
            )
        )
        if claim.rowcount != 1:
            db.rollback()
            return
        db.commit()
        resume = db.get(Resume, resume_id)
        if resume is None:
            return
        stored_filename = resume.stored_filename
        content_type = resume.content_type

    root = upload_directory.resolve()
    stored_path = (root / stored_filename).resolve()
    if stored_path.parent != root or content_type != "application/pdf":
        status = "failed"
        extracted_text = None
        error_category = "invalid_stored_file"
        message = "Resume uploaded, but it could not be processed. Please upload a replacement PDF."
    elif not stored_path.is_file():
        status = "failed"
        extracted_text = None
        error_category = "missing_file"
        message = "Resume uploaded, but its file is unavailable. Please upload a replacement PDF."
    else:
        try:
            if stored_path.stat().st_size > max_file_size_bytes:
                raise RuntimeError("complex_pdf")
            result = process_resume_pdf(stored_path)
            status = result.status
            extracted_text = result.extracted_text
            error_category = result.error_category
            message = result.message
        except Exception:
            status = "failed"
            extracted_text = None
            error_category = "processing_error"
            message = "Resume uploaded, but processing failed. Please upload a replacement PDF."

    structured_data = None
    structured_status = "not_applicable"
    structured_error_category = None
    structured_schema_version = None
    structured_at = None
    if status in {"processed", "partial"} and extracted_text:
        structured_schema_version = STRUCTURED_SCHEMA_VERSION
        structured_at = datetime.now(timezone.utc)
        try:
            structured_result = extract_structured_resume(extracted_text)
            structured_data = structured_result.data
            structured_status = structured_result.status
            if status == "partial" and structured_status == "processed":
                structured_status = "partial"
            structured_error_category = structured_result.error_category
        except Exception:
            structured_status = "failed"
            structured_error_category = "structured_parser_error"

    with database_sessions() as db:
        try:
            db.execute(
                update(Resume)
                .where(
                    Resume.id == resume_id,
                    Resume.student_id == student_id,
                    Resume.extraction_status == "processing",
                )
                .values(
                    extraction_status=status,
                    extracted_text=extracted_text,
                    extraction_message=message,
                    processing_error=error_category,
                    structured_data=structured_data,
                    structured_status=structured_status,
                    structured_error_category=structured_error_category,
                    structured_schema_version=structured_schema_version,
                    structured_at=structured_at,
                )
            )
            db.commit()
        except SQLAlchemyError:
            db.rollback()


def recover_pending_resume_jobs(
    database_sessions: sessionmaker,
    upload_directory: Path,
    max_file_size_bytes: int,
) -> None:
    with database_sessions() as db:
        db.execute(
            update(Resume)
            .where(Resume.extraction_status == "processing")
            .values(extraction_status="queued")
        )
        db.execute(
            update(Resume)
            .where(Resume.structured_status == "processing")
            .values(structured_status="pending")
        )
        db.commit()
        pending_jobs = db.execute(
            select(Resume.id, Resume.student_id).where(
                Resume.extraction_status.in_(("queued", "pending"))
            )
        ).all()

    for resume_id, student_id in pending_jobs:
        process_resume_record(
            database_sessions,
            upload_directory,
            max_file_size_bytes,
            resume_id,
            student_id,
        )

    with database_sessions() as db:
        structured_jobs = db.execute(
            select(Resume.id, Resume.student_id).where(
                Resume.extraction_status.in_(("processed", "partial", "extracted")),
                Resume.extracted_text.is_not(None),
                Resume.structured_status.in_(("pending", "processing")),
            )
        ).all()

    for resume_id, student_id in structured_jobs:
        process_structured_resume_record(database_sessions, resume_id, student_id)


def process_structured_resume_record(
    database_sessions: sessionmaker,
    resume_id: int,
    student_id: int,
) -> None:
    with database_sessions() as db:
        claim = db.execute(
            update(Resume)
            .where(
                Resume.id == resume_id,
                Resume.student_id == student_id,
                Resume.extraction_status.in_(("processed", "partial", "extracted")),
                Resume.structured_status.in_(("pending", "processing")),
                Resume.extracted_text.is_not(None),
            )
            .values(
                structured_status="processing",
                structured_data=None,
                structured_error_category=None,
            )
        )
        if claim.rowcount != 1:
            db.rollback()
            return
        db.commit()
        resume = db.get(Resume, resume_id)
        if resume is None or resume.extracted_text is None:
            return
        source_text = resume.extracted_text
        extraction_status = resume.extraction_status

    try:
        structured_result = extract_structured_resume(source_text)
        status = structured_result.status
        if extraction_status == "partial" and status == "processed":
            status = "partial"
        structured_data = structured_result.data
        error_category = structured_result.error_category
    except Exception:
        status = "failed"
        structured_data = None
        error_category = "structured_parser_error"

    with database_sessions() as db:
        try:
            db.execute(
                update(Resume)
                .where(
                    Resume.id == resume_id,
                    Resume.student_id == student_id,
                    Resume.structured_status == "processing",
                )
                .values(
                    structured_data=structured_data,
                    structured_status=status,
                    structured_error_category=error_category,
                    structured_schema_version=STRUCTURED_SCHEMA_VERSION,
                    structured_at=datetime.now(timezone.utc),
                )
            )
            db.commit()
        except SQLAlchemyError:
            db.rollback()