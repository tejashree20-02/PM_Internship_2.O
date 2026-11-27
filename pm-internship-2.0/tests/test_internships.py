import unittest

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import Internship
from app.queries import search_internships
from app.seed import seed_demo_internships


class InternshipDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.db = Session(self.engine)
        seed_demo_internships(self.db)

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_seed_creates_nine_demo_records_once(self):
        seed_demo_internships(self.db)
        count = self.db.scalar(select(func.count()).select_from(Internship))
        records = self.db.scalars(select(Internship)).all()

        self.assertEqual(count, 9)
        self.assertTrue(all(record.is_demo for record in records))

    def test_listing_retrieval_returns_seeded_records(self):
        records = search_internships(self.db)

        self.assertEqual(len(records), 9)
        self.assertEqual(records[0].title, "Policy Research Intern")

    def test_keyword_search_checks_all_requested_fields(self):
        expected_titles = {
            "Policy Research Intern": "Policy Research Intern",
            "Civic Futures Lab": "Policy Research Intern",
            "New Delhi": "Policy Research Intern",
            "Public Policy": "Policy Research Intern",
            "policy analysis": "Policy Research Intern",
        }

        for keyword, expected_title in expected_titles.items():
            with self.subTest(keyword=keyword):
                records = search_internships(self.db, keyword=keyword)
                self.assertIn(expected_title, [record.title for record in records])

    def test_search_with_no_matches_returns_empty_list(self):
        records = search_internships(self.db, keyword="no such demo role")

        self.assertEqual(records, [])


if __name__ == "__main__":
    unittest.main()