import re
from collections.abc import Mapping, Sequence
from typing import Any
import unicodedata

from app.models import Internship, Resume, Student

DEFAULT_WEIGHTS = {
    "skills": 0.40,
    "qualifications": 0.20,
    "projects": 0.15,
    "experience": 0.15,
    "interests": 0.05,
    "location": 0.05,
}
TOKEN_PATTERN = re.compile(r"[a-z0-9][a-z0-9+#]*", re.IGNORECASE)
STOP_WORDS = {
    "and", "the", "for", "with", "from", "this", "that", "will", "your",
    "role", "intern", "internship", "demo", "fictional", "india", "in",
}
GENERIC_MATCH_TERMS = {"data", "science"}
SKILL_SYNONYM_GROUPS = {
    "python": {"python", "python programming"},
    "sql": {"sql", "sql database", "structured query language"},
    "user experience design": {
        "ui ux",
        "ux",
        "ux design",
        "user experience",
        "user experience design",
        "user interface and user experience",
    },
}
INTEREST_SYNONYM_GROUPS = {
    "research": {"research", "research engineering", "research methods"},
    "user experience design": {
        "ui ux",
        "ux",
        "ux design",
        "user experience",
        "user experience design",
        "user interface and user experience",
    },
    "data science": {"data science", "data scientist"},
}
LOCATION_ALIASES = {
    "banglore": "bangalore",
    "bangalore": "bangalore",
    "bengaluru": "bangalore",
}


def _normalized_tokens(value: str) -> list[str]:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return TOKEN_PATTERN.findall(normalized)


def _normalize_phrase(value: str) -> str:
    return " ".join(
        token for token in _normalized_tokens(value)
        if token not in STOP_WORDS
    )


def _canonical_term(value: str, synonym_groups: Mapping[str, set[str]]) -> str:
    normalized = _normalize_phrase(value)
    if not normalized:
        return ""
    for canonical, variations in synonym_groups.items():
        if normalized == canonical or normalized in variations:
            return canonical
    return normalized


def _canonical_skill(value: str) -> str:
    return _canonical_term(value, SKILL_SYNONYM_GROUPS)


def _normalize_qualification(value: str) -> str:
    return _normalize_phrase(value.replace(".", ""))


def _canonical_location(value: str) -> str:
    tokens = _normalized_tokens(value)
    tokens = [token for token in tokens if token != "india"]
    normalized = " ".join(tokens)
    return LOCATION_ALIASES.get(normalized, normalized)


def _contains_phrase(context: str, phrase: str) -> bool:
    return f" {phrase} " in f" {context} "


def _split_skills(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in re.split(r"[,;|\n]", value) if item.strip()]


def _records(data: Mapping[str, Any] | None, key: str) -> list[Mapping[str, Any]]:
    if not isinstance(data, Mapping):
        return []
    value = data.get(key, [])
    if not isinstance(value, list):
        return []
    return [entry for entry in value if isinstance(entry, Mapping)]


def _record_text(record: Mapping[str, Any], keys: Sequence[str]) -> str:
    parts = []
    for key in keys:
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            parts.append(value.strip())
        elif isinstance(value, list):
            parts.extend(str(item) for item in value if isinstance(item, str) and item.strip())
    return " ".join(parts)


def _student_values(student: Student, resume: Resume | None) -> dict[str, list[str]]:
    structured = resume.structured_data if resume and resume.structured_status in {"processed", "partial"} else None
    values = {
        "skills": _split_skills(student.skills),
        "profile_skills": _split_skills(student.skills),
        "resume_skills": [],
        "eligibility_skills": _split_skills(student.skills),
        "qualifications": [student.education_qualification] if student.education_qualification else [],
        "projects": [],
        "experience": [],
        "interests": _split_skills(student.career_interests),
        "profile_interests": _split_skills(student.career_interests),
        "resume_interests": [],
        "location": [student.preferred_location] if student.preferred_location else [],
    }

    for skill in _records(structured, "skills"):
        name = skill.get("name")
        if isinstance(name, str) and name.strip():
            values["skills"].append(name.strip())
            values["resume_skills"].append(name.strip())
            if skill.get("uncertain") is not True:
                values["eligibility_skills"].append(name.strip())
    for education in _records(structured, "education"):
        text = _record_text(
            education,
            ("qualification", "field_of_study"),
        )
        if text:
            values["qualifications"].append(text)
    for project in _records(structured, "projects"):
        text = _record_text(project, ("name", "description", "technologies"))
        if text:
            values["projects"].append(text)
    for experience in _records(structured, "work_experience"):
        text = _record_text(experience, ("organization", "title", "description"))
        if text:
            values["experience"].append(text)
    for interest in _records(structured, "career_interests"):
        text = _record_text(interest, ("interest",))
        if text:
            values["interests"].append(text)
            values["resume_interests"].append(text)

    unique_interests = []
    seen_interests = set()
    for interest in values["interests"]:
        canonical_interest = _canonical_term(interest, INTEREST_SYNONYM_GROUPS)
        if canonical_interest and canonical_interest in seen_interests:
            continue
        if canonical_interest:
            seen_interests.add(canonical_interest)
        unique_interests.append(interest)
    values["interests"] = unique_interests
    return values


