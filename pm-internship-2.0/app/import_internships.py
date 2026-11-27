import argparse
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import (
    Base,
    SessionLocal,
    engine,
    ensure_internship_eligibility_schema,
    ensure_internship_application_status_schema,
    ensure_internship_source_schema,
    ensure_internship_status_check_schema,
)
from app.models import Internship

MAX_CSV_BYTES = 1_000_000
MAX_CSV_ROWS = 500
REQUIRED_COLUMNS = {
    "title",
    "organization",
    "location",
    "sector",
    "description",
    "required_skills",
    "is_demo",
    "source_url",
    "verified_at",
}
OPTIONAL_COLUMNS = {"mandatory_requirements"}
FIELD_LIMITS = {
    "title": 150,
    "organization": 150,
    "location": 100,
    "sector": 100,
    "required_skills": 300,
}
MAX_DESCRIPTION_LENGTH = 10_000
ALLOWED_MANDATORY_REQUIREMENTS = {"qualification", "graduation_year", "skills"}


class CsvImportError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("\n".join(errors))


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def _parse_mandatory_requirements(value: str, row_number: int) -> dict[str, object] | None:
    if not value.strip():
        return None

    try:
        requirements = json.loads(value, object_pairs_hook=_unique_json_object)
    except (json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"row {row_number}: mandatory_requirements is invalid JSON ({exc})") from exc

    if not isinstance(requirements, dict):
        raise ValueError(f"row {row_number}: mandatory_requirements must be a JSON object")

    errors = []
    for key, expected in requirements.items():
        if key not in ALLOWED_MANDATORY_REQUIREMENTS:
            errors.append(f"unsupported mandatory requirement {key!r}")
        elif key == "qualification":
            values = [expected] if isinstance(expected, str) else expected
            if (
                not isinstance(values, list)
                or not values
                or any(not isinstance(item, str) or not item.strip() for item in values)
            ):
                errors.append("qualification must be a non-empty string or list of strings")
        elif key == "graduation_year":
            values = [expected] if isinstance(expected, int) and not isinstance(expected, bool) else expected
            if (
                not isinstance(values, list)
                or not values
                or any(
                    not isinstance(item, int)
                    or isinstance(item, bool)
                    or item < 1900
                    or item > 2200
                    for item in values
                )
            ):
                errors.append("graduation_year must be an integer or list of integers from 1900 to 2200")
        elif key == "skills":
            if (
                not isinstance(expected, list)
                or not expected
                or any(not isinstance(item, str) or not item.strip() for item in expected)
            ):
                errors.append("skills must be a non-empty list of strings")
    if errors:
        raise ValueError(
            f"row {row_number}: invalid mandatory_requirements: " + "; ".join(errors)
        )
    return requirements


def _parse_source_url(value: str, row_number: int) -> str:
    url = value.strip()
    if not url or len(url) > 2048 or any(character.isspace() for character in url):
        raise ValueError(f"row {row_number}: source_url must be a valid absolute HTTP(S) URL")
    try:
        parsed = urlsplit(url)
        valid = (
            parsed.scheme.lower() in {"http", "https"}
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
            and parsed.port != 0
        )
    except ValueError:
        valid = False
    if not valid:
        raise ValueError(f"row {row_number}: source_url must be a valid absolute HTTP(S) URL")
    return url


def _duplicate_key(organization: str, title: str, location: str) -> tuple[str, str, str]:
    normalize = lambda value: re.sub(r"\s+", " ", value).strip().casefold()
    return normalize(organization), normalize(title), normalize(location)


def _validate_row(row: dict[str | None, str | list[str] | None], row_number: int) -> dict[str, object]:
    errors = []
    raw: dict[str, str] = {}
    for field in REQUIRED_COLUMNS | OPTIONAL_COLUMNS:
        value = row.get(field)
        if isinstance(value, list) or value is None:
            if field in REQUIRED_COLUMNS:
                errors.append(f"row {row_number}: {field} is missing or has extra columns")
            raw[field] = ""
        else:
            raw[field] = value.strip()

    record: dict[str, object] = {}
    for field in ("title", "organization", "location", "sector", "description", "required_skills"):
        value = raw[field]
        if not value and field != "required_skills":
            errors.append(f"row {row_number}: {field} must not be blank")
        if field in FIELD_LIMITS and len(value) > FIELD_LIMITS[field]:
            errors.append(
                f"row {row_number}: {field} must be at most {FIELD_LIMITS[field]} characters"
            )
        if field == "description" and len(value) > MAX_DESCRIPTION_LENGTH:
            errors.append(
                f"row {row_number}: description must be at most "
                f"{MAX_DESCRIPTION_LENGTH} characters"
            )
        record[field] = value

    skill_items = re.split(r"[,;|\n]", raw["required_skills"])
    if raw["required_skills"] and any(not item.strip() for item in skill_items):
        errors.append(f"row {row_number}: required_skills contains an empty skill")

    demo_value = raw["is_demo"].casefold()
    if demo_value not in {"true", "false"}:
        errors.append(f"row {row_number}: is_demo must be exactly true or false")
    record["is_demo"] = demo_value == "true"

    try:
        record["mandatory_requirements"] = _parse_mandatory_requirements(
            raw["mandatory_requirements"],
            row_number,
        )
    except ValueError as exc:
        errors.append(str(exc))

    try:
        record["source_url"] = _parse_source_url(raw["source_url"], row_number)
    except ValueError as exc:
        errors.append(str(exc))

    try:
        verified_value = raw["verified_at"]
        verified_date = date.fromisoformat(verified_value)
        if verified_date.isoformat() != verified_value:
            raise ValueError("date must use YYYY-MM-DD format")
        record["verified_at"] = verified_date
    except ValueError as exc:
        errors.append(f"row {row_number}: verified_at must be a valid YYYY-MM-DD date ({exc})")

    record["row_number"] = row_number
    record["duplicate_key"] = _duplicate_key(
        str(record["organization"]),
        str(record["title"]),
        str(record["location"]),
    )
    if errors:
        raise CsvImportError(errors)
    return record


