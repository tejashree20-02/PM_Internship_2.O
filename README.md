# PM Internship 2.0

PM Internship 2.0 is an independent student internship portal prototype. It includes demo internship listings and student registration, login, and profile management. It is not an official government portal, and its internship listings are fictional examples.

## Deployed website

Try PM Internship 2.O online: [https://pm-internship-2-o-1.onrender.com/internships/](https://pm-internship-2-o-1.onrender.com/internships/)

## Prerequisites

- Python 3.12
- Windows Command Prompt

## Setup

From the project directory, create and activate a virtual environment in Command Prompt:

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate.bat
```

Install the dependencies:

```bat
python -m pip install -r requirements.txt
```

Create a local environment file and replace the placeholder with a random secret:

```bat
copy .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
notepad .env
```

Replace the `SESSION_SECRET` placeholder in `.env` with the generated value. Keep `.env` private and do not commit it. `SESSION_COOKIE_SECURE=false` is for local HTTP development only.

`RESUME_MAX_SIZE_MB` controls the maximum PDF size and defaults to `5` MB. The upload endpoint also caps the total multipart request at that limit plus 64 KB for form headers. Uploaded files are stored in the ignored `uploads/resumes/` directory and are only served through an authenticated owner-checking route.

Scanned-page OCR requires the separate Tesseract OCR Windows installer and matching language data. Install the Windows build (for example, the UB Mannheim installer), select English traineddata, and enable adding Tesseract to `PATH`. Verify it in CMD with `tesseract --version` and `tesseract --list-langs`; the language list must include `eng`. If it is not on `PATH`, set `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` in `.env`. Set `RESUME_OCR_LANGUAGE` to an installed language code if you use language data other than `eng`. The Python packages provide the OCR bridge and image handling, not the Tesseract engine or its language files.

## Run the development server

```bat
python -m uvicorn app.main:app --reload
```

To run the authentication tests:

```bat
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

## Import verified internship records

The CSV importer is an explicit maintenance command; app startup never imports a CSV. Prepare a CSV with these headers:

```text
title,organization,location,sector,description,required_skills,is_demo,source_url,verified_at
```

`mandatory_requirements` is an optional additional column containing a JSON object with supported `qualification`, `graduation_year`, and/or `skills` criteria. All other listed columns are required. Use `is_demo` as `true` or `false`, an absolute HTTP(S) `source_url`, and a `verified_at` date in `YYYY-MM-DD` form. Verify source information manually; the importer does not visit or scrape URLs.

Run the import from the project directory:

```bat
python -m app.import_internships path\to\verified-internships.csv
```

The importer validates the entire file before insertion, limits files to 1 MB and 500 rows, rejects malformed fields and duplicates rather than overwriting records, and commits the batch atomically. On validation or database failure, no records from that batch are imported. Existing demo records remain intact. Existing internship tables receive nullable `source_url` and `verified_at` columns additively, so existing rows are preserved.

## Internship application-status checks

The app checks listings with a `source_url` in the background, sequentially, no sooner than once per day by default. It makes one bounded request per listing per run, waits one second between requests, uses a five-second timeout and a clear user-agent, limits HTML responses to 1 MB, and does not follow redirects or attempt to bypass access controls. Non-public hosts are rejected. Only explicit open/closed wording or an application deadline with a year is considered; no status evidence, inaccessible pages, and conflicting evidence remain `uncertain`. A reachable page by itself is never treated as open.

Run a check manually from the project directory:

```bat
python -m app.check_internship_status
```

Set `INTERNSHIP_STATUS_CHECK_INTERVAL_SECONDS` in `.env` to change the automatic interval. It must be at least `3600` seconds; for example, use `604800` for a weekly check. The first scheduled run occurs after one full interval. Manual checks and scheduled checks share a database-backed lock so they do not overlap. The app additively stores `last_checked_at` and a short `status_reason` alongside each checked listing's detected `application_status`.

`INTERNSHIP_STATUS_CHECK_MAX_LISTINGS` limits each scheduled or manual run and defaults to `100`; never-checked and oldest-checked listings are selected first. Override the cap for one manual run with `python -m app.check_internship_status --max-listings 25`.

`INTERNSHIP_STATUS_CHECK_MAX_LISTINGS` limits work per scheduled or manual run and defaults to `100`. The checker prioritizes never-checked and oldest-checked source listings. The manual command also supports `--max-listings` to override the limit for one run.

## Browser verification

Use the base address printed by Uvicorn in the terminal. For the current run, the base URL is `http://127.0.0.1:8008`. If Uvicorn prints a different address or port on a later run, use that instead; the project does not detect the port automatically.

Append these paths to the base URL:

- Homepage: `/`
- Internship listings and search: `/internships`
- Registration: `/register`
- Login: `/login`
- Student dashboard (requires login): `/dashboard`
- Profile editing (requires login): `/profile/edit`
- Internship recommendations and skill learning links (requires login): `/recommendations`
- Skill Gap Learning and curated course search: `/skill-gap-learning`
- Health endpoint: `/health`

Manual checklist:

- [ ] Open the homepage and internship listings.
- [ ] Register or log in, then confirm the dashboard opens.
- [ ] Open recommendations and confirm matched skills, skills to improve, and per-skill links to the Skill Gap Learning search appear.
- [ ] Open Skill Gap Learning at `/skill-gap-learning`, search a curated skill such as SQL, and confirm multiple providers, course details, and direct links appear. Search an unlisted skill and confirm the no-resources state.
- [ ] Upload a text-based PDF from the dashboard and confirm the status changes from processing to success.
- [ ] Confirm no extracted text or OCR output appears in dashboard HTML or the status endpoint response.
- [ ] Upload an image-only PDF with Tesseract installed and confirm it completes with OCR, without showing extracted content.
- [ ] Try a blank or image-only PDF without Tesseract and confirm it reports OCR unavailable without claiming success.
- [ ] Try a corrupt PDF and confirm it remains uploaded with a safe processing-failure status.
- [ ] Upload a replacement PDF and confirm its processing status is associated with that upload.
- [ ] Log out and confirm protected pages redirect to login.
- [ ] Open the health endpoint and confirm it returns `{"status":"running"}`.

## Session security

Sessions use a signed, HTTP-only cookie with `SameSite=Lax` and a 14-day maximum age. For production, serve the app only over HTTPS and set `SESSION_COOKIE_SECURE=true`; use a strong, private `SESSION_SECRET` supplied by the deployment environment. The local SQLite database is intended for this prototype and is not a production storage setup.

At startup, SQLAlchemy creates missing tables without deleting existing tables or rows. The app additively adds extraction columns to the existing `resumes` table and eligibility, source, application-status, and status-check metadata to the existing `internships` table if missing; no destructive database reset is performed. Existing student, internship, resume metadata, and uploaded files are preserved.

Internship recommendations distinguish configured mandatory eligibility requirements from soft match-ranking signals. Startup additively adds an optional `mandatory_requirements` JSON column to existing internship tables; existing rows are preserved and remain unconfigured until requirements are explicitly recorded. The object may contain `qualification`, `graduation_year`, and `skills`; currently, missing skills are treated as not yet evidenced, not as confirmed failures. Requirements such as department, GPA/marks, availability, and mandatory location cannot be verified because the student profile does not store those fields. Listings without explicit mandatory criteria show “Needs confirmation.” This is not a complete official PM Internship Scheme eligibility check.

PyMuPDF automatically extracts selectable text after an authenticated student's PDF upload succeeds. If text is not usable, the worker uses PyMuPDF-rendered pages and Tesseract OCR, subject to page, resolution, timeout, file-size, and text limits. Text, status, and an internal error category are saved on that same resume record; only a safe status is sent to the student-facing page. Profile fields are not changed. If Tesseract or its language data is unavailable, OCR reports failure instead of claiming success. This feature does not call AI services or create recommendations. Local uploads are not a production file-storage solution; use private managed storage and deployment-specific access controls before production use.
