import os
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

os.environ.setdefault("SESSION_SECRET", "learning-resource-test-secret-is-long-enough")

from app.main import create_app
from app.learning_resources import LEARNING_RESOURCES, search_learning_resources


class LearningResourceTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        self.client_context = TestClient(
            create_app(self.engine, "learning-resource-test-secret-is-long-enough")
        )
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        self.engine.dispose()

    def test_home_excludes_learning_section_and_navigation_uses_dedicated_route(self):
        response = self.client.get("/")
        self.assertNotIn('id="learning-title"', response.text)
        self.assertNotIn('aria-label="Search learning resources"', response.text)
        self.assertNotIn("learning-resource-card", response.text)
        self.assertIn('href="/skill-gap-learning">Skill Gap Learning</a>', response.text)

    def test_dedicated_page_empty_state_and_unknown_skill_state(self):
        initial_page = self.client.get("/skill-gap-learning")
        self.assertIn("Start with a skill you want to build", initial_page.text)
        self.assertIn('id="skill-gap-learning"', initial_page.text)
        self.assertIn('action="/skill-gap-learning" method="get"', initial_page.text)
        self.assertIn('aria-current="page">Skill Gap Learning</a>', initial_page.text)

        unknown_skill_page = self.client.get("/skill-gap-learning?skill=marine+biology")
        self.assertIn("No resources found", unknown_skill_page.text)
        self.assertIn("marine biology", unknown_skill_page.text)
        self.assertNotIn("marine+biology", unknown_skill_page.text)

    def test_search_shows_multiple_resources_and_resource_metadata(self):
        response = self.client.get("/skill-gap-learning?skill=SQL")

        self.assertEqual(response.status_code, 200)
        self.assertIn("SQLBolt: Interactive SQL Lessons", response.text)
        self.assertIn("Intro to SQL", response.text)
        self.assertIn("SQLBolt", response.text)
        self.assertIn("Kaggle Learn", response.text)
        self.assertIn("Not verified", response.text)
        self.assertIn("Main learning outcomes", response.text)
        self.assertIn("Resource type", response.text)
        self.assertIn("Catalogue source", response.text)
        self.assertIn("Verification", response.text)
        self.assertIn("Url and page content checked 2026-11-13", response.text)
        self.assertIn("Direct resource URL:", response.text)
        self.assertIn(
            'href="https://sqlbolt.com/" target="_blank" rel="noopener noreferrer"',
            response.text,
        )
        self.assertIn(
            'href="https://www.kaggle.com/learn/intro-to-sql" target="_blank" rel="noopener noreferrer"',
            response.text,
        )

    def test_unverified_course_and_certificate_details_are_not_claimed(self):
        response = self.client.get("/skill-gap-learning?skill=Python")

        self.assertIn("CS50&#39;s Introduction to Programming with Python", response.text)
        self.assertIn("Free course (OpenCourseWare)", response.text)
        self.assertIn("Not verified", response.text)
        self.assertIn("Course access", response.text)
        self.assertIn("Certificate", response.text)
        self.assertIn("Level", response.text)
        self.assertIn("Scientific Computing with Python", response.text)
        self.assertIn(
            'href="https://cs50.harvard.edu/python/" target="_blank" rel="noopener noreferrer"',
            response.text,
        )
        self.assertIn(
            'href="https://www.edx.org/learn/python/harvard-university-cs50-s-introduction-to-programming-with-python" target="_blank" rel="noopener noreferrer"',
            response.text,
        )

    def test_skill_search_normalizes_common_variations(self):
        self.assertGreaterEqual(len(search_learning_resources("PYTHON PROGRAMMING")), 2)
        self.assertEqual(len(search_learning_resources("SQL database")), 2)
        self.assertGreaterEqual(len(search_learning_resources("DATA VISUALISATION")), 2)
        self.assertGreaterEqual(len(search_learning_resources("ML")), 2)
        self.assertEqual(search_learning_resources("unlisted skill"), [])

    def test_exact_skill_tags_are_ranked_before_related_topics(self):
        results = search_learning_resources("Tableau")

        self.assertGreaterEqual(len(results), 2)
        self.assertEqual(results[0]["title"], "Fundamentals of Visualization with Tableau")
        self.assertEqual(results[0]["match_type"], "exact")
        self.assertTrue(all(result["match_type"] == "related" for result in results[1:]))

    def test_alias_matches_are_labelled_and_normalize_punctuation(self):
        python_results = search_learning_resources("  PYTHON---PROGRAMMING ")
        visualization_results = search_learning_resources("Data Visualisation")
        ml_results = search_learning_resources("ML")
        communication_results = search_learning_resources("Communications")
        finance_results = search_learning_resources("Financial Modelling")

        self.assertEqual(len(python_results), 4)
        self.assertTrue(all(result["match_type"] == "alias" for result in python_results))
        self.assertEqual(len(visualization_results), 3)
        self.assertTrue(all(result["match_type"] == "alias" for result in visualization_results))
        self.assertEqual(len(ml_results), 2)
        self.assertTrue(all(result["match_type"] == "alias" for result in ml_results))
        self.assertTrue(communication_results)
        self.assertTrue(all(result["match_type"] == "alias" for result in communication_results))
        self.assertTrue(finance_results)
        self.assertTrue(all(result["match_type"] == "alias" for result in finance_results))

    def test_explicit_related_topic_returns_only_configured_relevant_resources(self):
        results = search_learning_resources("Data Analysis")

        self.assertEqual(len(results), 6)
        self.assertEqual(
            [result["match_type"] for result in results],
            ["exact", "exact", "exact", "related", "related", "related"],
        )
        self.assertTrue(
            all(
                "Data Analysis" in result["skill_tags"]
                for result in results[:3]
            )
        )

    def test_unrelated_and_unavailable_skills_return_no_false_matches(self):
        for skill in ("marine biology", "astrology"):
            with self.subTest(skill=skill):
                self.assertEqual(search_learning_resources(skill), [])

    def test_curated_catalogue_records_have_explicit_metadata_and_preserved_urls(self):
        resources = [
            resource
            for entries in LEARNING_RESOURCES.values()
            for resource in entries
        ]

        self.assertEqual(len(resources), 43)
        self.assertTrue(
            all(
                resource["title"]
                and resource["provider"]
                and resource["skill_tags"]
                and resource["resource_type"] in {"course", "tutorial", "documentation", "hands-on project"}
                and resource["source_type"] == "curated"
                and "checked 2026-11-13" in resource["verification_status"]
                and resource["cost"]
                and resource["certificate"]
                and resource["url"].startswith("https://")
                and resource["outcomes"]
                for resource in resources
            )
        )
        self.assertTrue(
            all(
                resource["cost"]
                in {"Not verified", "Free course (OpenCourseWare)", "Free curriculum", "Free OpenCourseWare"}
                and resource["certificate"] == "Not verified"
                for resource in resources
            )
        )
        resource_urls = [resource["url"] for resource in resources]
        self.assertEqual(len(resource_urls), len(set(resource_urls)))
        self.assertTrue(
            {
                "https://cs50.harvard.edu/python/",
                "https://www.edx.org/learn/python/harvard-university-cs50-s-introduction-to-programming-with-python",
                "https://www.kaggle.com/learn/python",
                "https://www.freecodecamp.org/learn/scientific-computing-with-python/",
                "https://sqlbolt.com/",
                "https://www.kaggle.com/learn/intro-to-sql",
                "https://www.coursera.org/learn/everyday-excel-part-1",
                "https://www.coursera.org/learn/data-visualization-tableau",
                "https://www.kaggle.com/learn/data-visualization",
                "https://learn.microsoft.com/en-us/training/powerplatform/power-bi/",
                "https://developers.google.com/machine-learning/crash-course",
                "https://www.kaggle.com/learn/intro-to-machine-learning",
                "https://git-scm.com/docs/gittutorial",
            }.issubset(resource_urls)
        )

    def test_requested_skill_families_have_relevant_local_resources(self):
        searches = {
            "Java": "Java",
            "HTML": "HTML",
            "CSS": "CSS",
            "JavaScript": "JavaScript",
            "APIs": "APIs",
            "software development": "Software Development",
            "programming fundamentals": "Programming Fundamentals",
            "Git": "Git",
            "Data Analysis": "Data Analysis",
            "Statistics": "Statistics",
            "Excel": "Excel",
            "SQL": "SQL",
            "Python": "Python",
            "Machine Learning": "Machine Learning",
            "Data Visualization": "Data Visualization",
            "Power BI": "Power BI",
            "Tableau": "Tableau",
            "Communication": "Communication",
            "Communications": "Communication",
            "Business Communication": "Business Communication",
            "Leadership": "Leadership",
            "Teamwork": "Teamwork",
            "Presentation Skills": "Presentation Skills",
            "Time Management": "Time Management",
            "Problem Solving": "Problem Solving",
            "Critical Thinking": "Critical Thinking",
            "Research": "Research",
            "Research Methodology": "Research Methodology",
            "Literature Review": "Literature Review",
            "Technical Writing": "Technical Writing",
            "Report Writing": "Report Writing",
            "Financial Modeling": "Financial Modeling",
            "Financial Modelling": "Financial Modeling",
            "Financial Analysis": "Financial Analysis",
            "Marketing": "Marketing",
            "Project Management": "Project Management",
            "Market Research": "Market Research",
            "Business Analysis": "Business Analysis",
            "UI/UX": "UI/UX",
            "UI UX": "UI/UX",
            "User Experience": "User Experience",
            "User Interface Design": "User Interface Design",
            "Figma": "Figma",
            "Product Design": "Product Design",
            "Product Management": "Product Management",
            "User Research": "User Research",
            "Sustainability": "Sustainability",
            "Environmental Analysis": "Environmental Analysis",
            "Climate Change": "Climate Change",
            "Environmental Science": "Environmental Science",
            "Business Analytics": "Business Analytics",
            "ML": "Machine Learning",
            "Data Visualisation": "Data Visualization",
        }

        for search, expected_tag in searches.items():
            with self.subTest(search=search):
                results = search_learning_resources(search)
                self.assertTrue(results, f"No resources returned for {search}")
                self.assertTrue(
                    any(expected_tag.casefold() in
                        " ".join(tag.casefold() for tag in result["skill_tags"])
                        for result in results),
                    f"Results for {search} do not include the expected skill tag",
                )
                self.assertTrue(
                    all(result["match_type"] in {"exact", "alias", "related"} for result in results)
                )


if __name__ == "__main__":
    unittest.main()
