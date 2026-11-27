import io
import os
import re
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import pymupdf
from PIL import Image
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

os.environ.setdefault("SESSION_SECRET", "test-session-secret-value-long-enough-for-tests")

from app.main import create_app
from app.models import Resume, Student
from app.security import hash_password, verify_password


class StudentAuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.upload_directory = tempfile.TemporaryDirectory()
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        self.client_context = TestClient(
            create_app(
                self.engine,
                "test-session-secret-value-long-enough-for-tests",
                upload_dir=Path(self.upload_directory.name),
                resume_max_size_bytes=256 * 1024,
            )
        )
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        self.engine.dispose()
        self.upload_directory.cleanup()

    def csrf_token(self, path: str) -> str:
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        match = re.search(r'name="csrf_token" value="([^"]+)"', response.text)
        self.assertIsNotNone(match)
        return match.group(1)

    def register_student(self, email="student@example.com"):
        return self.client.post(
            "/register",
            data={
                "csrf_token": self.csrf_token("/register"),
                "full_name": "Taylor Student",
                "email": email,
                "password": "correct horse battery",
                "password_confirmation": "correct horse battery",
            },
            follow_redirects=False,
        )

    def upload_pdf(self, filename="student-resume.pdf", content=b"%PDF-1.7\nDemo PDF"):
        return self.client.post(
            "/resume/upload",
            data={"csrf_token": self.csrf_token("/dashboard")},
            files={"resume_file": (filename, content, "application/pdf")},
            follow_redirects=False,
        )

    def create_pdf(self, text: str | None = None) -> bytes:
        document = pymupdf.open()
        page = document.new_page()
        if text:
            page.insert_textbox(pymupdf.Rect(50, 50, 500, 700), text)
        pdf_content = document.tobytes()
        document.close()
        return pdf_content

    def create_image_pdf(self) -> bytes:
        document = pymupdf.open()
        page = document.new_page()
        image_buffer = io.BytesIO()
        Image.new("RGB", (400, 160), "white").save(image_buffer, format="PNG")
        page.insert_image(pymupdf.Rect(50, 50, 450, 210), stream=image_buffer.getvalue())
        pdf_content = document.tobytes()
        document.close()
        return pdf_content

    def upload_real_pdf(
        self,
        email="student@example.com",
        text="Sample student resume text with useful experience.",
    ):
        self.register_student(email)
        response = self.upload_pdf(content=self.create_pdf(text))
        self.assertEqual(response.status_code, 303)
        with Session(self.engine) as db:
            return db.scalar(select(Resume)).id

    def test_registration_normalizes_email_and_hashes_password(self):
        response = self.register_student("  Taylor.Student@Example.COM  ")

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/dashboard")
        with Session(self.engine) as db:
            student = db.scalar(select(Student))
            self.assertIsNotNone(student)
            self.assertEqual(student.email, "taylor.student@example.com")
            self.assertNotEqual(student.password_hash, "correct horse battery")
            self.assertTrue(verify_password("correct horse battery", student.password_hash))

    def test_registration_rejects_missing_name_and_password_mismatch(self):
        invalid_forms = [
            {
                "full_name": "",
                "email": "student@example.com",
                "password": "correct horse battery",
                "password_confirmation": "correct horse battery",
            },
            {
                "full_name": "Taylor Student",
                "email": "student@example.com",
                "password": "correct horse battery",
                "password_confirmation": "different password",
            },
        ]

        for form_values in invalid_forms:
            with self.subTest(form_values=form_values):
                response = self.client.post(
                    "/register",
                    data={**form_values, "csrf_token": self.csrf_token("/register")},
                )
                self.assertEqual(response.status_code, 400)
        with Session(self.engine) as db:
            self.assertIsNone(db.scalar(select(Student)))

    def test_session_cookie_is_http_only_and_same_site_lax(self):
        response = self.client.get("/login")
        cookie_header = response.headers["set-cookie"].lower()

        self.assertIn("httponly", cookie_header)
        self.assertIn("samesite=lax", cookie_header)
        self.assertNotIn("; secure", cookie_header)

    def test_duplicate_email_is_rejected_case_insensitively(self):
        self.register_student()
        response = self.client.post(
            "/register",
            data={
                "csrf_token": self.csrf_token("/register"),
                "full_name": "Another Student",
                "email": "STUDENT@example.com",
                "password": "another secure password",
                "password_confirmation": "another secure password",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("already exists", response.text)
        with Session(self.engine) as db:
            self.assertEqual(len(db.scalars(select(Student)).all()), 1)

    def test_login_success_and_failure(self):
        with Session(self.engine) as db:
            db.add(
                Student(
                    full_name="Taylor Student",
                    email="student@example.com",
                    password_hash=hash_password("correct horse battery"),
                )
            )
            db.commit()

        failed = self.client.post(
            "/login",
            data={
                "csrf_token": self.csrf_token("/login"),
                "email": "student@example.com",
                "password": "incorrect password",
            },
        )
        self.assertEqual(failed.status_code, 400)
        self.assertIn("Email or password is incorrect", failed.text)

        successful = self.client.post(
            "/login",
            data={
                "csrf_token": self.csrf_token("/login"),
                "email": "STUDENT@example.com",
                "password": "correct horse battery",
            },
            follow_redirects=False,
        )
        self.assertEqual(successful.status_code, 303)
        self.assertEqual(successful.headers["location"], "/dashboard")
        self.assertEqual(self.client.get("/dashboard").status_code, 200)

    def test_protected_pages_redirect_unauthenticated_student(self):
        for path in ("/dashboard", "/profile/edit"):
            with self.subTest(path=path):
                response = self.client.get(path, follow_redirects=False)
                self.assertEqual(response.status_code, 303)
                self.assertEqual(response.headers["location"], "/login")

    def test_profile_can_be_updated_and_is_shown_on_dashboard(self):
        self.register_student()
        response = self.client.post(
            "/profile/edit",
            data={
                "csrf_token": self.csrf_token("/profile/edit"),
                "full_name": "Taylor Updated",
                "education_qualification": "BSc Environmental Science",
                "graduation_year": str(datetime.now().year + 1),
                "skills": "Research, writing, data analysis",
                "career_interests": "Climate policy",
                "preferred_location": "Pune, India",
            },
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/dashboard")
        dashboard = self.client.get("/dashboard")
        self.assertIn("Taylor Updated", dashboard.text)
        self.assertIn("BSc Environmental Science", dashboard.text)
        self.assertIn("Climate policy", dashboard.text)
        with Session(self.engine) as db:
            student = db.scalar(select(Student))
            self.assertEqual(student.preferred_location, "Pune, India")

    def test_logout_clears_session_and_protects_dashboard(self):
        self.register_student()
        rejected = self.client.post("/logout", data={}, follow_redirects=False)
        self.assertEqual(rejected.status_code, 303)
        self.assertEqual(self.client.get("/dashboard").status_code, 200)

        response = self.client.post(
            "/logout",
            data={"csrf_token": self.csrf_token("/dashboard")},
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/login")
        protected = self.client.get("/dashboard", follow_redirects=False)
        self.assertEqual(protected.status_code, 303)
        self.assertEqual(protected.headers["location"], "/login")

    def test_malformed_graduation_year_is_rejected_without_server_error(self):
        self.register_student()
        response = self.client.post(
            "/profile/edit",
            data={
                "csrf_token": self.csrf_token("/profile/edit"),
                "full_name": "Taylor Student",
                "education_qualification": "BSc Environmental Science",
                "graduation_year": "²⁰²⁴",
                "skills": "Research",
                "career_interests": "Climate policy",
                "preferred_location": "Pune, India",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("four-digit year", response.text)

    def test_state_changing_request_requires_csrf_token(self):
        response = self.client.post(
            "/register",
            data={
                "full_name": "Taylor Student",
                "email": "student@example.com",
                "password": "correct horse battery",
                "password_confirmation": "correct horse battery",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("form session expired", response.text)
        with Session(self.engine) as db:
            self.assertIsNone(db.scalar(select(Student)))

    def test_valid_pdf_upload_is_randomly_named_and_associated_with_student(self):
        self.register_student()
        pdf_content = self.create_pdf("A small demo resume file")
        response = self.upload_pdf("taylor-resume.pdf", pdf_content)

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/dashboard")
        with Session(self.engine) as db:
            student = db.scalar(select(Student))
            resume = db.scalar(select(Resume))
            self.assertEqual(resume.student_id, student.id)
            self.assertEqual(resume.original_filename, "taylor-resume.pdf")
            self.assertEqual(resume.content_type, "application/pdf")
            self.assertEqual(resume.size_bytes, len(pdf_content))
            self.assertRegex(resume.stored_filename, r"^[a-f0-9]{48}\.pdf$")
            self.assertNotEqual(resume.stored_filename, "taylor-resume.pdf")
            self.assertEqual(resume.extraction_status, "processed")
            self.assertIn("A small demo resume file", resume.extracted_text)

        stored_path = Path(self.upload_directory.name) / resume.stored_filename
        self.assertEqual(stored_path.read_bytes(), pdf_content)
        dashboard = self.client.get("/dashboard")
        self.assertIn("Resume processed successfully", dashboard.text)
        self.assertNotIn("A small demo resume file", dashboard.text)
        self.assertIn("Download PDF", dashboard.text)

    def test_rejects_wrong_extension_content_type_and_pdf_signature(self):
        self.register_student()
        cases = [
            ("resume.txt", b"%PDF-1.7\ncontent", "application/pdf", "extension"),
            ("resume.pdf", b"%PDF-1.7\ncontent", "text/plain", "content type"),
            ("resume.pdf", b"not a PDF document", "application/pdf", "signature"),
        ]

        for filename, content, content_type, message in cases:
            with self.subTest(message=message):
                response = self.client.post(
                    "/resume/upload",
                    data={"csrf_token": self.csrf_token("/dashboard")},
                    files={"resume_file": (filename, content, content_type)},
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn(message, response.text)

        with Session(self.engine) as db:
            self.assertIsNone(db.scalar(select(Resume)))
        self.assertEqual(list(Path(self.upload_directory.name).iterdir()), [])

    def test_rejects_file_larger_than_configured_limit(self):
        self.register_student()
        response = self.upload_pdf(content=b"%PDF-1.7\n" + b"x" * (300 * 1024))

        self.assertEqual(response.status_code, 413)
        self.assertIn("no larger than", response.text)
        with Session(self.engine) as db:
            self.assertIsNone(db.scalar(select(Resume)))
        self.assertEqual(list(Path(self.upload_directory.name).iterdir()), [])

    def test_rejects_request_over_limit_before_multipart_parsing(self):
        self.register_student()
        response = self.upload_pdf(content=b"%PDF-1.7\n" + b"x" * (400 * 1024))

        self.assertEqual(response.status_code, 413)
        self.assertIn("request exceeds the configured size limit", response.text)
        with Session(self.engine) as db:
            self.assertIsNone(db.scalar(select(Resume)))
        self.assertEqual(list(Path(self.upload_directory.name).iterdir()), [])

    def test_unauthenticated_upload_is_redirected_to_login(self):
        response = self.client.post(
            "/resume/upload",
            files={"resume_file": ("resume.pdf", b"%PDF-1.7\ncontent", "application/pdf")},
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/login")
        with Session(self.engine) as db:
            self.assertIsNone(db.scalar(select(Resume)))

    def test_resume_download_is_restricted_to_owning_student(self):
        self.register_student("first@example.com")
        uploaded = self.upload_pdf()
        self.assertEqual(uploaded.status_code, 303)
        with Session(self.engine) as db:
            resume = db.scalar(select(Resume))
            resume_id = resume.id
            stored_filename = resume.stored_filename

        own_download = self.client.get(f"/resume/{resume_id}/download")
        self.assertEqual(own_download.status_code, 200)
        self.assertEqual(own_download.content, b"%PDF-1.7\nDemo PDF")

        logout = self.client.post(
            "/logout",
            data={"csrf_token": self.csrf_token("/dashboard")},
            follow_redirects=False,
        )
        self.assertEqual(logout.status_code, 303)
        self.register_student("second@example.com")

        foreign_download = self.client.get(f"/resume/{resume_id}/download")
        self.assertEqual(foreign_download.status_code, 404)
        public_file = self.client.get(f"/static/{stored_filename}")
        self.assertEqual(public_file.status_code, 404)

    def test_upload_automatically_extracts_and_persists_escaped_text(self):
        resume_id = self.upload_real_pdf(
            text="Education: Environmental Science. <script>alert('no')</script>"
        )

        response = self.client.get("/dashboard")

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Education: Environmental Science", response.text)
        self.assertNotIn("&lt;script&gt;", response.text)
        self.assertNotIn("<script>alert('no')</script>", response.text)
        self.assertNotIn("Extract resume text", response.text)
        with Session(self.engine) as db:
            student = db.scalar(select(Student))
            resume = db.get(Resume, resume_id)
            self.assertIsNone(student.skills)
            self.assertEqual(resume.extraction_status, "processed")
            self.assertIn("Education: Environmental Science", resume.extracted_text)

        status_response = self.client.get("/resume/status")
        self.assertEqual(status_response.status_code, 200)
        self.assertNotIn("Education: Environmental Science", status_response.text)
        self.assertNotIn("extracted_text", status_response.text)
        self.assertEqual(status_response.json()["resumes"][0]["status"], "processed")

    def test_empty_pdf_status_is_internal_and_does_not_expose_processing_details(self):
        resume_id = self.upload_real_pdf(text=None)

        response = self.client.get("/dashboard")

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("No selectable text was found", response.text)
        self.assertNotIn("OCR is not available", response.text)
        with Session(self.engine) as db:
            resume = db.get(Resume, resume_id)
            self.assertEqual(resume.extraction_status, "no_text")
            self.assertIsNone(resume.extracted_text)

    def test_image_only_upload_with_missing_ocr_engine_shows_safe_status(self):
        self.register_student()
        with patch(
            "app.resume_processing.configure_tesseract",
            side_effect=RuntimeError("ocr_engine_unavailable"),
        ):
            response = self.upload_pdf(content=self.create_image_pdf())

        self.assertEqual(response.status_code, 303)
        dashboard = self.client.get("/dashboard")
        self.assertIn("OCR is unavailable", dashboard.text)
        self.assertNotIn("OCR output", dashboard.text)
        with Session(self.engine) as db:
            resume = db.scalar(select(Resume))
            self.assertEqual(resume.extraction_status, "failed")
            self.assertEqual(resume.processing_error, "ocr_engine_unavailable")
            self.assertIsNone(resume.extracted_text)

    def test_successful_ocr_output_is_internal_and_never_rendered(self):
        self.register_student()
        ocr_output = "PRIVATE OCR output with education and employment history."
        with (
            patch("app.resume_processing.configure_tesseract", return_value=("eng", {"eng"})),
            patch("app.resume_processing.recognize_page_text", return_value=ocr_output),
        ):
            upload_response = self.upload_pdf(content=self.create_image_pdf())

        self.assertEqual(upload_response.status_code, 303)
        dashboard = self.client.get("/dashboard")
        status_response = self.client.get("/resume/status")
        self.assertNotIn(ocr_output, dashboard.text)
        self.assertNotIn(ocr_output, status_response.text)
        with Session(self.engine) as db:
            resume = db.scalar(select(Resume))
            self.assertEqual(resume.extraction_status, "processed")
            self.assertIn(ocr_output, resume.extracted_text)

    def test_structured_result_is_persisted_but_not_returned_to_student(self):
        self.register_student()
        private_skill = "Data Visualization"
        resume_text = (
            "Skills:\nData Visualization, Python\n\n"
            "Education:\nInstitution: Example Technical College\n"
            "Qualification: Diploma\nGraduation Year: 2022"
        )
        response = self.upload_pdf(content=self.create_pdf(resume_text))

        self.assertEqual(response.status_code, 303)
        dashboard = self.client.get("/dashboard")
        status = self.client.get("/resume/status")
        self.assertNotIn(private_skill, dashboard.text)
        self.assertNotIn(private_skill, status.text)
        self.assertNotIn("structured_data", status.text)
        with Session(self.engine) as db:
            resume = db.scalar(select(Resume))
            self.assertEqual(resume.structured_status, "processed")
            self.assertIn(private_skill, [item["name"] for item in resume.structured_data["skills"]])
            self.assertIn(private_skill, resume.structured_data["skills"][0]["evidence_excerpt"])

    def test_corrupt_pdf_is_kept_and_reports_extraction_failure(self):
        self.register_student()
        corrupt_content = b"%PDF-1.7\ncorrupt stored document"
        upload_response = self.upload_pdf(content=corrupt_content)
        self.assertEqual(upload_response.status_code, 303)
        with Session(self.engine) as db:
            resume = db.scalar(select(Resume))
            resume_id = resume.id
            stored_path = Path(self.upload_directory.name) / resume.stored_filename

        response = self.client.get("/dashboard")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Resume uploaded, but the PDF could not be read", response.text)
        self.assertNotIn("corrupt stored document", response.text)
        self.assertTrue(stored_path.is_file())
        downloaded = self.client.get(f"/resume/{resume_id}/download")
        self.assertEqual(downloaded.status_code, 200)
        self.assertEqual(downloaded.content, corrupt_content)
        with Session(self.engine) as db:
            resume = db.get(Resume, resume_id)
            self.assertEqual(resume.extraction_status, "failed")
            self.assertEqual(resume.processing_error, "corrupt_pdf")
            self.assertIsNone(resume.extracted_text)

    def test_unauthenticated_student_cannot_upload_or_view_extracted_text(self):
        response = self.client.post(
            "/resume/upload",
            files={"resume_file": ("resume.pdf", self.create_pdf("Private text"), "application/pdf")},
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/login")
        dashboard = self.client.get("/dashboard", follow_redirects=False)
        self.assertEqual(dashboard.status_code, 303)
        self.assertEqual(dashboard.headers["location"], "/login")

    def test_student_dashboard_does_not_show_another_students_extracted_text(self):
        resume_id = self.upload_real_pdf("first@example.com")
        with Session(self.engine) as db:
            resume = db.get(Resume, resume_id)
            stored_text = resume.extracted_text
        self.assertIn("Sample student resume text", stored_text)

        self.client.post(
            "/logout",
            data={"csrf_token": self.csrf_token("/dashboard")},
            follow_redirects=False,
        )
        self.register_student("second@example.com")

        response = self.client.get("/dashboard")

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Sample student resume text", response.text)
        self.assertNotIn("first@example.com", response.text)

    def test_new_upload_keeps_its_result_separate_from_previous_resume(self):
        first_resume_id = self.upload_real_pdf(text="First resume with unique former work history.")
        second_pdf = self.create_pdf("Second resume with distinct current education details.")
        second_response = self.upload_pdf("replacement.pdf", second_pdf)
        self.assertEqual(second_response.status_code, 303)

        with Session(self.engine) as db:
            student_id = db.get(Resume, first_resume_id).student_id
            resumes = db.scalars(
                select(Resume).where(Resume.student_id == student_id).order_by(Resume.uploaded_at)
            ).all()
            self.assertEqual(len(resumes), 2)
            first_resume = db.get(Resume, first_resume_id)
            second_resume = next(resume for resume in resumes if resume.id != first_resume_id)
            self.assertIn("former work history", first_resume.extracted_text)
            self.assertIn("current education details", second_resume.extracted_text)
            self.assertNotIn("former work history", second_resume.extracted_text)

        dashboard = self.client.get("/dashboard")
        self.assertNotIn("former work history", dashboard.text)
        self.assertNotIn("current education details", dashboard.text)
        statuses = self.client.get("/resume/status").json()["resumes"]
        self.assertEqual({item["status"] for item in statuses}, {"processed"})

    def test_upload_and_download_flow_remains_available(self):
        self.register_student()
        pdf_content = self.create_pdf("Existing download flow")
        response = self.upload_pdf(content=pdf_content)
        self.assertEqual(response.status_code, 303)

        with Session(self.engine) as db:
            resume = db.scalar(select(Resume))
            resume_id = resume.id
            self.assertEqual(resume.extraction_status, "no_text")
            self.assertIsNone(resume.extracted_text)
        downloaded = self.client.get(f"/resume/{resume_id}/download")

        self.assertEqual(downloaded.status_code, 200)
        self.assertEqual(downloaded.content, pdf_content)


if __name__ == "__main__":
    unittest.main()