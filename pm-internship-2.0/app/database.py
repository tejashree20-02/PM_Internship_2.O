from pathlib import Path

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import DeclarativeBase, sessionmaker

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATABASE_PATH = PROJECT_DIR / "pm_internship.db"
DATABASE_URL = f"sqlite:///{DATABASE_PATH.as_posix()}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_resume_extraction_schema(database_engine=engine) -> None:
    inspector = inspect(database_engine)
    if not inspector.has_table("resumes"):
        return

    existing_columns = {column["name"] for column in inspector.get_columns("resumes")}
    with database_engine.begin() as connection:
        if "extracted_text" not in existing_columns:
            connection.exec_driver_sql("ALTER TABLE resumes ADD COLUMN extracted_text TEXT")
        if "extraction_status" not in existing_columns:
            connection.exec_driver_sql(
                "ALTER TABLE resumes ADD COLUMN extraction_status "
                "VARCHAR(20) NOT NULL DEFAULT 'pending'"
            )
        if "extraction_message" not in existing_columns:
            connection.exec_driver_sql("ALTER TABLE resumes ADD COLUMN extraction_message TEXT")
        if "processing_error" not in existing_columns:
            connection.exec_driver_sql("ALTER TABLE resumes ADD COLUMN processing_error VARCHAR(40)")
        if "structured_data" not in existing_columns:
            connection.exec_driver_sql("ALTER TABLE resumes ADD COLUMN structured_data JSON")
        if "structured_status" not in existing_columns:
            connection.exec_driver_sql(
                "ALTER TABLE resumes ADD COLUMN structured_status "
                "VARCHAR(20) NOT NULL DEFAULT 'pending'"
            )
        if "structured_error_category" not in existing_columns:
            connection.exec_driver_sql(
                "ALTER TABLE resumes ADD COLUMN structured_error_category VARCHAR(40)"
            )
        if "structured_schema_version" not in existing_columns:
            connection.exec_driver_sql("ALTER TABLE resumes ADD COLUMN structured_schema_version INTEGER")
        if "structured_at" not in existing_columns:
            connection.exec_driver_sql("ALTER TABLE resumes ADD COLUMN structured_at DATETIME")


def ensure_internship_eligibility_schema(database_engine=engine) -> None:
    inspector = inspect(database_engine)
    if not inspector.has_table("internships"):
        return

    existing_columns = {column["name"] for column in inspector.get_columns("internships")}
    if "mandatory_requirements" not in existing_columns:
        with database_engine.begin() as connection:
            connection.exec_driver_sql(
                "ALTER TABLE internships ADD COLUMN mandatory_requirements JSON"
            )


def ensure_internship_source_schema(database_engine=engine) -> None:
    inspector = inspect(database_engine)
    if not inspector.has_table("internships"):
        return

    existing_columns = {column["name"] for column in inspector.get_columns("internships")}
    with database_engine.begin() as connection:
        if "source_url" not in existing_columns:
            connection.exec_driver_sql(
                "ALTER TABLE internships ADD COLUMN source_url VARCHAR(2048)"
            )
        if "verified_at" not in existing_columns:
            connection.exec_driver_sql(
                "ALTER TABLE internships ADD COLUMN verified_at DATE"
            )


def ensure_internship_application_status_schema(database_engine=engine) -> None:
    inspector = inspect(database_engine)
    if not inspector.has_table("internships"):
        return

    existing_columns = {column["name"] for column in inspector.get_columns("internships")}
    if "application_status" not in existing_columns:
        with database_engine.begin() as connection:
            connection.exec_driver_sql(
                "ALTER TABLE internships ADD COLUMN application_status "
                "VARCHAR(10) NOT NULL DEFAULT 'uncertain' "
                "CHECK (application_status IN ('open', 'closed', 'uncertain'))"
            )


def ensure_internship_status_check_schema(database_engine=engine) -> None:
    inspector = inspect(database_engine)
    if not inspector.has_table("internships"):
        return

    existing_columns = {column["name"] for column in inspector.get_columns("internships")}
    with database_engine.begin() as connection:
        if "last_checked_at" not in existing_columns:
            connection.exec_driver_sql(
                "ALTER TABLE internships ADD COLUMN last_checked_at DATETIME"
            )
        if "status_reason" not in existing_columns:
            connection.exec_driver_sql(
                "ALTER TABLE internships ADD COLUMN status_reason VARCHAR(240)"
            )
        connection.exec_driver_sql(
            """
            CREATE TABLE IF NOT EXISTS internship_status_check_lock (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                lease_until REAL NOT NULL DEFAULT 0,
                owner_token VARCHAR(36)
            )
            """
        )
        connection.exec_driver_sql(
            "INSERT OR IGNORE INTO internship_status_check_lock "
            "(id, lease_until, owner_token) VALUES (1, 0, NULL)"
        )
