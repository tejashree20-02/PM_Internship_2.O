import unittest
from types import SimpleNamespace

from app.recommendations import DEFAULT_WEIGHTS, recommend_internships


def make_internship(
    identifier,
    title,
    required_skills,
    sector="Digital Services",
    location="Pune",
    mandatory_requirements=None,
):
    return SimpleNamespace(
        id=identifier,
        title=title,
        organization="Demo Organization",
        location=location,
        sector=sector,
        description=f"Demo role involving {title.lower()} and practical work.",
        required_skills=required_skills,
        mandatory_requirements=mandatory_requirements,
        is_demo=True,
    )


class RecommendationTests(unittest.TestCase):
    def test_eligibility_is_eligible_ineligible_or_unknown(self):
        internship = make_internship(
            1,
            "Data Intern",
            "Python, SQL",
            mandatory_requirements={"qualification": "BSc"},
        )
        eligible_student = SimpleNamespace(
            skills="Python, SQL",
            education_qualification="BSc",
            graduation_year=None,
            career_interests=None,
            preferred_location=None,
        )
        ineligible_student = SimpleNamespace(
            skills="Python",
            education_qualification="BA",
            graduation_year=None,
            career_interests=None,
            preferred_location=None,
        )
        unknown_student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            graduation_year=None,
            career_interests=None,
            preferred_location=None,
        )

        self.assertEqual(recommend_internships(eligible_student, None, [internship])[0]["eligibility"], "eligible")
        self.assertEqual(recommend_internships(ineligible_student, None, [internship])[0]["eligibility"], "ineligible")
        self.assertEqual(recommend_internships(unknown_student, None, [internship])[0]["eligibility"], "unknown")

    def test_all_configured_mandatory_requirements_must_be_confirmed(self):
        internship = make_internship(
            1,
            "Data Intern",
            "Python",
            mandatory_requirements={
                "qualification": ["BSc", "MSc"],
                "graduation_year": [2026, 2027],
                "skills": ["Python"],
            },
        )
        student = SimpleNamespace(
            skills="Python",
            education_qualification="BSc",
            graduation_year=2026,
            career_interests=None,
            preferred_location=None,
        )

        result = recommend_internships(student, None, [internship])[0]

        self.assertEqual(result["eligibility"], "eligible")
        self.assertIn("qualification requirement is confirmed", result["eligibility_reason"])
        self.assertIn("graduation-year requirement is confirmed", result["eligibility_reason"])
        self.assertIn("mandatory skills are evidenced", result["eligibility_reason"])

    def test_mandatory_requirement_confirmed_not_met_is_ineligible(self):
        internship = make_internship(
            1,
            "Data Intern",
            "Python",
            mandatory_requirements={"qualification": "BSc"},
        )
        student = SimpleNamespace(
            skills="Python",
            education_qualification="BA",
            graduation_year=2026,
            career_interests=None,
            preferred_location=None,
        )

        result = recommend_internships(student, None, [internship])[0]

        self.assertEqual(result["eligibility"], "ineligible")
        self.assertIn("recorded qualification does not meet", result["eligibility_reason"])

    def test_missing_required_student_field_needs_confirmation(self):
        internship = make_internship(
            1,
            "Data Intern",
            "Python",
            mandatory_requirements={"qualification": "BSc"},
        )
        student = SimpleNamespace(
            skills="Python",
            education_qualification=None,
            graduation_year=None,
            career_interests=None,
            preferred_location=None,
        )

        result = recommend_internships(student, None, [internship])[0]

        self.assertEqual(result["eligibility"], "unknown")
        self.assertIn("student qualification information is unavailable", result["eligibility_reason"])

    def test_requirements_without_corresponding_student_fields_need_confirmation(self):
        internship = make_internship(
            1,
            "Data Intern",
            "Python",
            mandatory_requirements={"department": "Computer Science", "minimum_gpa": 3.0},
        )
        student = SimpleNamespace(
            skills="Python",
            education_qualification="BSc",
            graduation_year=2026,
            career_interests=None,
            preferred_location="Pune",
        )

        result = recommend_internships(student, None, [internship])[0]

        self.assertEqual(result["eligibility"], "unknown")
        self.assertIn("department requirement cannot be checked", result["eligibility_reason"])
        self.assertIn("minimum gpa requirement cannot be checked", result["eligibility_reason"])

    def test_skill_missing_from_resume_is_not_confirmed_failure(self):
        internship = make_internship(
            1,
            "Python Data Intern",
            "Python, SQL",
            mandatory_requirements={"skills": ["Python", "SQL"]},
        )
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            graduation_year=None,
            career_interests=None,
            preferred_location=None,
        )
        resume = SimpleNamespace(
            structured_status="processed",
            structured_data={"skills": [{"name": "Python"}]},
        )

        result = recommend_internships(student, resume, [internship])[0]

        self.assertEqual(result["eligibility"], "unknown")
        self.assertIn("mandatory skills are not yet evidenced: SQL", result["eligibility_reason"])

    def test_uncertain_resume_skill_affects_score_but_not_mandatory_eligibility(self):
        internship = make_internship(
            1,
            "Python Data Intern",
            "Python",
            mandatory_requirements={"skills": ["Python"]},
        )
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            graduation_year=None,
            career_interests=None,
            preferred_location=None,
        )
        resume = SimpleNamespace(
            structured_status="processed",
            structured_data={
                "skills": [{"name": "Python", "confidence": 0.45, "uncertain": True}]
            },
        )
        skill_only_weights = {key: 0 for key in DEFAULT_WEIGHTS}
        skill_only_weights["skills"] = 1

        result = recommend_internships(
            student,
            resume,
            [internship],
            skill_only_weights,
        )[0]

        self.assertEqual(result["eligibility"], "unknown")
        self.assertIn("mandatory skills are not yet evidenced: Python", result["eligibility_reason"])
        self.assertEqual(result["score"], 100.0)
        self.assertEqual(result["dimension_matches"]["skills"], ["Python"])

    def test_reliable_resume_skill_establishes_mandatory_skill_evidence(self):
        internship = make_internship(
            1,
            "Python Data Intern",
            "Python",
            mandatory_requirements={"skills": ["Python"]},
        )
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            graduation_year=None,
            career_interests=None,
            preferred_location=None,
        )
        resume = SimpleNamespace(
            structured_status="processed",
            structured_data={
                "skills": [{"name": "Python", "confidence": 0.9, "uncertain": False}]
            },
        )

        result = recommend_internships(student, resume, [internship])[0]

        self.assertEqual(result["eligibility"], "eligible")
        self.assertIn("mandatory skills are evidenced", result["eligibility_reason"])

    def test_manual_skill_remains_eligibility_evidence_with_uncertain_resume_skill(self):
        internship = make_internship(
            1,
            "Python Data Intern",
            "Python",
            mandatory_requirements={"skills": ["Python"]},
        )
        student = SimpleNamespace(
            skills="Python",
            education_qualification=None,
            graduation_year=None,
            career_interests=None,
            preferred_location=None,
        )
        resume = SimpleNamespace(
            structured_status="processed",
            structured_data={
                "skills": [{"name": "Python", "confidence": 0.45, "uncertain": True}]
            },
        )

        result = recommend_internships(student, resume, [internship])[0]

        self.assertEqual(result["eligibility"], "eligible")
        self.assertIn("mandatory skills are evidenced", result["eligibility_reason"])

    def test_uncertain_resume_education_does_not_establish_qualification_eligibility(self):
        internship = make_internship(
            1,
            "BSc Research Intern",
            "",
            mandatory_requirements={"qualification": "BSc"},
        )
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            graduation_year=None,
            career_interests=None,
            preferred_location=None,
        )
        resume = SimpleNamespace(
            structured_status="processed",
            structured_data={
                "education": [
                    {"qualification": "BSc", "confidence": 0.45, "uncertain": True}
                ]
            },
        )
        qualification_only_weights = {key: 0 for key in DEFAULT_WEIGHTS}
        qualification_only_weights["qualifications"] = 1

        result = recommend_internships(
            student,
            resume,
            [internship],
            qualification_only_weights,
        )[0]

        self.assertEqual(result["eligibility"], "unknown")
        self.assertIn("student qualification information is unavailable", result["eligibility_reason"])
        self.assertEqual(result["score"], 100.0)
        self.assertEqual(result["dimension_matches"]["qualifications"], ["BSc"])

    def test_uncertain_education_projects_and_experience_remain_soft_scoring_evidence(self):
        internship = make_internship(
            1,
            "BSc Community Data Map Research Assistant Intern",
            "",
            mandatory_requirements={"qualification": "BSc"},
        )
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            graduation_year=None,
            career_interests=None,
            preferred_location=None,
        )
        resume = SimpleNamespace(
            structured_status="processed",
            structured_data={
                "education": [
                    {"qualification": "BSc", "confidence": 0.45, "uncertain": True}
                ],
                "projects": [
                    {"name": "Community Data Map", "confidence": 0.45, "uncertain": True}
                ],
                "work_experience": [
                    {"title": "Research Assistant", "confidence": 0.45, "uncertain": True}
                ],
            },
        )
        soft_weights = {key: 0 for key in DEFAULT_WEIGHTS}
        soft_weights.update({"qualifications": 1, "projects": 1, "experience": 1})

        result = recommend_internships(student, resume, [internship], soft_weights)[0]

        self.assertEqual(result["eligibility"], "unknown")
        self.assertEqual(
            result["dimension_scores"],
            {"qualifications": 1.0, "projects": 1.0, "experience": 1.0},
        )
        self.assertEqual(result["score"], 100.0)

    def test_missing_and_malformed_resume_metadata_are_handled_safely(self):
        internship = make_internship(
            1,
            "Python Data Intern",
            "Python, SQL",
            mandatory_requirements={"skills": ["Python", "SQL"]},
        )
        student = SimpleNamespace(
            skills="SQL",
            education_qualification=None,
            graduation_year=None,
            career_interests=None,
            preferred_location=None,
        )
        resume = SimpleNamespace(
            structured_status="processed",
            structured_data={
                "skills": [
                    None,
                    {"name": None, "uncertain": True},
                    {"name": "Python"},
                    {"name": "Python", "uncertain": "true"},
                ]
            },
        )

        result = recommend_internships(student, resume, [internship])[0]

        self.assertEqual(result["eligibility"], "eligible")
        self.assertIn("mandatory skills are evidenced", result["eligibility_reason"])
        self.assertEqual(result["dimension_matches"]["skills"], ["Python", "SQL"])

    def test_unknown_when_listing_has_no_configured_eligibility_criteria(self):
        student = SimpleNamespace(
            skills="Python",
            education_qualification="BSc",
            career_interests=None,
            preferred_location=None,
        )
        listing = make_internship(1, "Research Intern", "")

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["eligibility"], "unknown")
        self.assertIn("No internship-specific mandatory requirements", result["eligibility_reason"])

    def test_score_is_normalized_and_weights_are_configurable(self):
        student = SimpleNamespace(
            skills="Python, SQL",
            education_qualification=None,
            career_interests=None,
            preferred_location=None,
        )
        listing = make_internship(1, "Data Intern", "Python, SQL, Tableau")
        skill_only_weights = {key: 0 for key in DEFAULT_WEIGHTS}
        skill_only_weights["skills"] = 1

        result = recommend_internships(student, None, [listing], skill_only_weights)[0]

        self.assertEqual(result["score"], 66.7)
        self.assertGreaterEqual(result["score"], 0)
        self.assertLessEqual(result["score"], 100)
        self.assertEqual(result["skill_gaps"], ["Tableau"])
        self.assertEqual(result["skill_gap_status"], "gaps")
        self.assertEqual(result["dimension_matches"]["skills"], ["Python", "SQL"])
        self.assertEqual(result["dimension_unmatched"]["skills"], ["Tableau"])

    def test_skill_gaps_are_specific_to_each_internship(self):
        student = SimpleNamespace(
            skills="python programming",
            education_qualification=None,
            career_interests=None,
            preferred_location=None,
        )
        internships = [
            make_internship(1, "Analytics Intern", "Python, SQL"),
            make_internship(2, "Design Intern", "Python, Figma"),
        ]

        results = recommend_internships(student, None, internships)

        results_by_id = {result["internship"].id: result for result in results}
        self.assertEqual(results_by_id[1]["skill_gaps"], ["SQL"])
        self.assertEqual(results_by_id[2]["skill_gaps"], ["Figma"])

    def test_resume_skill_is_not_reported_as_missing(self):
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            career_interests=None,
            preferred_location=None,
        )
        resume = SimpleNamespace(
            structured_status="processed",
            structured_data={"skills": [{"name": "Python"}]},
        )
        listing = make_internship(1, "Python SQL Intern", "Python, SQL")

        result = recommend_internships(student, resume, [listing])[0]

        self.assertEqual(result["skill_gaps"], ["SQL"])
        self.assertNotIn("Python", result["skill_gaps"])

    def test_profile_skill_is_not_reported_as_missing(self):
        student = SimpleNamespace(
            skills="Python",
            education_qualification=None,
            career_interests=None,
            preferred_location=None,
        )
        listing = make_internship(1, "Python SQL Intern", "Python, SQL")

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["skill_gaps"], ["SQL"])
        self.assertNotIn("Python", result["skill_gaps"])

    def test_profile_or_resume_skill_synonym_is_not_reported_as_missing(self):
        internship = make_internship(1, "Design Intern", "User experience design")
        resume_student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            career_interests=None,
            preferred_location=None,
        )
        resume = SimpleNamespace(
            structured_status="processed",
            structured_data={"skills": [{"name": "UX design"}]},
        )
        profile_student = SimpleNamespace(
            skills="UI/UX",
            education_qualification=None,
            career_interests=None,
            preferred_location=None,
        )

        resume_result = recommend_internships(resume_student, resume, [internship])[0]
        profile_result = recommend_internships(profile_student, None, [internship])[0]

        self.assertEqual(resume_result["skill_gaps"], [])
        self.assertEqual(profile_result["skill_gaps"], [])

    def test_no_skill_gaps_are_reported_when_all_required_skills_are_present(self):
        student = SimpleNamespace(
            skills="Python",
            education_qualification=None,
            career_interests=None,
            preferred_location=None,
        )
        listing = make_internship(1, "Python Intern", "Python")

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["skill_gaps"], [])
        self.assertEqual(result["skill_gap_status"], "none")

    def test_skill_gaps_are_insufficient_without_student_skill_evidence(self):
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            career_interests=None,
            preferred_location=None,
        )
        listing = make_internship(1, "Python Intern", "Python")

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["skill_gaps"], ["Python"])
        self.assertEqual(result["skill_gap_status"], "insufficient")

    def test_banglore_matches_bangalore_after_case_whitespace_and_punctuation_normalization(self):
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            career_interests=None,
            preferred_location="  bAnGlOrE  ",
        )
        listing = make_internship(1, "General Intern", "", location="Bangalore, India")

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["score"], 100.0)
        self.assertEqual(result["dimension_matches"]["location"], ["Bangalore, India"])
        self.assertEqual(result["dimension_unmatched"]["location"], [])

    def test_location_matching_does_not_use_substring_matches(self):
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            career_interests=None,
            preferred_location="Pune",
        )
        listing = make_internship(1, "General Intern", "", location="Puneeth")

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["score"], 0.0)
        self.assertEqual(result["dimension_matches"]["location"], [])
        self.assertEqual(result["dimension_unmatched"]["location"], ["Pune"])

    def test_skill_match_normalizes_case_and_common_skill_variations(self):
        student = SimpleNamespace(
            skills="  python  ",
            education_qualification=None,
            career_interests=None,
            preferred_location=None,
        )
        listing = make_internship(1, "Python Intern", "Python Programming")

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["score"], 100.0)
        self.assertEqual(result["dimension_matches"]["skills"], ["Python Programming"])
        self.assertEqual(result["eligibility"], "unknown")

    def test_curated_ui_ux_skill_synonym_is_explained(self):
        student = SimpleNamespace(
            skills="UI/UX",
            education_qualification=None,
            career_interests=None,
            preferred_location=None,
        )
        listing = make_internship(1, "Design Intern", "User experience design")

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["dimension_matches"]["skills"], ["User experience design"])
        self.assertEqual(
            result["dimension_match_details"]["skills"],
            [{
                "profile_term": "UI/UX",
                "internship_term": "User experience design",
                "reason": "curated synonym for user experience design",
                "source": "Profile",
            }],
        )

    def test_skill_match_source_is_resume_when_only_resume_has_evidence(self):
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            career_interests=None,
            preferred_location=None,
        )
        resume = SimpleNamespace(
            structured_status="processed",
            structured_data={"skills": [{"name": "Python"}]},
        )
        listing = make_internship(1, "Python Intern", "Python")

        result = recommend_internships(student, resume, [listing])[0]

        self.assertEqual(result["dimension_match_details"]["skills"][0]["source"], "Resume")
        self.assertEqual(result["score"], 100.0)
        self.assertEqual(result["eligibility"], "unknown")

    def test_skill_match_source_is_profile_when_only_profile_has_evidence(self):
        student = SimpleNamespace(
            skills="Python",
            education_qualification=None,
            career_interests=None,
            preferred_location=None,
        )
        listing = make_internship(1, "Python Intern", "Python")

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["dimension_match_details"]["skills"][0]["source"], "Profile")
        self.assertEqual(result["score"], 100.0)
        self.assertEqual(result["eligibility"], "unknown")

    def test_skill_match_source_is_both_for_case_and_synonym_variants(self):
        student = SimpleNamespace(
            skills="Python",
            education_qualification=None,
            career_interests=None,
            preferred_location=None,
        )
        resume = SimpleNamespace(
            structured_status="processed",
            structured_data={"skills": [{"name": "PYTHON programming"}]},
        )
        listing = make_internship(1, "Python Intern", "python")

        result = recommend_internships(student, resume, [listing])[0]

        self.assertEqual(result["dimension_match_details"]["skills"][0]["source"], "Both")
        self.assertEqual(result["score"], 100.0)

    def test_skill_match_source_uses_curated_synonym_evidence_from_both_sources(self):
        student = SimpleNamespace(
            skills="UX",
            education_qualification=None,
            career_interests=None,
            preferred_location=None,
        )
        resume = SimpleNamespace(
            structured_status="processed",
            structured_data={"skills": [{"name": "User experience design"}]},
        )
        listing = make_internship(1, "Design Intern", "UI/UX")

        result = recommend_internships(student, resume, [listing])[0]

        self.assertEqual(result["dimension_match_details"]["skills"][0]["source"], "Both")

    def test_research_engineering_interest_matches_research_as_curated_synonym(self):
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            career_interests="Research Engineering",
            preferred_location=None,
        )
        listing = make_internship(1, "Research Intern", "research")

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["dimension_matches"]["interests"], ["Research Engineering"])
        self.assertEqual(
            result["dimension_match_details"]["interests"],
            [{
                "profile_term": "Research Engineering",
                "internship_term": "research",
                "reason": "curated synonym for research",
                "source": "Profile",
            }],
        )
        self.assertEqual(result["eligibility"], "unknown")

    def test_interest_match_source_tracks_profile_resume_and_both_evidence(self):
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            career_interests="Research Engineering; Gardening",
            preferred_location=None,
        )
        resume = SimpleNamespace(
            structured_status="processed",
            structured_data={
                "career_interests": [
                    {"interest": "research"},
                    {"interest": "climate policy"},
                ]
            },
        )
        listing = make_internship(
            1,
            "Research and Climate Policy Intern",
            "",
        )
        interest_only_weights = {key: 0 for key in DEFAULT_WEIGHTS}
        interest_only_weights["interests"] = 1

        result = recommend_internships(
            student,
            resume,
            [listing],
            interest_only_weights,
        )[0]
        sources = {
            detail["profile_term"]: detail["source"]
            for detail in result["dimension_match_details"]["interests"]
        }

        self.assertEqual(sources["Research Engineering"], "Both")
        self.assertNotIn("research", sources)
        self.assertEqual(sources["climate policy"], "Resume")
        self.assertEqual(
            result["dimension_matches"]["interests"],
            ["Research Engineering", "climate policy"],
        )
        self.assertEqual(result["score"], 66.7)

    def test_interests_without_resume_or_with_failed_resume_are_profile_only(self):
        student = SimpleNamespace(
            skills="Python",
            education_qualification=None,
            career_interests="Research Engineering",
            preferred_location=None,
        )
        listing = make_internship(1, "Research Intern", "Python")
        failed_resume = SimpleNamespace(
            structured_status="failed",
            structured_data={
                "skills": [{"name": "SQL"}],
                "career_interests": [{"interest": "research"}],
            },
        )
        skill_and_interest_weights = {key: 0 for key in DEFAULT_WEIGHTS}
        skill_and_interest_weights.update({"skills": 1, "interests": 1})

        for resume in (None, failed_resume):
            with self.subTest(resume=resume):
                result = recommend_internships(
                    student,
                    resume,
                    [listing],
                    skill_and_interest_weights,
                )[0]

                self.assertEqual(result["dimension_match_details"]["skills"][0]["source"], "Profile")
                self.assertEqual(result["dimension_match_details"]["interests"][0]["source"], "Profile")
                self.assertEqual(result["dimension_matches"]["skills"], ["Python"])
                self.assertEqual(result["score"], 100.0)

    def test_skill_gaps_have_no_match_source(self):
        student = SimpleNamespace(
            skills="Python",
            education_qualification=None,
            career_interests=None,
            preferred_location=None,
        )
        listing = make_internship(1, "Python Intern", "Python, SQL")

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["skill_gaps"], ["SQL"])
        self.assertEqual(
            [detail["internship_term"] for detail in result["dimension_match_details"]["skills"]],
            ["Python"],
        )
        self.assertNotIn("SQL", {
            detail["internship_term"]
            for detail in result["dimension_match_details"]["skills"]
        })

    def test_unrelated_interests_do_not_match(self):
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            career_interests="Gardening",
            preferred_location=None,
        )
        listing = make_internship(1, "Research Intern", "research")

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["dimension_scores"]["interests"], 0.0)
        self.assertEqual(result["dimension_matches"]["interests"], [])
        self.assertEqual(result["dimension_unmatched"]["interests"], ["Gardening"])
        self.assertEqual(result["dimension_match_details"]["interests"], [])

    def test_generic_data_interest_does_not_match_only_data_science_context(self):
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            career_interests="data",
            preferred_location=None,
        )
        listing = make_internship(1, "Data Science Intern", "")
        interest_only_weights = {key: 0 for key in DEFAULT_WEIGHTS}
        interest_only_weights["interests"] = 1

        result = recommend_internships(student, None, [listing], interest_only_weights)[0]

        self.assertIsNone(result["score"])
        self.assertNotIn("interests", result["dimension_matches"])
        self.assertEqual(result["dimension_unusable"]["interests"], ["data"])

    def test_generic_data_skill_is_not_a_scoreable_match_by_itself(self):
        student = SimpleNamespace(
            skills="data",
            education_qualification=None,
            career_interests=None,
            preferred_location=None,
        )
        listing = make_internship(1, "Data Science Intern", "data")
        skill_only_weights = {key: 0 for key in DEFAULT_WEIGHTS}
        skill_only_weights["skills"] = 1

        result = recommend_internships(student, None, [listing], skill_only_weights)[0]

        self.assertIsNone(result["score"])
        self.assertNotIn("skills", result["dimension_scores"])
        self.assertIn("skills", result["excluded_dimensions"])

    def test_phrase_matching_normalizes_punctuation_and_whitespace(self):
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            career_interests="  DATA-SCIENCE  ",
            preferred_location=None,
        )
        listing = make_internship(1, "Data Science Intern", "")
        interest_only_weights = {key: 0 for key in DEFAULT_WEIGHTS}
        interest_only_weights["interests"] = 1

        result = recommend_internships(student, None, [listing], interest_only_weights)[0]

        self.assertEqual(result["score"], 100.0)
        self.assertEqual(result["dimension_matches"]["interests"], ["DATA-SCIENCE"])

    def test_qualification_dimension_uses_explicit_criteria_not_description_text(self):
        student = SimpleNamespace(
            skills=None,
            education_qualification="BSc",
            career_interests=None,
            preferred_location=None,
        )
        listing = make_internship(1, "BSc Research Intern", "")

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["eligibility"], "unknown")
        self.assertIsNone(result["score"])
        self.assertIn("qualifications", result["excluded_dimensions"])
        self.assertIn(
            "No explicit internship qualification criterion",
            result["excluded_dimensions"]["qualifications"],
        )

    def test_explicit_qualification_matching_normalizes_punctuation(self):
        student = SimpleNamespace(
            skills=None,
            education_qualification=" B.Sc. ",
            career_interests=None,
            preferred_location=None,
        )
        listing = make_internship(
            1,
            "Research Intern",
            "",
            mandatory_requirements={"qualification": "BSc"},
        )
        qualification_only_weights = {key: 0 for key in DEFAULT_WEIGHTS}
        qualification_only_weights["qualifications"] = 1

        result = recommend_internships(
            student,
            None,
            [listing],
            qualification_only_weights,
        )[0]

        self.assertEqual(result["eligibility"], "eligible")
        self.assertEqual(result["score"], 100.0)
        self.assertEqual(result["dimension_matches"]["qualifications"], [" B.Sc. "])

    def test_score_normalizes_over_only_dimensions_with_usable_data(self):
        student = SimpleNamespace(
            skills="Python",
            education_qualification=None,
            career_interests=None,
            preferred_location="Pune",
        )
        listing = make_internship(
            1,
            "Python Intern",
            "Python",
            location="Delhi",
        )

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["dimension_scores"], {"skills": 1.0, "location": 0.0})
        self.assertEqual(result["score"], 88.9)
        self.assertIn("projects", result["excluded_dimensions"])
        self.assertIn("experience", result["excluded_dimensions"])


    def test_high_match_score_does_not_override_confirmed_ineligibility(self):
        student = SimpleNamespace(
            skills="Python, SQL, Tableau",
            education_qualification="BA",
            graduation_year=2026,
            career_interests=None,
            preferred_location=None,
        )
        ineligible = make_internship(
            1,
            "Analytics Intern",
            "Python, SQL, Tableau",
            mandatory_requirements={"qualification": "BSc"},
        )
        eligible = make_internship(
            2,
            "Python Intern",
            "Python",
            mandatory_requirements={"qualification": "BA"},
        )
        skill_only_weights = {key: 0 for key in DEFAULT_WEIGHTS}
        skill_only_weights["skills"] = 1

        results = recommend_internships(
            student,
            None,
            [ineligible, eligible],
            skill_only_weights,
        )

        self.assertEqual(results[0]["eligibility"], "eligible")
        self.assertEqual(results[0]["internship"].id, 2)
        self.assertEqual(results[1]["eligibility"], "ineligible")
        self.assertEqual(results[1]["score"], 100.0)

    def test_missing_soft_profile_information_is_excluded_from_score_denominator(self):
        student = SimpleNamespace(
            skills="Python",
            education_qualification=None,
            graduation_year=None,
            career_interests=None,
            preferred_location=None,
        )
        listing = make_internship(1, "Python Data Intern", "Python")

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["score"], 100.0)
        self.assertTrue(any("excluded from the match score" in note for note in result["limitations"]))
        self.assertEqual(result["eligibility"], "unknown")

    def test_match_score_is_unavailable_when_no_soft_profile_data_exists(self):
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            graduation_year=None,
            career_interests=None,
            preferred_location=None,
        )
        listing = make_internship(1, "Python Data Intern", "Python")

        result = recommend_internships(student, None, [listing])[0]

        self.assertIsNone(result["score"])
        self.assertTrue(
            any("No available profile dimensions" in note for note in result["limitations"])
        )

    def test_eligible_unknown_and_ineligible_results_are_ranked_in_that_order(self):
        student = SimpleNamespace(
            skills="Python",
            education_qualification="BSc",
            graduation_year=2026,
            career_interests=None,
            preferred_location=None,
        )
        eligible = make_internship(
            3,
            "Eligible",
            "Python",
            mandatory_requirements={"qualification": "BSc"},
        )
        unknown = make_internship(2, "Unknown", "Python")
        ineligible = make_internship(
            1,
            "Ineligible",
            "Python",
            mandatory_requirements={"qualification": "MSc"},
        )

        results = recommend_internships(student, None, [ineligible, unknown, eligible])

        self.assertEqual(
            [result["eligibility"] for result in results],
            ["eligible", "unknown", "ineligible"],
        )

    def test_existing_required_skills_are_soft_signals_not_automatic_eligibility_rules(self):
        student = SimpleNamespace(
            skills="Python",
            education_qualification=None,
            graduation_year=None,
            career_interests=None,
            preferred_location=None,
        )
        listing = make_internship(1, "Python Data Intern", "Python, SQL")

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["eligibility"], "unknown")
        self.assertEqual(result["skill_gaps"], ["SQL"])

    def test_no_required_skills_means_no_skill_gaps_are_inferred(self):
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            graduation_year=None,
            career_interests=None,
            preferred_location=None,
        )
        listing = make_internship(1, "General Intern", "")

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["skill_gaps"], [])
        self.assertEqual(result["skill_gap_status"], "insufficient")

    def test_unlabelled_general_prose_does_not_invent_student_skills(self):
        student = SimpleNamespace(
            skills=None,
            education_qualification=None,
            career_interests="I like helping people and learning new things.",
            preferred_location=None,
        )
        listing = make_internship(1, "Community Outreach Intern", "communications, event planning")

        result = recommend_internships(student, None, [listing])[0]

        self.assertEqual(result["matching_skills"], [])
        self.assertEqual(result["eligibility"], "unknown")
        self.assertIn("Deterministic", result["scoring_method"])


if __name__ == "__main__":
    unittest.main()