def _source_label(profile_match: bool, resume_match: bool) -> str:
    if not profile_match and not resume_match:
        raise ValueError("Cannot attribute a match without matching source evidence.")
    if profile_match and resume_match:
        return "Both"
    if resume_match:
        return "Resume"
    if profile_match:
        return "Profile"
    raise ValueError("Match source attribution reached an invalid state.")


def _phrase_overlap(
    values: list[str],
    context: str,
    *,
    omit_generic_single_words: bool = False,
) -> tuple[float | None, list[str], list[str], list[str]]:
    normalized_context = f" {_normalize_phrase(context)} "
    usable_values = []
    unusable_values = []
    for value in values:
        phrase = _normalize_phrase(value)
        if not phrase:
            unusable_values.append(value.strip())
            continue
        if omit_generic_single_words and phrase in GENERIC_MATCH_TERMS:
            unusable_values.append(value.strip())
            continue
        usable_values.append((value.strip(), phrase))
    if not usable_values or not normalized_context.strip():
        return None, [], [], unusable_values

    matched = [original for original, phrase in usable_values if _contains_phrase(normalized_context, phrase)]
    unmatched = [original for original, phrase in usable_values if not _contains_phrase(normalized_context, phrase)]
    return len(matched) / len(usable_values), matched, unmatched, unusable_values


def _find_term_match(
    profile_term: str,
    internship_context: str,
    synonym_groups: Mapping[str, set[str]],
) -> tuple[str | None, str | None]:
    normalized_profile = _normalize_phrase(profile_term)
    normalized_context = f" {_normalize_phrase(internship_context)} "
    if not normalized_profile or not normalized_context.strip():
        return None, None

    canonical_profile = _canonical_term(profile_term, synonym_groups)
    variations = synonym_groups.get(canonical_profile, {normalized_profile})
    context_terms = {
        variation
        for variation in variations
        if _contains_phrase(normalized_context, variation)
    }
    if normalized_profile in context_terms:
        return normalized_profile, "direct phrase match"
    if context_terms:
        return sorted(context_terms, key=lambda term: (-len(term), term))[0], (
            f"curated synonym for {canonical_profile}"
        )
    return None, None


def _required_skills(internship: Internship) -> list[str]:
    skills = []
    seen = set()
    for skill in _split_skills(internship.required_skills):
        normalized = _canonical_skill(skill)
        if normalized and normalized not in seen:
            skills.append(skill)
            seen.add(normalized)
    return skills


