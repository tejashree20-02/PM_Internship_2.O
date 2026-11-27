import re
from dataclasses import dataclass
from datetime import datetime

STRUCTURED_SCHEMA_VERSION = 1
MAX_STRUCTURED_RECORDS_PER_SECTION = 50
MAX_EVIDENCE_CHARS = 240

SECTION_ALIASES = {
    "skills": "skills",
    "technical skills": "skills",
    "core skills": "skills",
    "education": "education",
    "education qualifications": "education",
    "education & qualifications": "education",
    "academic background": "education",
    "projects": "projects",
    "selected projects": "projects",
    "project experience": "projects",
    "experience": "work_experience",
    "work experience": "work_experience",
    "professional experience": "work_experience",
    "employment history": "work_experience",
    "certifications": "certifications",
    "certificates": "certifications",
    "licenses and certifications": "certifications",
    "career interests": "career_interests",
    "career goals": "career_interests",
    "interests": "career_interests",
}

LABEL_ALIASES = {
    "institution": {"institution", "school", "university", "college"},
    "qualification": {"qualification", "degree", "credential"},
    "field_of_study": {"field", "field of study", "major", "specialization"},
    "graduation_year": {"graduation year", "year graduated"},
    "education_dates": {"dates", "duration", "study dates"},
    "project_name": {"project", "project name", "name"},
    "project_description": {"description", "summary"},
    "technologies": {"technologies", "technology", "tech stack", "tools"},
    "organization": {"organization", "company", "employer"},
    "title": {"title", "role", "position"},
    "work_dates": {"dates", "duration", "employment dates"},
    "work_description": {"description", "responsibilities", "summary"},
    "certification_name": {"certification", "certificate", "certification name"},
    "issuer": {"issuer", "issuing organization", "awarded by"},
    "certification_date": {"date", "issued", "issue date", "year"},
}

DATE_PATTERN = re.compile(
    r"(?:19|20)\d{2}(?:\s*[-–]\s*(?:(?:19|20)\d{2}|present))?"
    r"|(?:0?[1-9]|1[0-2])/(?:19|20)\d{2}"
    r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(?:19|20)\d{2}",
    re.IGNORECASE,
)
LABEL_PATTERN = re.compile(r"^\s*([A-Za-z][A-Za-z /&-]{0,40})\s*:\s*(.*?)\s*$")
BULLET_PREFIX = re.compile(r"^\s*(?:[-*•▪◦]+|\d+[.)])\s*")


@dataclass
class StructuredExtractionResult:
    data: dict[str, list[dict[str, object]]]
    status: str
    error_category: str | None


def _normalize_heading(line: str) -> str:
    return re.sub(r"\s+", " ", line.strip().rstrip(":" )).casefold()


def _extract_sections(text: str) -> dict[str, list[str]]:
    sections = {name: [] for name in set(SECTION_ALIASES.values())}
    current_section = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        normalized = _normalize_heading(line)
        if normalized in SECTION_ALIASES:
            current_section = SECTION_ALIASES[normalized]
            continue

        match = LABEL_PATTERN.match(line)
        if match and _normalize_heading(match.group(1)) in SECTION_ALIASES:
            current_section = SECTION_ALIASES[_normalize_heading(match.group(1))]
            if match.group(2):
                sections[current_section].append(match.group(2).strip())
            continue

        if current_section and line:
            sections[current_section].append(line)

    return sections


def _labelled_value(line: str) -> tuple[str, str] | None:
    match = LABEL_PATTERN.match(line)
    if not match:
        return None
    return _normalize_heading(match.group(1)), match.group(2).strip()


def _record_blocks(lines: list[str], start_labels: set[str]) -> list[list[str]]:
    blocks = []
    current = []
    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            if current:
                blocks.append(current)
                current = []
            continue
        labelled = _labelled_value(line)
        if current and labelled and labelled[0] in start_labels:
            blocks.append(current)
            current = []
        current.append(line)
    if current:
        blocks.append(current)
    return blocks[:MAX_STRUCTURED_RECORDS_PER_SECTION]


def _values_for_block(block: list[str], accepted_fields: set[str]) -> dict[str, list[str]]:
    result = {}
    for line in block:
        labelled = _labelled_value(line)
        if not labelled:
            continue
        label, value = labelled
        if not value:
            continue
        for key in accepted_fields:
            aliases = LABEL_ALIASES[key]
            if label in aliases:
                result.setdefault(key, []).append(value[:MAX_EVIDENCE_CHARS])
                break
    return result


