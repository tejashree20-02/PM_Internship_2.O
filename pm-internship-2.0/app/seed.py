from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Internship

DEMO_INTERNSHIPS = [
    {
        "title": "Policy Research Intern",
        "organization": "Civic Futures Lab (Demo)",
        "location": "New Delhi, India",
        "sector": "Public Policy",
        "description": "Fictional demo role exploring policy research, public data, and community needs.",
        "required_skills": "research, policy analysis, writing",
    },
    {
        "title": "Climate Programs Intern",
        "organization": "Greenfield Initiative (Demo)",
        "location": "Bengaluru, India",
        "sector": "Sustainability",
        "description": "Fictional demo role supporting sample climate education and sustainability projects.",
        "required_skills": "research, communications, sustainability",
    },
    {
        "title": "Service Design Intern",
        "organization": "PeopleFirst Studio (Demo)",
        "location": "Hyderabad, India",
        "sector": "Digital Services",
        "description": "Fictional demo role mapping how people interact with digital public services.",
        "required_skills": "service design, interviews, prototyping",
    },
    {
        "title": "Regional Development Intern",
        "organization": "Rural Futures Collective (Demo)",
        "location": "Jaipur, India",
        "sector": "Regional Development",
        "description": "Fictional demo role learning how local development programs are planned and evaluated.",
        "required_skills": "field research, data collection, teamwork",
    },
    {
        "title": "Community Outreach Intern",
        "organization": "Neighbourhood Connect (Demo)",
        "location": "Bhopal, India",
        "sector": "Community Development",
        "description": "Fictional demo role preparing accessible community information and event materials.",
        "required_skills": "communications, event planning, languages",
    },
    {
        "title": "Public Health Program Intern",
        "organization": "WellSpring Research Collective (Demo)",
        "location": "Pune, India",
        "sector": "Public Health",
        "description": "Fictional demo role assisting with sample public health research and program notes.",
        "required_skills": "health research, spreadsheets, writing",
    },
    {
        "title": "Education Programs Intern",
        "organization": "Learning Bridges Lab (Demo)",
        "location": "Chennai, India",
        "sector": "Education",
        "description": "Fictional demo role helping organize learning resources and program feedback.",
        "required_skills": "education, research, communication",
    },
    {
        "title": "Urban Mobility Research Intern",
        "organization": "Better Streets Forum (Demo)",
        "location": "Mumbai, India",
        "sector": "Urban Planning",
        "description": "Fictional demo role examining sample mobility data and neighborhood access.",
        "required_skills": "urban planning, mapping, data analysis",
    },
    {
        "title": "Agriculture Innovation Intern",
        "organization": "Fieldworks Innovation Group (Demo)",
        "location": "Lucknow, India",
        "sector": "Agriculture",
        "description": "Fictional demo role exploring small-scale agricultural innovation projects.",
        "required_skills": "agriculture, research, problem solving",
    },
]


def seed_demo_internships(db: Session) -> None:
    existing_id = db.scalar(select(Internship.id).limit(1))
    if existing_id is not None:
        return

    db.add_all(
        Internship(**internship, is_demo=True)
        for internship in DEMO_INTERNSHIPS
    )
    db.commit()