def _eligibility(
    internship: Internship,
    student: Student,
    student_skills: list[str],
) -> tuple[str, str]:
    requirements = getattr(internship, "mandatory_requirements", None)
    if not isinstance(requirements, Mapping) or not requirements:
        return (
            "unknown",
            "No internship-specific mandatory requirements are configured; eligibility needs confirmation.",
        )

    confirmed_failures = []
    unresolved = []
    confirmed = []

    for requirement, expected in requirements.items():
        if requirement == "qualification":
            accepted = [expected] if isinstance(expected, str) else expected if isinstance(expected, list) else []
            accepted = [
                value.strip()
                for value in accepted
                if isinstance(value, str) and value.strip()
            ]
            actual = getattr(student, "education_qualification", None)
            if not accepted:
                unresolved.append("the qualification criterion is incomplete")
            elif not isinstance(actual, str) or not actual.strip():
                unresolved.append("student qualification information is unavailable")
            elif _normalize_qualification(actual) not in {
                _normalize_qualification(value) for value in accepted
            }:
                confirmed_failures.append("the recorded qualification does not meet the stated requirement")
            else:
                confirmed.append("qualification requirement is confirmed")
        elif requirement == "graduation_year":
            accepted_years = (
                [expected]
                if isinstance(expected, int) and not isinstance(expected, bool)
                else [
                    value
                    for value in expected
                    if isinstance(value, int) and not isinstance(value, bool)
                ]
                if isinstance(expected, list)
                else []
            )
            actual_year = getattr(student, "graduation_year", None)
            if not accepted_years:
                unresolved.append("the graduation-year criterion is incomplete")
            elif not isinstance(actual_year, int) or isinstance(actual_year, bool):
                unresolved.append("student graduation year is unavailable")
            elif actual_year not in accepted_years:
                confirmed_failures.append("the recorded graduation year does not meet the stated requirement")
            else:
                confirmed.append("graduation-year requirement is confirmed")
        elif requirement == "skills":
            required_skills = (
                [value.strip() for value in expected if isinstance(value, str) and value.strip()]
                if isinstance(expected, list)
                else []
            )
            if not required_skills:
                unresolved.append("the mandatory-skills criterion is incomplete")
                continue
            available_skills = {
                _canonical_skill(skill)
                for skill in student_skills
                if _canonical_skill(skill)
            }
            missing_evidence = [
                skill
                for skill in required_skills
                if not _canonical_skill(skill)
                or _canonical_skill(skill) not in available_skills
            ]
            if missing_evidence:
                unresolved.append(
                    "mandatory skills are not yet evidenced: " + ", ".join(missing_evidence)
                )
            else:
                confirmed.append("mandatory skills are evidenced")
        else:
            unresolved.append(
                f"the {requirement.replace('_', ' ')} requirement cannot be checked with stored student data"
            )

    if confirmed_failures:
        return "ineligible", "; ".join(confirmed_failures) + "."
    if unresolved:
        return "unknown", "; ".join(unresolved) + "."
    if confirmed:
        return "eligible", "; ".join(confirmed) + "."
    return "unknown", "Mandatory eligibility requirements need confirmation."


def _weights_with_defaults(weights: Mapping[str, float] | None) -> dict[str, float]:
    configured = dict(DEFAULT_WEIGHTS)
    if weights:
        for key, value in weights.items():
            if key in configured and isinstance(value, (int, float)) and value >= 0:
                configured[key] = float(value)
    return configured


