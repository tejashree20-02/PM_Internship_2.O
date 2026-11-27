import unittest

from sqlalchemy import create_engine, inspect, text

from app.database import ensure_resume_extraction_schema


class ResumeSchemaMigrationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        with self.engine.begin() as connection:
            connection.exec_driver_sql(
                """
                CREATE TABLE resumes (
                    id INTEGER PRIMARY KEY,
                    student_id INTEGER NOT NULL,
                    stored_filename VARCHAR(80) NOT NULL,
                    original_filename VARCHAR(255) NOT NULL,
                    content_type VARCHAR(100) NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    uploaded_at DATETIME NOT NULL
                )
                """
            )
            connection.exec_driver_sql(
                """
                INSERT INTO resumes
                    (id, student_id, stored_filename, original_filename,
                     content_type, size_bytes, uploaded_at)
                VALUES (1, 42, 'server-name.pdf', 'resume.pdf',
                        'application/pdf', 123, '2026-10-24 00:00:00')
                """
            )

    def tearDown(self):
        self.engine.dispose()

    def test_adds_extraction_columns_without_changing_existing_resume_rows(self):
        ensure_resume_extraction_schema(self.engine)
        ensure_resume_extraction_schema(self.engine)

        columns = {column["name"] for column in inspect(self.engine).get_columns("resumes")}
        with self.engine.connect() as connection:
            resume = connection.execute(
                text(
                    "SELECT student_id, stored_filename, original_filename, "
                    "extracted_text, extraction_status, extraction_message, processing_error, "
                    "structured_data, structured_status, structured_error_category, "
                    "structured_schema_version, structured_at "
                    "FROM resumes WHERE id = 1"
                )
            ).one()

        self.assertTrue(
            {
                "extracted_text",
                "extraction_status",
                "extraction_message",
                "processing_error",
                "structured_data",
                "structured_status",
                "structured_error_category",
                "structured_schema_version",
                "structured_at",
            }.issubset(columns)
        )
        self.assertEqual(resume.student_id, 42)
        self.assertEqual(resume.stored_filename, "server-name.pdf")
        self.assertEqual(resume.original_filename, "resume.pdf")
        self.assertIsNone(resume.extracted_text)
        self.assertEqual(resume.extraction_status, "pending")
        self.assertIsNone(resume.extraction_message)
        self.assertIsNone(resume.processing_error)
        self.assertIsNone(resume.structured_data)
        self.assertEqual(resume.structured_status, "pending")
        self.assertIsNone(resume.structured_error_category)
        self.assertIsNone(resume.structured_schema_version)
        self.assertIsNone(resume.structured_at)


if __name__ == "__main__":
    unittest.main()