def _first_value(values: dict[str, list[str]], key: str) -> str | None:
    entries = values.get(key, [])
    return entries[0] if entries else None


def _valid_date(value: str | None) -> tuple[str | None, bool]:
    if value is None:
        return None, False
    if DATE_PATTERN.fullmatch(value.strip()):
        return value.strip()[:80], False
    return None, True


def _evidence(block: list[str]) -> str:
    joined = " | ".join(block)
    return joined[:MAX_EVIDENCE_CHARS]


def _labelled_record(
    block: list[str],
    field_map: dict[str, str],
    date_fields: dict[str, str] | None = None,
    required_fields: set[str] | None = None,
) -> dict[str, object] | None:
    accepted_fields = set(field_map.values()) | set((date_fields or {}).values()) | {"graduation_year"}
    values = _values_for_block(block, accepted_fields)
    uncertain = bool(
        required_fields
        and any(not _first_value(values, required_field) for required_field in required_fields)
    )
    record: dict[str, object] = {}

    for output_field, source_field in field_map.items():
        record[output_field] = _first_value(values, source_field)

    for output_field, source_field in (date_fields or {}).items():
        date_value, date_uncertain = _valid_date(_first_value(values, source_field))
        record[output_field] = date_value
        uncertain = uncertain or date_uncertain

    year_field = "graduation_year"
    raw_year = _first_value(values, year_field)
    if raw_year is None:
        record[year_field] = None
    else:
        if re.fullmatch(r"(?:19|20)\d{2}", raw_year.strip()):
            parsed_year = int(raw_year.strip())
            if 1900 <= parsed_year <= datetime.now().year + 10:
                record[year_field] = parsed_year
            else:
                record[year_field] = None
                uncertain = True
        else:
            record[year_field] = None
            uncertain = True

    useful_fields = [value for key, value in record.items() if key != "graduation_year" and value]
    if record.get("graduation_year"):
        useful_fields.append(record["graduation_year"])
    if not useful_fields:
        return None

    record.update(
        {
            "evidence_excerpt": _evidence(block),
            "page": None,
            "confidence": 0.45 if uncertain else 0.95,
            "uncertain": uncertain,
        }
    )
    return record


def _extract_labelled_records(
    lines: list[str],
    start_labels: set[str],
    field_map: dict[str, str],
    date_fields: dict[str, str] | None = None,
    required_fields: set[str] | None = None,
) -> list[dict[str, object]]:
    records = []
    for block in _record_blocks(lines, start_labels):
        record = _labelled_record(block, field_map, date_fields, required_fields)
        if record:
            records.append(record)
    return records[:MAX_STRUCTURED_RECORDS_PER_SECTION]


def _block_has_label(block: list[str], accepted_fields: set[str]) -> bool:
    accepted_labels = {
        alias
        for field in accepted_fields
        for alias in LABEL_ALIASES[field]
    }
    return any(
        labelled is not None and labelled[0] in accepted_labels
        for labelled in (_labelled_value(line) for line in block)
    )


