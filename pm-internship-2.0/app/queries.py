from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Internship


def search_internships(
    db: Session,
    keyword: str = "",
    sector: str = "",
    location: str = "",
) -> list[Internship]:
    statement = select(Internship)
    cleaned_keyword = keyword.strip()

    if cleaned_keyword:
        search_term = f"%{cleaned_keyword}%"
        statement = statement.where(
            or_(
                Internship.title.ilike(search_term),
                Internship.organization.ilike(search_term),
                Internship.location.ilike(search_term),
                Internship.sector.ilike(search_term),
                Internship.required_skills.ilike(search_term),
            )
        )

    if sector:
        statement = statement.where(Internship.sector == sector)
    if location:
        statement = statement.where(Internship.location == location)

    return list(db.scalars(statement.order_by(Internship.id)))


def get_filter_options(db: Session) -> tuple[list[str], list[str]]:
    sectors = list(
        db.scalars(select(Internship.sector).distinct().order_by(Internship.sector))
    )
    locations = list(
        db.scalars(
            select(Internship.location).distinct().order_by(Internship.location)
        )
    )
    return sectors, locations