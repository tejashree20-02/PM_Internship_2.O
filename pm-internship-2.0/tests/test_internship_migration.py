import unittest

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.database import (
    ensure_internship_application_status_schema,
    ensure_internship_eligibility_schema,
    ensure_internship_source_schema,
    ensure_internship_status_check_schema,
)


class InternshipEligibilitySchemaMigrationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        with self.engine.begin() as connection:
            connection.exec_driver_sql(
                """
                CREATE TABLE internships (
                    id INTEGER PRIMARY KEY,
                    title VARCHAR(150) NOT NULL,
                    organization VARCHAR(150) NOT NULL,
                    location VARCHAR(100) NOT NULL,
                    sector VARCHAR(100) NOT NULL,
                    description TEXT NOT NULL,
                    required_skills VARCHAR(300) NOT NULL
                )
                """
            )
            connection.exec_driver_sql(
                """
                INSERT INTO internships
                    (id, title, organization, location, sector, description, required_skills)
                VALUES (1, 'Demo internship', 'Demo organization', 'Pune',
                        'Research', 'Example listing', 'research')
                """
            )

    def tearDown(self):
        self.engine.dispose()

    def test_adds_optional_mandatory_requirements_without_changing_existing_rows(self):
        ensure_internship_eligibility_schema(self.engine)
        ensure_internship_eligibility_schema(self.engine)

        columns = {column["name"] for column in inspect(self.engine).get_columns("internships")}
        with self.engine.connect() as connection:
            record = connection.execute(
                text(
                    "SELECT title, required_skills, mandatory_requirements "
                    "FROM internships WHERE id = 1"
                )
            ).one()

        self.assertIn("mandatory_requirements", columns)
        self.assertEqual(record.title, "Demo internship")
        self.assertEqual(record.required_skills, "research")
        self.assertIsNone(record.mandatory_requirements)

    def test_adds_optional_source_fields_and_preserves_existing_record(self):
        ensure_internship_eligibility_schema(self.engine)
        ensure_internship_source_schema(self.engine)
        ensure_internship_source_schema(self.engine)

        columns = {column["name"] for column in inspect(self.engine).get_columns("internships")}
        with self.engine.connect() as connection:
            record = connection.execute(
                text(
                    "SELECT title, organization, source_url, verified_at "
                    "FROM internships WHERE id = 1"
                )
            ).one()

        self.assertIn("source_url", columns)
        self.assertIn("verified_at", columns)
        self.assertEqual(record.title, "Demo internship")
        self.assertEqual(record.organization, "Demo organization")
        self.assertIsNone(record.source_url)
        self.assertIsNone(record.verified_at)

    def test_application_status_migration_defaults_existing_rows_and_is_idempotent(self):
        ensure_internship_application_status_schema(self.engine)
        ensure_internship_application_status_schema(self.engine)

        columns = {column["name"] for column in inspect(self.engine).get_columns("internships")}
        with self.engine.connect() as connection:
            record = connection.execute(
                text(
                    "SELECT title, organization, required_skills, application_status "
                    "FROM internships WHERE id = 1"
                )
            ).one()

        self.assertIn("application_status", columns)
        self.assertEqual(record.title, "Demo internship")
        self.assertEqual(record.organization, "Demo organization")
        self.assertEqual(record.required_skills, "research")
        self.assertEqual(record.application_status, "uncertain")

    def test_application_status_migration_rejects_unsupported_values(self):
        ensure_internship_application_status_schema(self.engine)

        with self.assertRaises(IntegrityError):
            with self.engine.begin() as connection:
                connection.execute(
                    text(
                        "UPDATE internships SET application_status = 'pending' "
                        "WHERE id = 1"
                    )
                )

        with self.engine.connect() as connection:
            status = connection.scalar(
                text("SELECT application_status FROM internships WHERE id = 1")
            )
        self.assertEqual(status, "uncertain")

    def test_status_check_migration_adds_metadata_without_changing_existing_fields(self):
        ensure_internship_application_status_schema(self.engine)
        ensure_internship_status_check_schema(self.engine)
        ensure_internship_status_check_schema(self.engine)

        columns = {column["name"] for column in inspect(self.engine).get_columns("internships")}
        with self.engine.connect() as connection:
            record = connection.execute(
                text(
                    "SELECT title, organization, application_status, "
                    "last_checked_at, status_reason FROM internships WHERE id = 1"
                )
            ).one()
            lock_count = connection.scalar(
                text("SELECT COUNT(*) FROM internship_status_check_lock")
            )

        self.assertIn("last_checked_at", columns)
        self.assertIn("status_reason", columns)
        self.assertEqual(record.title, "Demo internship")
        self.assertEqual(record.organization, "Demo organization")
        self.assertEqual(record.application_status, "uncertain")
        self.assertIsNone(record.last_checked_at)
        self.assertIsNone(record.status_reason)
        self.assertEqual(lock_count, 1)


if __name__ == "__main__":
    unittest.main()
