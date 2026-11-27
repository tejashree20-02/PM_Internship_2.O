import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import Resume, Student
from app.resume_jobs import process_resume_record, recover_pending_resume_jobs


class ResumeJobTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.upload_directory = Path(self.temporary_directory.name)
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.database_sessions = sessionmaker(bind=self.engine, expire_on_commit=False)
        with self.database_sessions() as db:
            student = Student(
                full_name="Test Student",
                email="job-test@example.com",
                password_hash="not-used-in-this-test",
            )
            db.add(student)
            db.commit()
            db.refresh(student)
            self.student_id = student.id

    def tearDown(self):
        self.engine.dispose()
        self.temporary_directory.cleanup()

    def create_pdf(self, filename: str, text: str | None = "Education and experience with useful skills.") -> Path:
        document = pymupdf.open()
        page = document.new_page()
        if text:
            page.insert_textbox(pymupdf.Rect(50, 50, 500, 700), text)
        path = self.upload_directory / filename
        document.save(path)
        document.close()
        return path

    def add_resume(self, stored_filename: str) -> int:
        with self.database_sessions() as db:
            resume = Resume(
                student_id=self.student_id,
                stored_filename=stored_filename,
                original_filename="private.pdf",
                content_type="application/pdf",
                size_bytes=(self.upload_directory / stored_filename).stat().st_size,
                extraction_status="queued",
            )
            db.add(resume)
            db.commit()
            return resume.id

    def test_job_persists_extraction_and_is_not_run_twice(self):
        path = self.create_pdf(
            "random-name.pdf",
            "Skills:\nPython, SQL\nEducation:\nInstitution: Example College\nQualification: BSc\n"
            "Graduation Year: 2024",
        )
        resume_id = self.add_resume(path.name)

        process_resume_record(self.database_sessions, self.upload_directory, 1024 * 1024, resume_id, self.student_id)
        process_resume_record(self.database_sessions, self.upload_directory, 1024 * 1024, resume_id, self.student_id)

        with Session(self.engine) as db:
            resume = db.get(Resume, resume_id)
            self.assertEqual(resume.extraction_status, "processed")
            self.assertIn("Qualification: BSc", resume.extracted_text)
            self.assertIsNone(resume.processing_error)
            self.assertEqual(resume.structured_status, "processed")
            self.assertEqual(resume.structured_schema_version, 1)
            self.assertEqual(resume.structured_data["skills"][0]["name"], "Python")
            self.assertEqual(resume.structured_data["education"][0]["graduation_year"], 2024)
            self.assertIsNotNone(resume.structured_at)

    def test_structured_parser_failure_preserves_pdf_extraction_and_resume(self):
        path = self.create_pdf(
            "structured-parser-failure.pdf",
            "Skills:\nPython, SQL\nEducation:\nInstitution: Example College",
        )
        resume_id = self.add_resume(path.name)
        expected_extracted_text = (
            "Skills:\nPython, SQL\nEducation:\nInstitution: Example College"
        )

        with patch(
            "app.resume_jobs.extract_structured_resume",
            side_effect=ValueError("mock structured parser failure"),
        ):
            process_resume_record(
                self.database_sessions,
                self.upload_directory,
                1024 * 1024,
                resume_id,
                self.student_id,
            )

        with Session(self.engine) as db:
            resume = db.get(Resume, resume_id)
            self.assertIsNotNone(resume)
            self.assertEqual(resume.student_id, self.student_id)
            self.assertEqual(resume.extraction_status, "processed")
            self.assertEqual(resume.extracted_text, expected_extracted_text)
            self.assertIsNone(resume.processing_error)
            self.assertEqual(resume.structured_status, "failed")
            self.assertIsNone(resume.structured_data)
            self.assertEqual(
                resume.structured_error_category,
                "structured_parser_error",
            )
            self.assertEqual(resume.structured_schema_version, 1)
            self.assertIsNotNone(resume.structured_at)

    def test_resume_cannot_be_processed_by_a_different_student(self):
        path = self.create_pdf(
            "first-student-resume.pdf",
            "Skills:\nPrivate Python skill\nEducation:\nInstitution: First College",
        )
        resume_id = self.add_resume(path.name)
        with self.database_sessions() as db:
            second_student = Student(
                full_name="Second Student",
                email="second-job-test@example.com",
                password_hash="not-used-in-this-test",
            )
            db.add(second_student)
            db.commit()
            second_student_id = second_student.id
            resume = db.get(Resume, resume_id)
            original_state = {
                "student_id": resume.student_id,
                "stored_filename": resume.stored_filename,
                "extraction_status": resume.extraction_status,
                "extracted_text": resume.extracted_text,
                "structured_data": resume.structured_data,
                "structured_status": resume.structured_status,
                "structured_error_category": resume.structured_error_category,
            }

        with patch("app.resume_jobs.process_resume_pdf") as process_pdf:
            process_resume_record(
                self.database_sessions,
                self.upload_directory,
                1024 * 1024,
                resume_id,
                second_student_id,
            )
        process_pdf.assert_not_called()

        with Session(self.engine) as db:
            resume = db.get(Resume, resume_id)
            self.assertIsNotNone(resume)
            self.assertEqual(
                {
                    "student_id": resume.student_id,
                    "stored_filename": resume.stored_filename,
                    "extraction_status": resume.extraction_status,
                    "extracted_text": resume.extracted_text,
                    "structured_data": resume.structured_data,
                    "structured_status": resume.structured_status,
                    "structured_error_category": resume.structured_error_category,
                },
                original_state,
            )

    def test_recovery_requeues_interrupted_processing_job(self):
        path = self.create_pdf("interrupted.pdf")
        resume_id = self.add_resume(path.name)
        with self.database_sessions() as db:
            resume = db.get(Resume, resume_id)
            resume.extraction_status = "processing"
            db.commit()

        recover_pending_resume_jobs(self.database_sessions, self.upload_directory, 1024 * 1024)

        with Session(self.engine) as db:
            resume = db.get(Resume, resume_id)
            self.assertEqual(resume.extraction_status, "processed")
            self.assertIn("Education and experience", resume.extracted_text)
            self.assertEqual(resume.structured_status, "empty")

    def test_recovery_structures_existing_extracted_resume(self):
        path = self.create_pdf("existing-extracted.pdf")
        resume_id = self.add_resume(path.name)
        with self.database_sessions() as db:
            resume = db.get(Resume, resume_id)
            resume.extraction_status = "processed"
            resume.extracted_text = "Skills:\nPython, SQL"
            resume.structured_status = "pending"
            db.commit()

        recover_pending_resume_jobs(self.database_sessions, self.upload_directory, 1024 * 1024)

        with Session(self.engine) as db:
            resume = db.get(Resume, resume_id)
            self.assertEqual(resume.extraction_status, "processed")
            self.assertEqual(resume.structured_status, "processed")
            self.assertEqual(resume.structured_data["skills"][0]["name"], "Python")

    def test_missing_private_file_records_failure_without_text(self):
        resume = Resume(
            student_id=self.student_id,
            stored_filename="missing-random-name.pdf",
            original_filename="private.pdf",
            content_type="application/pdf",
            size_bytes=10,
            extraction_status="queued",
        )
        with self.database_sessions() as db:
            db.add(resume)
            db.commit()
            resume_id = resume.id

        process_resume_record(self.database_sessions, self.upload_directory, 1024, resume_id, self.student_id)

        with Session(self.engine) as db:
            saved_resume = db.get(Resume, resume_id)
            self.assertEqual(saved_resume.extraction_status, "failed")
            self.assertEqual(saved_resume.processing_error, "missing_file")
            self.assertIsNone(saved_resume.extracted_text)


if __name__ == "__main__":
    unittest.main()