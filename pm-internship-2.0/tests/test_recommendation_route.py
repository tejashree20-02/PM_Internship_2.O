import os
import re
import unittest
from datetime import date, datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

os.environ.setdefault("SESSION_SECRET", "recommendation-route-test-secret-is-long-enough")

from app.main import create_app
from app.models import Internship, Resume, Student
from app.security import hash_password


class RecommendationRouteTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        self.client_context = TestClient(
            create_app(self.engine, "recommendation-route-test-secret-is-long-enough")
        )
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        self.engine.dispose()

    def csrf_token(self, path):
        page = self.client.get(path)
        match = re.search(r'name="csrf_token" value="([^"]+)"', page.text)
        self.assertIsNotNone(match)
        return match.group(1)

    def test_requires_login(self):
        response = self.client.get("/recommendations", follow_redirects=False)

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/login")

    def test_recommendations_render_both_source_for_skill_in_profile_and_resume(self):
        registration = self.client.post(
            "/register",
            data={
                "csrf_token": self.csrf_token("/register"),
                "full_name": "Source Attribution Student",
                "email": "source-attribution@example.com",
                "password": "strong password for test",
                "password_confirmation": "strong password for test",
                "skills": "Python",
            },
            follow_redirects=False,
        )
        self.assertEqual(registration.status_code, 303)

        with Session(self.engine) as db:
            student = db.scalar(
                select(Student).where(
                    Student.email == "source-attribution@example.com"
                )
            )
            student.skills = "Python"
            db.add(
                Resume(
                    student_id=student.id,
                    stored_filename="source-attribution-resume.pdf",
                    original_filename="resume.pdf",
                    content_type="application/pdf",
                    size_bytes=100,
                    extraction_status="processed",
                    structured_status="processed",
                    structured_data={
                        "skills": [{"name": "Python", "uncertain": False}],
                        "education": [],
                        "projects": [],
                        "work_experience": [],
                        "career_interests": [],
                    },
                )
            )
            db.add(
                Internship(
                    title="Python Intern",
                    organization="Test Organization",
                    location="Pune",
                    sector="Digital Services",
                    description="A test internship involving Python.",
                    required_skills="Python",
                    is_demo=True,
                )
            )
            db.commit()

        response = self.client.get("/recommendations")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            '<span class="recommendation-source-label source-both">Both</span>',
            response.text,
        )
        self.assertIn("No identified skill gaps for this internship.", response.text)

    def test_recommendations_use_only_current_students_structured_data(self):
        registration = self.client.post(
            "/register",
            data={
                "csrf_token": self.csrf_token("/register"),
                "full_name": "First Student",
                "email": "first@example.com",
                "password": "strong password for test",
                "password_confirmation": "strong password for test",
            },
            follow_redirects=False,
        )
        self.assertEqual(registration.status_code, 303)

        with Session(self.engine) as db:
            first = db.scalar(select(Student).where(Student.email == "first@example.com"))
            first.career_interests = "Research Engineering"
            second = Student(
                full_name="Second Student",
                email="second@example.com",
                password_hash=hash_password("another strong password"),
            )
            db.add(second)
            db.flush()
            db.add_all(
                [
                    Resume(
                        student_id=first.id,
                        stored_filename="first-server-name.pdf",
                        original_filename="first.pdf",
                        content_type="application/pdf",
                        size_bytes=100,
                        extraction_status="processed",
                        structured_status="processed",
                        structured_data={
                            "skills": [
                                {"name": "research", "evidence_excerpt": "research", "confidence": 0.9},
                                {"name": "policy analysis", "evidence_excerpt": "policy analysis", "confidence": 0.9},
                                {"name": "writing", "evidence_excerpt": "writing", "confidence": 0.9},
                                {"name": "UI/UX", "evidence_excerpt": "UI/UX", "confidence": 0.9},
                            ],
                            "education": [],
                            "projects": [],
                            "work_experience": [],
                            "career_interests": [],
                        },
                    ),
                    Resume(
                        student_id=second.id,
                        stored_filename="second-server-name.pdf",
                        original_filename="second.pdf",
                        content_type="application/pdf",
                        size_bytes=100,
                        extraction_status="processed",
                        structured_status="processed",
                        structured_data={
                            "skills": [
                                {"name": "private-second-student-skill", "confidence": 0.9},
                                {"name": "SQL", "confidence": 0.9},
                            ],
                            "education": [],
                            "projects": [],
                            "work_experience": [],
                            "career_interests": [],
                        },
                    ),
                    Internship(
                        title="Learning Links Demo",
                        organization="Demo Organization",
                        location="Pune",
                        sector="Digital Services",
                        description="A test listing for learning links.",
                        required_skills="SQL, Cloud security basics, User experience design",
                        is_demo=False,
                        source_url="https://example.org/internship",
                        verified_at=date(2026, 11, 4),
                        last_checked_at=datetime(2026, 11, 4, 9, 30, tzinfo=timezone.utc),
                        status_reason="The source page did not provide clear application-status evidence.",
                    ),
                ]
            )
            db.commit()

        response = self.client.get("/recommendations")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Internship recommendations", response.text)
        self.assertIn("Eligibility:", response.text)
        self.assertIn("Needs confirmation.", response.text)
        self.assertRegex(
            response.text,
            r"Application status:</strong>\s*<span[^>]*>Availability uncertain</span>",
        )
        self.assertIn("Last status check:", response.text)
        self.assertIn("The source page did not provide clear application-status evidence.", response.text)
        self.assertIn(
            '<a class="button button-outline" href="https://example.org/internship" target="_blank" rel="noopener noreferrer">View listing',
            response.text,
        )
        self.assertNotIn("View original listing", response.text)
        self.assertIn(
            '<time datetime="2026-11-04">2026-11-04</time>',
            response.text,
        )
        self.assertIn("not an official PM Internship Scheme eligibility check", response.text)
        self.assertIn("research", response.text)
        self.assertNotIn("source-gap", response.text)
        self.assertNotIn("Learn this skill", response.text)
        self.assertIn("Why this match?", response.text)
        self.assertIn("Skills to develop for this internship", response.text)
        self.assertIn("Explore these skills in Skill Gap Learning", response.text)
        self.assertIn(
            '<a class="recommendation-skill-learning-link" href="/skill-gap-learning">Explore these skills in Skill Gap Learning</a>',
            response.text,
        )
        self.assertIn(
            '<ul class="recommendation-skill-chips" aria-label="Missing skills for this internship">',
            response.text,
        )
        self.assertIn("<li>SQL</li>", response.text)
        self.assertIn("<li>Cloud security basics</li>", response.text)
        self.assertNotIn("Learn this skill", response.text)
        self.assertIn(
            '<span class="recommendation-source-label source-resume">Resume</span>',
            response.text,
        )
        self.assertIn(
            '<span class="recommendation-source-label source-profile">Profile</span>',
            response.text,
        )
        self.assertIn(
            "Your skill: <strong>research</strong>\n"
            "                                        <span aria-hidden=\"true\">→</span>\n"
            "                                        Internship mentions: <strong>research</strong>\n"
            "                                        \n"
            "                                            <span>(direct match)</span>",
            response.text,
        )
        self.assertIn(
            "Your skill: <strong>UI/UX</strong>\n"
            "                                        <span aria-hidden=\"true\">→</span>\n"
            "                                        Internship mentions: <strong>User experience design</strong>\n"
            "                                        \n"
            "                                            <span>(curated synonym; does not confirm the listed skill)</span>",
            response.text,
        )
        self.assertIn(
            "Your interest: <strong>Research Engineering</strong>\n"
            "                                        <span aria-hidden=\"true\">→</span>\n"
            "                                        Internship mentions: <strong>research</strong>\n"
            "                                        \n"
            "                                            <span>(curated synonym)</span>",
            response.text,
        )
        self.assertIn(
            "Rule-based estimate; not a guarantee of eligibility or selection.",
            response.text,
        )
        self.assertIn('href="/skill-gap-learning">Skill Gap Learning</a>', response.text)
        self.assertNotIn("not yet evidenced in your available profile", response.text)
        self.assertNotIn("Explore courses", response.text)
        self.assertNotIn("recommendation-course-link", response.text)
        self.assertNotIn('href="https://sqlbolt.com/"', response.text)
        self.assertNotIn('href="https://www.coursera.org/search?', response.text)
        self.assertNotIn("private-second-student-skill", response.text)
        self.assertNotIn("extracted_text", response.text)
        self.assertNotIn("evidence_excerpt", response.text)
        self.assertNotIn("Score limits:", response.text)
        self.assertNotIn("Deterministic weighted keyword overlap", response.text)

        self.assertNotIn('id="learning-title"', response.text)
        self.assertNotIn('aria-label="Search learning resources"', response.text)
        learning_page = self.client.get("/skill-gap-learning?skill=SQL")
        self.assertEqual(learning_page.status_code, 200)
        self.assertIn('id="learning-skill" name="skill" type="search" maxlength="100" value="SQL"', learning_page.text)
        self.assertIn("SQLBolt: Interactive SQL Lessons", learning_page.text)
        self.assertIn("Direct resource URL:", learning_page.text)
        self.assertIn('href="https://sqlbolt.com/" target="_blank" rel="noopener noreferrer">https://sqlbolt.com/</a>', learning_page.text)

        uncurated_skill_page = self.client.get(
            "/skill-gap-learning?skill=Cloud+security+basics"
        )
        self.assertIn(
            'id="learning-skill" name="skill" type="search" maxlength="100" value="Cloud security basics"',
            uncurated_skill_page.text,
        )
        self.assertIn("No resources found", uncurated_skill_page.text)
        self.assertIn('aria-label="Search learning resources"', uncurated_skill_page.text)

        logout = self.client.post(
            "/logout",
            data={"csrf_token": self.csrf_token("/dashboard")},
            follow_redirects=False,
        )
        self.assertEqual(logout.status_code, 303)
        second_login = self.client.post(
            "/login",
            data={
                "csrf_token": self.csrf_token("/login"),
                "email": "second@example.com",
                "password": "another strong password",
            },
            follow_redirects=False,
        )
        self.assertEqual(second_login.status_code, 303)
        second_student_response = self.client.get("/recommendations")
        learning_links_card_start = second_student_response.text.index(
            "<h2>Learning Links Demo</h2>"
        )
        learning_links_card_end = second_student_response.text.index(
            "</article>", learning_links_card_start
        )
        second_student_card = second_student_response.text[
            learning_links_card_start:learning_links_card_end
        ]
        self.assertIn("Skills you match:</strong> SQL", second_student_card)
        self.assertNotIn(
            'href="/skill-gap-learning?skill=SQL"',
            second_student_card,
        )
        self.assertNotIn("Learn this skill", second_student_card)
        self.assertIn("Skills to develop for this internship", second_student_card)
        self.assertIn("Explore these skills in Skill Gap Learning", second_student_card)

    def test_no_profile_data_displays_not_enough_profile_data_instead_of_zero(self):
        registration = self.client.post(
            "/register",
            data={
                "csrf_token": self.csrf_token("/register"),
                "full_name": "No Profile Student",
                "email": "no-profile@example.com",
                "password": "strong password for test",
                "password_confirmation": "strong password for test",
            },
            follow_redirects=False,
        )
        self.assertEqual(registration.status_code, 303)

        response = self.client.get("/recommendations")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Not enough profile data to score", response.text)
        self.assertNotIn("0.0<small>/100 match</small>", response.text)
        self.assertIn(
            "No direct matches found in the available profile data.",
            response.text,
        )
        self.assertIn(
            "Not enough student or internship skill information to identify gaps.",
            response.text,
        )


if __name__ == "__main__":
    unittest.main()