def _read_csv(csv_path: Path) -> list[dict[str, object]]:
    if csv_path.stat().st_size > MAX_CSV_BYTES:
        raise CsvImportError([f"CSV exceeds the {MAX_CSV_BYTES}-byte size limit"])

    with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file, strict=True)
        headers = reader.fieldnames or []
        if len(headers) != len(set(headers)):
            raise CsvImportError(["CSV contains duplicate column names"])
        missing = REQUIRED_COLUMNS - set(headers)
        unexpected = set(headers) - REQUIRED_COLUMNS - OPTIONAL_COLUMNS
        if missing or unexpected:
            errors = []
            if missing:
                errors.append("CSV is missing required columns: " + ", ".join(sorted(missing)))
            if unexpected:
                errors.append("CSV contains unexpected columns: " + ", ".join(sorted(unexpected)))
            raise CsvImportError(errors)

        records = []
        errors = []
        seen: dict[tuple[str, str, str], int] = {}
        try:
            for row_number, row in enumerate(reader, start=2):
                if row_number - 1 > MAX_CSV_ROWS:
                    errors.append(f"CSV exceeds the {MAX_CSV_ROWS}-row limit")
                    break
                if None in row:
                    errors.append(f"row {row_number}: row contains extra columns")
                    continue
                if not row or all(value is None or not value.strip() for value in row.values() if isinstance(value, str)):
                    continue
                try:
                    record = _validate_row(row, row_number)
                except CsvImportError as exc:
                    errors.extend(exc.errors)
                    continue
                key = record["duplicate_key"]
                if key in seen:
                    errors.append(
                        f"row {row_number}: duplicate internship details in CSV row {seen[key]}"
                    )
                else:
                    seen[key] = row_number
                records.append(record)
        except csv.Error as exc:
            errors.append(f"CSV parsing failed near row {reader.line_num}: {exc}")

    if not records and not errors:
        errors.append("CSV contains no internship rows")
    if errors:
        raise CsvImportError(errors)
    return records


def import_internships_csv(csv_path: Path, db: Session) -> int:
    records = _read_csv(csv_path)
    existing_rows = db.execute(
        select(Internship.id, Internship.organization, Internship.title, Internship.location)
    ).all()
    existing_keys = {
        _duplicate_key(organization, title, location): record_id
        for record_id, organization, title, location in existing_rows
    }
    duplicate_errors = [
        f"row {record['row_number']}: duplicates existing internship id "
        f"{existing_keys[record['duplicate_key']]}"
        for record in records
        if record["duplicate_key"] in existing_keys
    ]
    if duplicate_errors:
        raise CsvImportError(duplicate_errors)

    internships = [
        Internship(
            title=str(record["title"]),
            organization=str(record["organization"]),
            location=str(record["location"]),
            sector=str(record["sector"]),
            description=str(record["description"]),
            required_skills=str(record["required_skills"]),
            mandatory_requirements=record["mandatory_requirements"],
            source_url=str(record["source_url"]),
            verified_at=record["verified_at"],
            application_status="uncertain",
            is_demo=bool(record["is_demo"]),
        )
        for record in records
    ]
    try:
        db.add_all(internships)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise CsvImportError(
            [f"database insert failed; no rows were imported: {exc}"]
        ) from exc
    return len(internships)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate and import a CSV batch of internships into the local database."
    )
    parser.add_argument("csv_file", type=Path, help="Path to the prepared internship CSV")
    args = parser.parse_args()

    try:
        Base.metadata.create_all(bind=engine)
        ensure_internship_eligibility_schema(engine)
        ensure_internship_source_schema(engine)
        ensure_internship_application_status_schema(engine)
        ensure_internship_status_check_schema(engine)
        with SessionLocal() as db:
            imported = import_internships_csv(args.csv_file, db)
    except (CsvImportError, OSError, UnicodeError, SQLAlchemyError) as exc:
        print(f"Import failed:\n{exc}", file=sys.stderr)
        return 1

    print(f"Imported {imported} internship record(s). No websites were accessed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
