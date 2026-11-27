import unittest

from app.resume_structured import STRUCTURED_SCHEMA_VERSION, extract_structured_resume


class StructuredResumeExtractionTests(unittest.TestCase):
    def test_extracts_labelled_information_with_supporting_evidence(self):
        resume_text = """Skills:
Python, SQL

Education:
Institution: North Campus University
Qualification: BSc
Field of Study: Environmental Science
Graduation Year: 2023
Dates: 2019 - 2023

Projects:
Project: Community Data Map
Description: Built a local service map for residents.
Technologies: Python, SQLite

Work Experience:
Organization: Green Civic Lab
Title: Research Assistant
Dates: 2023 - 2024
Description: Reviewed public datasets.

Certifications:
Certification: First Aid Certificate
Issuer: Regional Training Centre
Date: 2022

Career Interests:
Interested in public policy and climate programs.
"""

        result = extract_structured_resume(resume_text)

        self.assertEqual(result.status, "processed")
        self.assertEqual(STRUCTURED_SCHEMA_VERSION, 1)
        self.assertEqual(result.data["skills"][0]["name"], "Python")
        self.assertEqual(result.data["skills"][0]["evidence_excerpt"], "Python, SQL")
        education = result.data["education"][0]
        self.assertEqual(education["institution"], "North Campus University")
        self.assertEqual(education["qualification"], "BSc")
        self.assertEqual(education["graduation_year"], 2023)
        self.assertIn("Institution: North Campus University", education["evidence_excerpt"])
        self.assertIsNone(education["page"])
        self.assertGreaterEqual(education["confidence"], 0.9)
        self.assertEqual(result.data["projects"][0]["name"], "Community Data Map")
        self.assertEqual(result.data["projects"][0]["technologies"], "Python, SQLite")
        self.assertEqual(result.data["work_experience"][0]["organization"], "Green Civic Lab")
        self.assertEqual(result.data["work_experience"][0]["title"], "Research Assistant")
        self.assertEqual(result.data["certifications"][0]["issuer"], "Regional Training Centre")
        self.assertEqual(
            result.data["career_interests"][0]["interest"],
            "Interested in public policy and climate programs.",
        )

    def test_ambiguous_graduation_year_is_omitted_and_marked_uncertain(self):
        result = extract_structured_resume(
            "Education:\nInstitution: Example College\nQualification: BA\nGraduation Year: 3024"
        )

        education = result.data["education"][0]
        self.assertIsNone(education["graduation_year"])
        self.assertTrue(education["uncertain"])
        self.assertIn("Graduation Year: 3024", education["evidence_excerpt"])
        self.assertLess(education["confidence"], 0.9)

    def test_incomplete_labelled_record_is_marked_uncertain(self):
        result = extract_structured_resume(
            "Education:\nInstitution: Example College"
        )

        education = result.data["education"][0]
        self.assertEqual(education["institution"], "Example College")
        self.assertIsNone(education["qualification"])
        self.assertTrue(education["uncertain"])
        self.assertLess(education["confidence"], 0.9)

    def test_extracts_the_aarav_sample_without_inventing_missing_details(self):
        result = extract_structured_resume(
            """AARAV SHARMA
Email: [aarav@example.com](mailto:aarav@example.com)
Education: B.Tech Computer Science
Skills: Python, SQL, Machine Learning, Data Analysis
Projects: Student Performance Prediction using Python
Interests: Artificial Intelligence and Data Science"""
        )

        self.assertEqual(result.status, "processed")
        self.assertEqual(
            [skill["name"] for skill in result.data["skills"]],
            ["Python", "SQL", "Machine Learning", "Data Analysis"],
        )
        education = result.data["education"][0]
        self.assertEqual(education["qualification"], "B.Tech Computer Science")
        self.assertIsNone(education["institution"])
        self.assertIsNone(education["field_of_study"])
        self.assertIsNone(education["graduation_year"])
        self.assertTrue(education["uncertain"])
        self.assertEqual(education["confidence"], 0.45)
        self.assertEqual(education["evidence_excerpt"], "B.Tech Computer Science")

        project = result.data["projects"][0]
        self.assertEqual(project["name"], "Student Performance Prediction using Python")
        self.assertIsNone(project["description"])
        self.assertTrue(project["uncertain"])
        self.assertEqual(project["confidence"], 0.45)
        self.assertEqual(
            project["evidence_excerpt"],
            "Student Performance Prediction using Python",
        )

        interest = result.data["career_interests"][0]
        self.assertEqual(interest["interest"], "Artificial Intelligence and Data Science")
        self.assertEqual(interest["evidence_excerpt"], interest["interest"])
        self.assertIsNone(interest["page"])
        self.assertEqual(interest["confidence"], 0.85)
        self.assertFalse(interest["uncertain"])

    def test_inline_and_multiline_plain_education_entries_are_supported(self):
        inline = extract_structured_resume(
            "Education: B.Tech Computer Science"
        ).data["education"]
        multiline = extract_structured_resume(
            "Education:\nB.Tech Computer Science"
        ).data["education"]

        self.assertEqual(len(inline), 1)
        self.assertEqual(len(multiline), 1)
        for education in (inline[0], multiline[0]):
            self.assertEqual(education["qualification"], "B.Tech Computer Science")
            self.assertIsNone(education["institution"])
            self.assertIsNone(education["graduation_year"])
            self.assertIsNone(education["dates"])
            self.assertIsNone(education["field_of_study"])
            self.assertEqual(education["page"], None)
            self.assertEqual(education["confidence"], 0.45)
            self.assertTrue(education["uncertain"])

    def test_plain_project_name_is_kept_as_incomplete_with_evidence(self):
        result = extract_structured_resume(
            "Projects:\nStudent Performance Prediction using Python"
        )

        self.assertEqual(len(result.data["projects"]), 1)
        project = result.data["projects"][0]
        self.assertEqual(project["name"], "Student Performance Prediction using Python")
        self.assertIsNone(project["description"])
        self.assertIsNone(project["technologies"])
        self.assertEqual(
            project["evidence_excerpt"],
            "Student Performance Prediction using Python",
        )
        self.assertIsNone(project["page"])
        self.assertEqual(project["confidence"], 0.45)
        self.assertTrue(project["uncertain"])

    def test_project_delimiters_split_once_and_preserve_remaining_description(self):
        for delimiter in ("-", "–", "—"):
            with self.subTest(delimiter=delimiter):
                result = extract_structured_resume(
                    f"Projects:\nStudent Performance {delimiter} "
                    "Built a model - validated predictions"
                )

                project = result.data["projects"][0]
                self.assertEqual(project["name"], "Student Performance")
                self.assertEqual(
                    project["description"],
                    "Built a model - validated predictions",
                )
                self.assertEqual(project["confidence"], 0.95)
                self.assertFalse(project["uncertain"])
                self.assertIn(
                    f"Student Performance {delimiter} Built a model",
                    project["evidence_excerpt"],
                )

    def test_incomplete_education_and_project_entries_are_uncertain(self):
        education_result = extract_structured_resume(
            "Education: B.Tech Computer Science (year 3024?)"
        )
        education = education_result.data["education"][0]
        self.assertEqual(
            education["qualification"],
            "B.Tech Computer Science (year 3024?)",
        )
        self.assertIsNone(education["graduation_year"])
        self.assertTrue(education["uncertain"])
        self.assertEqual(education["confidence"], 0.45)
        self.assertIn("3024?", education["evidence_excerpt"])

        project_result = extract_structured_resume(
            "Projects:\nStudent Performance Prediction"
        )
        project = project_result.data["projects"][0]
        self.assertEqual(project["name"], "Student Performance Prediction")
        self.assertIsNone(project["description"])
        self.assertTrue(project["uncertain"])
        self.assertEqual(project["confidence"], 0.45)

    def test_labelled_incomplete_project_remains_uncertain(self):
        result = extract_structured_resume(
            "Projects:\nProject: Student Performance Prediction"
        )

        project = result.data["projects"][0]
        self.assertEqual(project["name"], "Student Performance Prediction")
        self.assertIsNone(project["description"])
        self.assertTrue(project["uncertain"])
        self.assertLess(project["confidence"], 0.9)
        self.assertIn("Project: Student Performance Prediction", project["evidence_excerpt"])

    def test_duplicate_plain_education_and_project_entries_are_removed(self):
        result = extract_structured_resume(
            """Education:
B.Tech Computer Science
B.Tech Computer Science
Projects:
Student Performance Prediction
Student Performance Prediction"""
        )

        self.assertEqual(len(result.data["education"]), 1)
        self.assertEqual(len(result.data["projects"]), 1)

    def test_interests_alias_preserves_existing_career_headings(self):
        for heading in ("Interests", "Career Interests", "Career Goals"):
            with self.subTest(heading=heading):
                result = extract_structured_resume(
                    f"{heading}: Artificial Intelligence and Data Science"
                )
                self.assertEqual(
                    result.data["career_interests"][0]["interest"],
                    "Artificial Intelligence and Data Science",
                )

    def test_missing_sections_produce_empty_schema_without_invented_values(self):
        result = extract_structured_resume("Worked hard and enjoy solving problems.")

        self.assertEqual(result.status, "empty")
        self.assertEqual(
            result.data,
            {
                "skills": [],
                "education": [],
                "projects": [],
                "work_experience": [],
                "certifications": [],
                "career_interests": [],
            },
        )

    def test_empty_resume_produces_empty_schema(self):
        result = extract_structured_resume("")

        self.assertEqual(result.status, "empty")
        self.assertTrue(all(not entries for entries in result.data.values()))

    def test_unknown_free_text_is_not_promoted_to_skills_or_interests(self):
        result = extract_structured_resume(
            "General notes:\nI enjoy helping people and have used spreadsheets at school."
        )

        self.assertEqual(result.data["skills"], [])
        self.assertEqual(result.data["career_interests"], [])


if __name__ == "__main__":
    unittest.main()
