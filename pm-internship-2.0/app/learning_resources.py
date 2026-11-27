import re
from typing import TypedDict


class LearningResource(TypedDict):
    title: str
    provider: str
    url: str
    skill_tags: tuple[str, ...]
    resource_type: str
    cost: str
    certificate: str
    outcomes: tuple[str, ...]
    level: str
    source_type: str
    verification_status: str


LEARNING_RESOURCES: dict[str, tuple[LearningResource, ...]] = {
    "python": (
        {
            "title": "CS50's Introduction to Programming with Python",
            "provider": "Harvard University (CS50)",
            "url": "https://cs50.harvard.edu/python/",
            "skill_tags": ("Python",),
            "resource_type": "course",
            "cost": "Free course (OpenCourseWare)",
            "certificate": "Not verified",
            "outcomes": (
                "Practice Python fundamentals, including functions, variables, conditions, and loops.",
                "Work with exceptions, tests, regular expressions, classes, and files.",
            ),
            "level": "Beginner-friendly; no prior experience required",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "CS50's Introduction to Programming with Python",
            "provider": "Harvard University on edX (verified track)",
            "url": "https://www.edx.org/learn/python/harvard-university-cs50-s-introduction-to-programming-with-python",
            "skill_tags": ("Python",),
            "resource_type": "course",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Practice Python fundamentals, including functions, variables, conditions, and loops.",
                "Work with exceptions, tests, regular expressions, classes, and files.",
            ),
            "level": "Beginner-friendly; no prior experience required",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Python",
            "provider": "Kaggle Learn",
            "url": "https://www.kaggle.com/learn/python",
            "skill_tags": ("Python",),
            "resource_type": "course",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": ("Learn Python skills for data science through practical tutorials.",),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Scientific Computing with Python",
            "provider": "freeCodeCamp",
            "url": "https://www.freecodecamp.org/learn/scientific-computing-with-python/",
            "skill_tags": ("Python",),
            "resource_type": "course",
            "cost": "Free curriculum",
            "certificate": "Not verified",
            "outcomes": ("Work through freeCodeCamp's Scientific Computing with Python curriculum.",),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
    ),
    "sql": (
        {
            "title": "SQLBolt: Interactive SQL Lessons",
            "provider": "SQLBolt",
            "url": "https://sqlbolt.com/",
            "skill_tags": ("SQL",),
            "resource_type": "tutorial",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Practice SQL queries with interactive lessons and exercises.",
                "Learn to query and modify relational database tables.",
            ),
            "level": "Beginner",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Intro to SQL",
            "provider": "Kaggle Learn",
            "url": "https://www.kaggle.com/learn/intro-to-sql",
            "skill_tags": ("SQL",),
            "resource_type": "course",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": ("Learn SQL for working with databases using Google BigQuery.",),
            "level": "Beginner",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
    ),
    "excel": (
        {
            "title": "Everyday Excel, Part 1",
            "provider": "University of Colorado Boulder on Coursera",
            "url": "https://www.coursera.org/learn/everyday-excel-part-1",
            "skill_tags": ("Excel", "Spreadsheets"),
            "resource_type": "course",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Navigate worksheets, format cells, and use common formulas and functions.",
                "Sort, filter, validate, and visualize data with charts and PivotTables.",
            ),
            "level": "Beginner",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
    ),
    "data_visualization": (
        {
            "title": "Fundamentals of Visualization with Tableau",
            "provider": "University of California, Davis on Coursera",
            "url": "https://www.coursera.org/learn/data-visualization-tableau",
            "skill_tags": ("Data Visualization", "Tableau"),
            "resource_type": "course",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Explore visualization fundamentals and the Tableau interface.",
                "Prepare and import data into Tableau and create visualizations.",
            ),
            "level": "Beginner",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Data Visualization",
            "provider": "Kaggle Learn",
            "url": "https://www.kaggle.com/learn/data-visualization",
            "skill_tags": ("Data Visualization",),
            "resource_type": "course",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": ("Practice creating data visualizations with code.",),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Training for Power BI",
            "provider": "Microsoft Learn",
            "url": "https://learn.microsoft.com/en-us/training/powerplatform/power-bi/",
            "skill_tags": ("Data Visualization", "Power BI", "Business Analytics"),
            "resource_type": "course",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": ("Learn to connect to and visualize data with Power BI.",),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
    ),
    "machine_learning": (
        {
            "title": "Machine Learning Crash Course",
            "provider": "Google",
            "url": "https://developers.google.com/machine-learning/crash-course",
            "skill_tags": ("Machine Learning",),
            "resource_type": "course",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Study machine learning fundamentals with interactive visualizations and exercises.",
                "Learn regression, classification, and working with data.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Intro to Machine Learning",
            "provider": "Kaggle Learn",
            "url": "https://www.kaggle.com/learn/intro-to-machine-learning",
            "skill_tags": ("Machine Learning",),
            "resource_type": "course",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": ("Learn core machine learning ideas and build first models.",),
            "level": "Beginner",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
    ),
    "git": (
        {
            "title": "Git Tutorial",
            "provider": "Git project",
            "url": "https://git-scm.com/docs/gittutorial",
            "skill_tags": ("Git", "Version Control"),
            "resource_type": "tutorial",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Import a project into Git, record changes, and share work.",
                "Practice the basic Git workflow from the command line.",
            ),
            "level": "Beginner",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Pro Git",
            "provider": "Git project",
            "url": "https://git-scm.com/book/en/v2",
            "skill_tags": ("Git", "Version Control"),
            "resource_type": "documentation",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Learn Git concepts and workflows through a structured book.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
    ),
    "java": (
        {
            "title": "Getting Started with Java",
            "provider": "dev.java",
            "url": "https://dev.java/learn/first-steps/first-java-code/getting-started/",
            "skill_tags": ("Java", "Programming Fundamentals"),
            "resource_type": "tutorial",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Understand the elements of a Java application and compile and run a first program.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "The Java Tutorials",
            "provider": "Oracle",
            "url": "https://docs.oracle.com/javase/tutorial/",
            "skill_tags": ("Java", "Programming Fundamentals"),
            "resource_type": "tutorial",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Study Java language fundamentals and application development through lessons and examples.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13; JDK 8 tutorial",
        },
    ),
    "web_development": (
        {
            "title": "Structuring Content with HTML",
            "provider": "MDN Web Docs",
            "url": "https://developer.mozilla.org/en-US/docs/Learn_web_development/Core/Structuring_content",
            "skill_tags": ("HTML",),
            "resource_type": "tutorial",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Learn HTML document structure and use elements such as links, lists, images, and forms.",
            ),
            "level": "Beginner",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Styling Basics",
            "provider": "MDN Web Docs",
            "url": "https://developer.mozilla.org/en-US/docs/Learn_web_development/Core/Styling_basics",
            "skill_tags": ("CSS",),
            "resource_type": "tutorial",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Learn CSS syntax and apply styles to an HTML document.",
            ),
            "level": "Beginner",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Scripting",
            "provider": "MDN Web Docs",
            "url": "https://developer.mozilla.org/en-US/docs/Learn_web_development/Core/Scripting",
            "skill_tags": ("JavaScript",),
            "resource_type": "tutorial",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Learn JavaScript fundamentals and build interactive web experiences.",
            ),
            "level": "Beginner",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
    ),
    "apis": (
        {
            "title": "Overview of HTTP",
            "provider": "MDN Web Docs",
            "url": "https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Overview",
            "skill_tags": ("APIs",),
            "resource_type": "documentation",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Understand HTTP requests, responses, clients, servers, and intermediaries.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Using the Fetch API",
            "provider": "MDN Web Docs",
            "url": "https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch",
            "skill_tags": ("APIs", "JavaScript"),
            "resource_type": "tutorial",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Make HTTP requests with Fetch and configure request methods and bodies.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
    ),
    "software_development": (
        {
            "title": "CS50x: Introduction to Computer Science",
            "provider": "Harvard University (CS50)",
            "url": "https://cs50.harvard.edu/x/",
            "skill_tags": (
                "Software Development",
                "Programming Fundamentals",
                "Problem Solving",
                "Critical Thinking",
                "Python",
                "SQL",
                "HTML",
                "CSS",
                "JavaScript",
            ),
            "resource_type": "course",
            "cost": "Free OpenCourseWare",
            "certificate": "Not verified",
            "outcomes": (
                "Practice computational problem solving, algorithms, programming, and a final project.",
                "Study C, Python, SQL, HTML, CSS, and JavaScript through lectures and problem sets.",
            ),
            "level": "Introductory",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
    ),
    "data_analysis": (
        {
            "title": "Pandas",
            "provider": "Kaggle Learn",
            "url": "https://www.kaggle.com/learn/pandas",
            "skill_tags": ("Data Analysis", "Python"),
            "resource_type": "hands-on project",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Practice data manipulation with short hands-on Pandas challenges.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Data Cleaning",
            "provider": "Kaggle Learn",
            "url": "https://www.kaggle.com/learn/data-cleaning",
            "skill_tags": ("Data Analysis", "Data Cleaning"),
            "resource_type": "hands-on project",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Practice workflows for cleaning real-world, messy data.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
    ),
    "statistics": (
        {
            "title": "Introductory Statistics 2e",
            "provider": "OpenStax",
            "url": "https://openstax.org/books/introductory-statistics-2e/pages/1-introduction",
            "skill_tags": ("Statistics",),
            "resource_type": "documentation",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Learn statistical concepts, sampling methods, data summaries, and interpretation.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
    ),
    "communication": (
        {
            "title": "Public Speaking Tips",
            "provider": "Toastmasters International",
            "url": "https://www.toastmasters.org/resources/public-speaking-tips",
            "skill_tags": ("Communication", "Business Communication", "Presentation Skills"),
            "resource_type": "tutorial",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Develop speech writing, practice, delivery, and presentation skills.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Professional and Technical Writing",
            "provider": "Purdue Online Writing Lab",
            "url": "https://owl.purdue.edu/owl/subject_specific_writing/professional_technical_writing/index.html",
            "skill_tags": ("Communication", "Business Communication", "Technical Writing"),
            "resource_type": "documentation",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Explore guidance for professional and technical writing.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
    ),
    "professional_skills": (
        {
            "title": "Organizational Behavior",
            "provider": "OpenStax",
            "url": "https://openstax.org/books/organizational-behavior/pages/1-introduction",
            "skill_tags": ("Leadership", "Teamwork", "Communication"),
            "resource_type": "documentation",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Study management, employee commitment, and how people work together in organizations.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Team Playbook",
            "provider": "Atlassian",
            "url": "https://www.atlassian.com/team-playbook",
            "skill_tags": ("Teamwork", "Leadership", "Project Management"),
            "resource_type": "hands-on project",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Use structured team exercises to align goals and work through collaboration challenges.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Work Smarter, Not Harder",
            "provider": "Coursera",
            "url": "https://www.coursera.org/learn/work-smarter-not-harder",
            "skill_tags": ("Time Management", "Project Management"),
            "resource_type": "course",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Practice goal setting, prioritization, scheduling, and delegation to manage time.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and course details checked 2026-11-13",
        },
    ),
    "research": (
        {
            "title": "Conducting Research",
            "provider": "Purdue Online Writing Lab",
            "url": "https://owl.purdue.edu/owl/research_and_citation/conducting_research/index.html",
            "skill_tags": ("Research", "Research Methodology", "Critical Thinking"),
            "resource_type": "documentation",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Explore primary and secondary research methods and evaluate research sources.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Literature Reviews",
            "provider": "UNC-Chapel Hill Writing Center",
            "url": "https://writingcenter.unc.edu/tips-and-tools/literature-reviews/",
            "skill_tags": ("Research", "Literature Review", "Research Methodology"),
            "resource_type": "tutorial",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Learn to organize, summarize, and synthesize published information in a literature review.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Scientific Reports",
            "provider": "UNC-Chapel Hill Writing Center",
            "url": "https://writingcenter.unc.edu/tips-and-tools/scientific-reports/",
            "skill_tags": ("Research", "Report Writing", "Technical Writing"),
            "resource_type": "tutorial",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Learn conventional structure and content for reporting scientific research.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
    ),
    "financial_modeling": (
        {
            "title": "FP&A Modeling Pt.1 - Design",
            "provider": "Corporate Finance Institute",
            "url": "https://corporatefinanceinstitute.com/course/fpa-professional-excel-forecast-model-design/",
            "skill_tags": ("Financial Modeling", "Financial Analysis", "Excel"),
            "resource_type": "course",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Learn financial planning and analysis model design and build model navigation.",
            ),
            "level": "Beginner to advanced",
            "source_type": "curated",
            "verification_status": "URL and course details checked 2026-11-13",
        },
        {
            "title": "Reading & Analyzing a Bank's Financial Statements",
            "provider": "Corporate Finance Institute",
            "url": "https://corporatefinanceinstitute.com/course/reading-analyzing-bank-financial-statements/",
            "skill_tags": ("Financial Analysis", "Financial Modeling"),
            "resource_type": "course",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Analyze bank financial statements and ratios using examples and a practice model.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and course details checked 2026-11-13",
        },
    ),
    "business": (
        {
            "title": "Marketing Statistics Every Team Needs to Grow in 2026",
            "provider": "HubSpot",
            "url": "https://www.hubspot.com/marketing-statistics",
            "skill_tags": ("Marketing", "Market Research", "Data Analysis"),
            "resource_type": "tutorial",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Review marketing statistics and use audience and performance data to inform marketing strategy.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Product Management",
            "provider": "Atlassian",
            "url": "https://www.atlassian.com/agile/product-management",
            "skill_tags": (
                "Product Management",
                "Business Analysis",
                "Market Research",
                "Product Design",
                "Project Management",
            ),
            "resource_type": "tutorial",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Learn how product management balances customer needs, business goals, and technical feasibility.",
                "Explore customer insights, analytics, and market research in product development.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Agile Project Management",
            "provider": "Atlassian",
            "url": "https://www.atlassian.com/agile/project-management",
            "skill_tags": ("Project Management", "Business Analysis", "Teamwork"),
            "resource_type": "tutorial",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Learn iterative project planning, execution, feedback, and improvement using Agile approaches.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
    ),
    "ui_ux": (
        {
            "title": "Figma Design for Beginners",
            "provider": "Figma",
            "url": "https://help.figma.com/hc/en-us/categories/360002051613-Get-started",
            "skill_tags": ("UI/UX", "User Experience", "User Interface Design", "Figma", "Product Design"),
            "resource_type": "course",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Learn Figma Design basics through beginner-friendly learning resources and starter projects.",
            ),
            "level": "Beginner",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "User Research",
            "provider": "Interaction Design Foundation",
            "url": "https://ixdf.org/literature/topics/user-research",
            "skill_tags": ("User Research", "User Experience", "UI/UX", "Product Design"),
            "resource_type": "documentation",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Understand user research methods for learning about users' needs and informing design.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
    ),
    "environment": (
        {
            "title": "Climate Change",
            "provider": "NASA",
            "url": "https://science.nasa.gov/climate-change/",
            "skill_tags": ("Climate Change", "Environmental Analysis", "Environmental Science"),
            "resource_type": "documentation",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Explore climate evidence, Earth observations, and climate data resources.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "NASA Earth Science",
            "provider": "NASA",
            "url": "https://science.nasa.gov/earth/",
            "skill_tags": ("Environmental Analysis", "Environmental Science", "Climate Change"),
            "resource_type": "documentation",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Explore how Earth systems interact and how NASA observations support research and decisions.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
        {
            "title": "Sustainability at EPA",
            "provider": "U.S. Environmental Protection Agency",
            "url": "https://www.epa.gov/sustainability",
            "skill_tags": ("Sustainability", "Environmental Science", "Environmental Analysis"),
            "resource_type": "documentation",
            "cost": "Not verified",
            "certificate": "Not verified",
            "outcomes": (
                "Explore sustainability topics, environmental information, and related EPA resources.",
            ),
            "level": "Not verified",
            "source_type": "curated",
            "verification_status": "URL and page content checked 2026-11-13",
        },
    ),
}

_SKILL_LABELS = {
    "python": "Python",
    "sql": "SQL",
    "excel": "Excel",
    "data_visualization": "Data visualization",
    "machine_learning": "Machine learning",
    "git": "Git",
    "java": "Java",
    "web_development": "Web development",
    "apis": "APIs",
    "software_development": "Software development",
    "data_analysis": "Data analysis",
    "statistics": "Statistics",
    "communication": "Communication",
    "professional_skills": "Professional skills",
    "research": "Research",
    "financial_modeling": "Financial modeling",
    "business": "Business",
    "ui_ux": "UI/UX",
    "environment": "Environmental science",
}
_SKILL_ALIASES = {
    "python programming": "python",
    "python 3": "python",
    "python3": "python",
    "sql database": "sql",
    "structured query language": "sql",
    "microsoft excel": "excel",
    "ms excel": "excel",
    "spreadsheet": "excel",
    "spreadsheets": "excel",
    "data visualisation": "data_visualization",
    "data viz": "data_visualization",
    "machine learning": "machine_learning",
    "ml": "machine_learning",
    "git version control": "git",
    "version control": "git",
    "ui ux": "ui_ux",
    "ux": "ui_ux",
    "ux design": "ui_ux",
    "user experience": "ui_ux",
    "user experience design": "ui_ux",
    "communications": "communication",
    "communication skills": "communication",
    "business communications": "communication",
    "financial modelling": "financial_modeling",
    "ui ux design": "ui_ux",
    "user interface": "ui_ux",
    "user interface design": "ui_ux",
}
_RELATED_TOPICS = {
    "data analysis": ("data_visualization",),
    "data analytics": ("data_visualization",),
    "tableau": ("data_visualization",),
    "power bi": ("data_visualization",),
}


def _normalize(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9+#]+", value.casefold()))


def search_learning_resources(skill: str) -> list[dict[str, object]]:
    normalized_skill = _normalize(skill)
    if not normalized_skill:
        return []

    ranked_results: dict[str, tuple[int, int, dict[str, object]]] = {}
    resource_index = 0

    def add_matches(
        skill_keys: tuple[str, ...],
        priority: int,
        match_type: str,
        exact_tag: str | None = None,
    ) -> None:
        nonlocal resource_index
        for skill_key, resources in LEARNING_RESOURCES.items():
            if skill_key not in skill_keys:
                continue
            for resource in resources:
                if exact_tag and not any(
                    _normalize(tag) == exact_tag
                    for tag in resource["skill_tags"]
                ):
                    continue
                result = {
                    **resource,
                    "skill": _SKILL_LABELS[skill_key],
                    "match_type": match_type,
                }
                current = ranked_results.get(resource["url"])
                candidate = (priority, resource_index, result)
                if current is None or candidate[:2] < current[:2]:
                    ranked_results[resource["url"]] = candidate
                resource_index += 1

    exact_keys = tuple(
        skill_key
        for skill_key, resources in LEARNING_RESOURCES.items()
        if any(
            _normalize(tag) == normalized_skill
            for resource in resources
            for tag in resource["skill_tags"]
        )
    )
    add_matches(exact_keys, 0, "exact", exact_tag=normalized_skill)

    alias_key = _SKILL_ALIASES.get(normalized_skill)
    if alias_key:
        add_matches((alias_key,), 1, "alias")

    related_keys = _RELATED_TOPICS.get(normalized_skill, ())
    add_matches(related_keys, 2, "related")

    return [
        result
        for _, _, result in sorted(ranked_results.values(), key=lambda item: item[:2])
    ]