def _record_key(record: dict[str, object], fields: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(str(record.get(field) or "").strip().casefold() for field in fields)


def _extract_education(lines: list[str]) -> list[dict[str, object]]:
    start_labels = {"institution", "university", "college", "school"}
    accepted_fields = {
        "institution",
        "qualification",
        "field_of_study",
        "education_dates",
        "graduation_year",
    }
    field_map = {
        "institution": "institution",
        "qualification": "qualification",
        "field_of_study": "field_of_study",
    }
    records = []
    seen = set()

    for block in _record_blocks(lines, start_labels):
        if _block_has_label(block, accepted_fields):
            record = _labelled_record(
                block,
                field_map,
                {"dates": "education_dates"},
                {"institution", "qualification"},
            )
            candidates = [record] if record else []
        else:
            candidates = []
            for line in block:
                qualification = BULLET_PREFIX.sub("", line).strip()
                if not qualification:
                    continue
                candidates.append(
                    {
                        "institution": None,
                        "qualification": qualification[:MAX_EVIDENCE_CHARS],
                        "field_of_study": None,
                        "dates": None,
                        "graduation_year": None,
                        "evidence_excerpt": _evidence([line]),
                        "page": None,
                        "confidence": 0.45,
                        "uncertain": True,
                    }
                )

        for record in candidates:
            key = _record_key(
                record,
                ("institution", "qualification", "field_of_study", "dates", "graduation_year"),
            )
            if key not in seen:
                seen.add(key)
                records.append(record)
            if len(records) >= MAX_STRUCTURED_RECORDS_PER_SECTION:
                return records
    return records


def _extract_projects(lines: list[str]) -> list[dict[str, object]]:
    start_labels = {"project", "project name", "name"}
    accepted_fields = {"project_name", "project_description", "technologies"}
    field_map = {
        "name": "project_name",
        "description": "project_description",
        "technologies": "technologies",
    }
    records = []
    seen = set()

    for block in _record_blocks(lines, start_labels):
        if _block_has_label(block, accepted_fields):
            record = _labelled_record(
                block,
                field_map,
                required_fields={"project_name", "project_description"},
            )
            candidates = [record] if record else []
        else:
            candidates = []
            for line in block:
                project_text = BULLET_PREFIX.sub("", line).strip()
                if not project_text:
                    continue
                parts = re.split(r"\s+[-–—]\s+", project_text, maxsplit=1)
                name = parts[0].strip() or None
                description = parts[1].strip() if len(parts) == 2 else None
                description = description or None
                if name is None and description is None:
                    continue
                uncertain = not name or not description
                candidates.append(
                    {
                        "name": name,
                        "description": description,
                        "technologies": None,
                        "evidence_excerpt": _evidence([line]),
                        "page": None,
                        "confidence": 0.45 if uncertain else 0.95,
                        "uncertain": uncertain,
                    }
                )

        for record in candidates:
            key = _record_key(record, ("name", "description", "technologies"))
            if key not in seen:
                seen.add(key)
                records.append(record)
            if len(records) >= MAX_STRUCTURED_RECORDS_PER_SECTION:
                return records
    return records


def _extract_skills(lines: list[str]) -> list[dict[str, object]]:
    records = []
    seen = set()
    for line in lines:
        evidence = line[:MAX_EVIDENCE_CHARS]
        candidates = re.split(r"[,;|]", BULLET_PREFIX.sub("", line))
        for candidate in candidates:
            name = candidate.strip().strip("•▪◦-")[:80]
            normalized = name.casefold()
            if len(name) < 2 or not any(character.isalnum() for character in name) or normalized in seen:
                continue
            seen.add(normalized)
            records.append(
                {
                    "name": name,
                    "evidence_excerpt": evidence,
                    "page": None,
                    "confidence": 0.9,
                    "uncertain": False,
                }
            )
            if len(records) >= MAX_STRUCTURED_RECORDS_PER_SECTION:
                return records
    return records


def _extract_interests(lines: list[str]) -> list[dict[str, object]]:
    records = []
    for line in lines:
        interest = BULLET_PREFIX.sub("", line).strip()
        if len(interest) < 8:
            continue
        evidence = line[:MAX_EVIDENCE_CHARS]
        records.append(
            {
                "interest": interest[:160],
                "evidence_excerpt": evidence,
                "page": None,
                "confidence": 0.85,
                "uncertain": False,
            }
        )
        if len(records) >= MAX_STRUCTURED_RECORDS_PER_SECTION:
            break
    return records


def extract_structured_resume(text: str) -> StructuredExtractionResult:
    sections = _extract_sections(text[:80_000])
    result = {
        "skills": _extract_skills(sections["skills"]),
        "education": _extract_education(sections["education"]),
        "projects": _extract_projects(sections["projects"]),
        "work_experience": _extract_labelled_records(
            sections["work_experience"],
            {"organization", "company", "employer"},
            {
                "organization": "organization",
                "title": "title",
                "description": "work_description",
            },
            {"dates": "work_dates"},
            {"organization", "title"},
        ),
        "certifications": _extract_labelled_records(
            sections["certifications"],
            {"certification", "certificate", "certification name"},
            {"name": "certification_name", "issuer": "issuer"},
            {"date": "certification_date"},
            {"certification_name", "issuer"},
        ),
        "career_interests": _extract_interests(sections["career_interests"]),
    }
    status = "processed" if any(result.values()) else "empty"
    return StructuredExtractionResult(result, status, None)