def recommend_internships(
    student: Student,
    resume: Resume | None,
    internships: Sequence[Internship],
    weights: Mapping[str, float] | None = None,
) -> list[dict[str, Any]]:
    scoring_weights = _weights_with_defaults(weights)
    student_values = _student_values(student, resume)
    recommendations = []

    for internship in internships:
        listing_context = " ".join(
            value or ""
            for value in (
                internship.title,
                internship.sector,
                internship.description,
                internship.required_skills,
            )
        )
        context_phrase = _normalize_phrase(listing_context)
        requirements = _required_skills(internship)
        eligibility, eligibility_reason = _eligibility(
            internship,
            student,
            student_values["eligibility_skills"],
        )
        available_skills = {
            _canonical_skill(skill)
            for skill in student_values["skills"]
            if _canonical_skill(skill)
            and _normalize_phrase(skill) not in GENERIC_MATCH_TERMS
        }
        usable_requirements = [
            required
            for required in requirements
            if _canonical_skill(required)
            and _normalize_phrase(required) not in GENERIC_MATCH_TERMS
        ]
        matching_skills = [
            required
            for required in usable_requirements
            if _canonical_skill(required) in available_skills
        ]
        matched_skill_details = []
        for required in matching_skills:
            profile_term = next(
                skill
                for skill in student_values["skills"]
                if _canonical_skill(skill) == _canonical_skill(required)
            )
            direct_match = _normalize_phrase(profile_term) == _normalize_phrase(required)
            canonical_required = _canonical_skill(required)
            profile_match = any(
                _canonical_skill(skill) == canonical_required
                and _normalize_phrase(skill) not in GENERIC_MATCH_TERMS
                for skill in student_values["profile_skills"]
            )
            resume_match = any(
                _canonical_skill(skill) == canonical_required
                and _normalize_phrase(skill) not in GENERIC_MATCH_TERMS
                for skill in student_values["resume_skills"]
            )
            matched_skill_details.append(
                {
                    "profile_term": profile_term,
                    "internship_term": required,
                    "source": _source_label(profile_match, resume_match),
                    "reason": (
                        "direct normalized skill match"
                        if direct_match
                        else f"curated synonym for {_canonical_skill(required)}"
                    ),
                }
            )
        skill_gaps = [
            required for required in usable_requirements
            if _canonical_skill(required) not in available_skills
        ]
        skill_gap_status = (
            "insufficient"
            if not usable_requirements or not available_skills
            else "gaps"
            if skill_gaps
            else "none"
        )

        dimension_scores: dict[str, float] = {}
        dimension_matches: dict[str, list[str]] = {}
        dimension_unmatched: dict[str, list[str]] = {}
        dimension_unusable: dict[str, list[str]] = {}
        dimension_match_details: dict[str, list[dict[str, str]]] = {}
        excluded_dimensions: dict[str, str] = {}
        limitations = []
        mandatory_requirements = getattr(internship, "mandatory_requirements", None)
        qualification_requirement = (
            mandatory_requirements.get("qualification")
            if isinstance(mandatory_requirements, Mapping)
            else None
        )
        qualification_criteria = (
            [qualification_requirement]
            if isinstance(qualification_requirement, str)
            else qualification_requirement
            if isinstance(qualification_requirement, list)
            else []
        )
        qualification_criteria = [
            value.strip()
            for value in qualification_criteria
            if isinstance(value, str) and _normalize_qualification(value)
        ]
        for dimension in scoring_weights:
            values = student_values[dimension]
            if dimension == "skills":
                if not usable_requirements:
                    excluded_dimensions[dimension] = "Internship required skills are unavailable or unusable."
                elif not available_skills:
                    excluded_dimensions[dimension] = "Student skills are unavailable or unusable."
                else:
                    dimension_scores[dimension] = len(matching_skills) / len(usable_requirements)
                    dimension_matches[dimension] = matching_skills
                    dimension_unmatched[dimension] = skill_gaps
                    dimension_match_details[dimension] = matched_skill_details
                    if skill_gaps:
                        limitations.append("Some listed skills are not yet evidenced in available profile/resume data.")
            elif dimension == "qualifications":
                if not qualification_criteria:
                    excluded_dimensions[dimension] = (
                        "No explicit internship qualification criterion is configured."
                    )
                elif not any(_normalize_qualification(value) for value in values):
                    excluded_dimensions[dimension] = (
                        "Student qualification information is unavailable or unusable."
                    )
                else:
                    matched_qualifications = []
                    unmatched_qualifications = []
                    usable_qualifications = [
                        value for value in values if _normalize_qualification(value)
                    ]
                    normalized_criteria = [
                        _normalize_qualification(criterion)
                        for criterion in qualification_criteria
                    ]
                    for value in usable_qualifications:
                        normalized_value = _normalize_qualification(value)
                        is_match = any(
                            _contains_phrase(normalized_value, normalized_criterion)
                            or _contains_phrase(normalized_criterion, normalized_value)
                            for normalized_criterion in normalized_criteria
                        )
                        (matched_qualifications if is_match else unmatched_qualifications).append(value)
                    dimension_scores[dimension] = (
                        len(matched_qualifications) / len(usable_qualifications)
                    )
                    dimension_matches[dimension] = matched_qualifications
                    dimension_unmatched[dimension] = unmatched_qualifications
            elif dimension == "location":
                preferred_locations = [
                    (value, _canonical_location(value))
                    for value in values
                    if _canonical_location(value)
                ]
                internship_location = internship.location or ""
                canonical_internship_location = _canonical_location(internship_location)
                if not preferred_locations:
                    excluded_dimensions[dimension] = (
                        "Preferred location is unavailable or unusable."
                    )
                elif not canonical_internship_location:
                    excluded_dimensions[dimension] = (
                        "Internship location is unavailable or unusable."
                    )
                else:
                    location_match = any(
                        preferred == canonical_internship_location
                        for _, preferred in preferred_locations
                    )
                    dimension_scores[dimension] = 1.0 if location_match else 0.0
                    dimension_matches[dimension] = [internship.location] if location_match else []
                    dimension_unmatched[dimension] = (
                        []
                        if location_match
                        else [value for value, _ in preferred_locations]
                    )
            else:
                if not context_phrase:
                    excluded_dimensions[dimension] = (
                        "Internship text is unavailable or unusable."
                    )
                    continue
                if dimension == "interests":
                    matches = []
                    unmatched = []
                    unusable = []
                    match_details = []
                    for profile_term in values:
                        normalized_term = _normalize_phrase(profile_term)
                        if not normalized_term or normalized_term in GENERIC_MATCH_TERMS:
                            unusable.append(profile_term.strip())
                            continue
                        internship_term, reason = _find_term_match(
                            profile_term,
                            listing_context,
                            INTEREST_SYNONYM_GROUPS,
                        )
                        if internship_term is None:
                            unmatched.append(profile_term.strip())
                            continue
                        matches.append(profile_term.strip())
                        canonical_interest = _canonical_term(
                            profile_term,
                            INTEREST_SYNONYM_GROUPS,
                        )
                        profile_match = any(
                            _canonical_term(source_term, INTEREST_SYNONYM_GROUPS)
                            == canonical_interest
                            and _find_term_match(
                                source_term,
                                listing_context,
                                INTEREST_SYNONYM_GROUPS,
                            )[0]
                            is not None
                            for source_term in student_values["profile_interests"]
                        )
                        resume_match = any(
                            _canonical_term(source_term, INTEREST_SYNONYM_GROUPS)
                            == canonical_interest
                            and _find_term_match(
                                source_term,
                                listing_context,
                                INTEREST_SYNONYM_GROUPS,
                            )[0]
                            is not None
                            for source_term in student_values["resume_interests"]
                        )
                        match_details.append(
                            {
                                "profile_term": profile_term.strip(),
                                "internship_term": internship_term,
                                "source": _source_label(profile_match, resume_match),
                                "reason": reason or "direct phrase match",
                            }
                        )
                    score = len(matches) / (len(matches) + len(unmatched)) if matches or unmatched else None
                else:
                    score, matches, unmatched, unusable = _phrase_overlap(
                        values,
                        listing_context,
                        omit_generic_single_words=True,
                    )
                if unusable:
                    dimension_unusable[dimension] = unusable
                if score is None:
                    excluded_dimensions[dimension] = (
                        f"Student {dimension} information is unavailable or contains no usable specific terms."
                    )
                    continue
                dimension_scores[dimension] = score
                dimension_matches[dimension] = matches
                dimension_unmatched[dimension] = unmatched
                if dimension == "interests":
                    dimension_match_details[dimension] = match_details
                else:
                    dimension_match_details[dimension] = [
                        {
                            "profile_term": matched_term,
                            "internship_term": matched_term,
                            "reason": "direct phrase match",
                        }
                        for matched_term in matches
                    ]

        for dimension, reason in excluded_dimensions.items():
            if dimension == "location":
                limitations.append("Preferred or internship location is unavailable and was excluded from the match score.")
            elif dimension == "skills":
                limitations.append("Student skills or internship required skills are unavailable and were excluded from the match score.")
            else:
                limitations.append(f"{dimension.capitalize()} data is unavailable or unusable and was excluded from the match score.")

        applicable_weight = sum(
            scoring_weights[name]
            for name in dimension_scores
            if scoring_weights[name] > 0
        )
        weighted_score = sum(
            scoring_weights[name] * score
            for name, score in dimension_scores.items()
        )
        # Normalize only over dimensions with usable data and positive configured weights.
        normalized_score = (
            round((weighted_score / applicable_weight) * 100, 1)
            if applicable_weight
            else None
        )
        if not applicable_weight:
            limitations.append("No available profile dimensions could be used to calculate a match score.")
        recommendations.append(
            {
                "internship": internship,
                "score": normalized_score,
                "eligibility": eligibility,
                "eligibility_reason": eligibility_reason,
                "matching_skills": matching_skills,
                "skill_gaps": skill_gaps,
                "skill_gap_status": skill_gap_status,
                "dimension_matches": dimension_matches,
                "dimension_unmatched": dimension_unmatched,
                "dimension_unusable": dimension_unusable,
                "dimension_match_details": dimension_match_details,
                "dimension_scores": dimension_scores,
                "excluded_dimensions": excluded_dimensions,
                "limitations": sorted(set(limitations)),
                "scoring_method": (
                    "Deterministic weighted keyword overlap over available profile data; "
                    "not machine learning or an official scheme eligibility check."
                ),
            }
        )

    eligibility_order = {"eligible": 0, "unknown": 1, "ineligible": 2}
    return sorted(
        recommendations,
        key=lambda item: (
            eligibility_order[item["eligibility"]],
            -(item["score"] if item["score"] is not None else -1),
            item["internship"].id or 0,
        ),
    )
