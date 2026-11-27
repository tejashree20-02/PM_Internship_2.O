import csv
import tempfile
import unittest
from pathlib import Path

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.import_internships import CsvImportError, import_internships_csv
from app.models import Internship
from app.seed import seed_demo_internships


CSV_COLUMNS = [
    "title",
    "organization",
    "location",
    "sector",
    "description",
    "required_skills",
    "mandatory_requirements",
    "is_demo",
    "source_url",
    "verified_at",
]


def valid_row(title="Data Intern", organization="Example Organization", location="Remote"):
    return {
        "title": title,
        "organization": organization,
        "location": location,
        "sector": "Technology",
        "description": "A verified internship record supplied by the test fixture.",
        "required_skills": "Python, SQL",
        "mandatory_requirements": '{"qualification":"BSc","skills":["Python"]}',
        "is_demo": "false",
        "source_url": "https://example.org/careers/internship",
        "verified_at": "2026-10-15",
    }


class InternshipCsvImportTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.db = Session(self.engine)
        self.temp_dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()
        self.temp_dir.cleanup()

    def write_csv(self, rows, columns=CSV_COLUMNS):
        path = Path(self.temp_dir.name) / "internships.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        return path

    def count_internships(self):
        return self.db.scalar(select(func.count()).select_from(Internship))

    def test_imports_multiple_rows_and_persists_provenance_fields(self):
        rows = [
            valid_row("Data Intern", "First Organization"),
            valid_row("Research Intern", "Second Organization"),
        ]
        path = self.write_csv(rows)

        imported = import_internships_csv(path, self.db)

        records = self.db.scalars(select(Internship).order_by(Internship.id)).all()
        self.assertEqual(imported, 2)
        self.assertEqual(self.count_internships(), 2)
        self.assertFalse(records[0].is_demo)
        self.assertEqual(records[0].source_url, rows[0]["source_url"])
        self.assertEqual(records[0].verified_at.isoformat(), rows[0]["verified_at"])
        self.assertEqual(
            records[0].mandatory_requirements,
            {"qualification": "BSc", "skills": ["Python"]},
        )
        self.assertEqual(records[0].application_status, "uncertain")

    def test_imports_blank_required_skills_without_inventing_skills_or_requirements(self):
        row = valid_row()
        row["required_skills"] = "   "
        row["mandatory_requirements"] = ""
        path = self.write_csv([row])

        imported = import_internships_csv(path, self.db)

        record = self.db.scalar(select(Internship))
        self.assertEqual(imported, 1)
        self.assertEqual(record.required_skills, "")
        self.assertIsNone(record.mandatory_requirements)
        self.assertEqual(record.source_url, row["source_url"])
        self.assertEqual(record.verified_at.isoformat(), row["verified_at"])
        self.assertEqual(record.application_status, "uncertain")

    def test_imports_empty_mandatory_requirements_object(self):
        row = valid_row()
        row["mandatory_requirements"] = "{}"
        path = self.write_csv([row])

        imported = import_internships_csv(path, self.db)

        record = self.db.scalar(select(Internship))
        self.assertEqual(imported, 1)
        self.assertEqual(record.mandatory_requirements, {})

    def test_existing_demo_records_are_preserved_and_duplicate_is_rejected(self):
        seed_demo_internships(self.db)
        existing_count = self.count_internships()
        path = self.write_csv([
            valid_row(
                title="Policy Research Intern",
                organization="Civic Futures Lab (Demo)",
                location="New Delhi, India",
            )
        ])

        with self.assertRaisesRegex(CsvImportError, "row 2: duplicates existing internship id"):
            import_internships_csv(path, self.db)

        self.assertEqual(self.count_internships(), existing_count)
        self.assertTrue(
            all(
                record.is_demo
                for record in self.db.scalars(select(Internship)).all()
            )
        )

    def test_missing_and_unexpected_headers_are_rejected(self):
        row = valid_row()
        path = self.write_csv([row], columns=CSV_COLUMNS[:-1])

        with self.assertRaisesRegex(CsvImportError, "missing required columns: verified_at"):
            import_internships_csv(path, self.db)
        self.assertEqual(self.count_internships(), 0)

        path = self.write_csv([row], columns=CSV_COLUMNS + ["unexpected"])
        with self.assertRaisesRegex(CsvImportError, "unexpected columns: unexpected"):
            import_internships_csv(path, self.db)
        self.assertEqual(self.count_internships(), 0)

    def test_duplicate_headers_and_extra_row_columns_are_rejected(self):
        path = self.write_csv([valid_row()], columns=CSV_COLUMNS + ["title"])
        with self.assertRaisesRegex(CsvImportError, "duplicate column names"):
            import_internships_csv(path, self.db)

        path = self.write_csv([valid_row()])
        contents = path.read_text(encoding="utf-8-sig")
        path.write_text(contents.rstrip("\r\n") + ",extra\n", encoding="utf-8")
        with self.assertRaisesRegex(CsvImportError, "row 2: row contains extra columns"):
            import_internships_csv(path, self.db)
        self.assertEqual(self.count_internships(), 0)

    def test_invalid_required_fields_are_reported_with_row_numbers(self):
        invalid = valid_row()
        invalid["title"] = ""
        invalid["organization"] = "x" * 151
        path = self.write_csv([valid_row(), invalid])

        with self.assertRaises(CsvImportError) as context:
            import_internships_csv(path, self.db)

        self.assertIn("row 3: title must not be blank", str(context.exception))
        self.assertIn("row 3: organization must be at most 150 characters", str(context.exception))
        self.assertEqual(self.count_internships(), 0)

    def test_malformed_or_unsupported_mandatory_requirements_are_rejected(self):
        for value in ('{"skills": ["Python",]}', '{"minimum_gpa": 3.5}', '{"skills": "Python"}'):
            with self.subTest(value=value):
                row = valid_row()
                row["mandatory_requirements"] = value
                path = self.write_csv([row])
                with self.assertRaisesRegex(
                    CsvImportError,
                    "row 2: mandatory_requirements is invalid JSON|"
                    "row 2: invalid mandatory_requirements",
                ):
                    import_internships_csv(path, self.db)
                self.assertEqual(self.count_internships(), 0)

    def test_invalid_url_date_and_demo_value_are_rejected(self):
        row = valid_row()
        row["source_url"] = "javascript:alert(1)"
        row["verified_at"] = "15-10-2026"
        row["is_demo"] = "yes"
        path = self.write_csv([row])

        with self.assertRaises(CsvImportError) as context:
            import_internships_csv(path, self.db)

        self.assertIn("row 2: source_url must be a valid absolute HTTP(S) URL", str(context.exception))
        self.assertIn("row 2: verified_at must be a valid YYYY-MM-DD date", str(context.exception))
        self.assertIn("row 2: is_demo must be exactly true or false", str(context.exception))
        self.assertEqual(self.count_internships(), 0)

    def test_duplicate_rows_in_csv_are_rejected_without_partial_import(self):
        path = self.write_csv([
            valid_row("Data Intern", "Same Organization", "Remote"),
            valid_row(" data intern ", " same organization ", " REMOTE "),
        ])

        with self.assertRaisesRegex(CsvImportError, "row 3: duplicate internship details in CSV row 2"):
            import_internships_csv(path, self.db)

        self.assertEqual(self.count_internships(), 0)

    def test_validation_failure_prevents_all_rows_from_being_imported(self):
        invalid_row = valid_row("Second Intern", "Second Organization")
        invalid_row["source_url"] = "ftp://example.org/listing"
        path = self.write_csv([valid_row(), invalid_row])

        with self.assertRaisesRegex(CsvImportError, "row 3: source_url"):
            import_internships_csv(path, self.db)

        self.assertEqual(self.count_internships(), 0)

    def test_database_failure_rolls_back_the_entire_batch(self):
        self.db.execute(
            text(
                """
                CREATE TRIGGER reject_second_import
                BEFORE INSERT ON internships
                WHEN NEW.title = 'Second Intern'
                BEGIN
                    SELECT RAISE(ABORT, 'test insert failure');
                END
                """
            )
        )
        self.db.commit()
        path = self.write_csv([
            valid_row("First Intern", "First Organization"),
            valid_row("Second Intern", "Second Organization"),
        ])

        with self.assertRaisesRegex(CsvImportError, "database insert failed; no rows were imported"):
            import_internships_csv(path, self.db)

        self.assertEqual(self.count_internships(), 0)


if __name__ == "__main__":
    unittest.main()
