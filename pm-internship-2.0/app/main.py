import asyncio
import logging
import os
import re
import secrets
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any, Awaitable, Callable

from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from starlette.middleware.sessions import SessionMiddleware

from app.database import (
    Base,
    ensure_internship_application_status_schema,
    ensure_internship_eligibility_schema,
    ensure_internship_source_schema,
    ensure_internship_status_check_schema,
    ensure_resume_extraction_schema,
    engine,
)
from app.learning_resources import search_learning_resources
from app.models import Internship, Resume, Student
from app.queries import get_filter_options, search_internships
from app.recommendations import recommend_internships
from app.resume_jobs import process_resume_record, recover_pending_resume_jobs
from app.security import get_csrf_token, hash_password, verify_csrf_token, verify_password
from app.seed import seed_demo_internships
from app.status_checker import check_application_statuses
from app.upload_limits import UploadRequestLimitMiddleware

BASE_DIR = Path(__file__).resolve().parent.parent
LOGGER = logging.getLogger(__name__)
load_dotenv(BASE_DIR / ".env")

SESSION_SECRET = os.getenv("SESSION_SECRET", "")
if len(SESSION_SECRET) < 32 or SESSION_SECRET.startswith("replace-this-"):
    raise RuntimeError(
        "Set SESSION_SECRET to a random value of at least 32 characters in .env or the environment."
    )

SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "false").lower() in {
    "1",
    "true",
    "yes",
}
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128
SESSION_MAX_AGE = 60 * 60 * 24 * 14
UPLOAD_DIR = BASE_DIR / "uploads" / "resumes"
try:
    RESUME_MAX_SIZE_MB = int(os.getenv("RESUME_MAX_SIZE_MB", "5"))
except ValueError as exc:
    raise RuntimeError("RESUME_MAX_SIZE_MB must be a positive whole number.") from exc
if RESUME_MAX_SIZE_MB < 1:
    raise RuntimeError("RESUME_MAX_SIZE_MB must be at least 1.")
RESUME_MAX_SIZE_BYTES = RESUME_MAX_SIZE_MB * 1024 * 1024


def configured_status_check_interval() -> int:
    try:
        interval_seconds = int(
            os.getenv("INTERNSHIP_STATUS_CHECK_INTERVAL_SECONDS", "86400")
        )
    except ValueError as exc:
        raise RuntimeError(
            "INTERNSHIP_STATUS_CHECK_INTERVAL_SECONDS must be a whole number of seconds."
        ) from exc
    if interval_seconds < 3600:
        raise RuntimeError("Internship status checks must be scheduled at least one hour apart.")
    return interval_seconds


STATUS_CHECK_INTERVAL_SECONDS = configured_status_check_interval()


async def _run_status_check_schedule(
    database_sessions: sessionmaker,
    interval_seconds: float = STATUS_CHECK_INTERVAL_SECONDS,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> None:
    while True:
        await sleep(interval_seconds)
        check_task = asyncio.create_task(
            asyncio.to_thread(check_application_statuses, database_sessions)
        )
        try:
            await asyncio.shield(check_task)
        except asyncio.CancelledError:
            try:
                await check_task
            except Exception:
                LOGGER.exception("Scheduled internship status check failed during shutdown.")
            raise
        except Exception:
            LOGGER.exception("Scheduled internship status check failed.")


def create_app(
    database_engine=engine,
    session_secret: str | None = None,
    upload_dir: Path | None = None,
    resume_max_size_bytes: int | None = None,
) -> FastAPI:
    configured_secret = session_secret or SESSION_SECRET
    if len(configured_secret) < 32:
        raise ValueError("Session secret must contain at least 32 characters.")

    database_sessions = sessionmaker(
        bind=database_engine,
        autoflush=False,
        autocommit=False,
    )
    resume_upload_dir = upload_dir or UPLOAD_DIR
    max_resume_size_bytes = resume_max_size_bytes or RESUME_MAX_SIZE_BYTES
    max_resume_size_mb = max(1, (max_resume_size_bytes + 1024 * 1024 - 1) // (1024 * 1024))

    def get_application_db():
        db = database_sessions()
        try:
            yield db
        finally:
            db.close()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        Base.metadata.create_all(bind=database_engine)
        ensure_resume_extraction_schema(database_engine)
        ensure_internship_eligibility_schema(database_engine)
        ensure_internship_source_schema(database_engine)
        ensure_internship_application_status_schema(database_engine)
        ensure_internship_status_check_schema(database_engine)
        with database_sessions() as db:
            seed_demo_internships(db)
        recovery_task = asyncio.create_task(
            asyncio.to_thread(
                recover_pending_resume_jobs,
                database_sessions,
                resume_upload_dir,
                max_resume_size_bytes,
            )
        )
        status_check_task = asyncio.create_task(
            _run_status_check_schedule(
                database_sessions,
                interval_seconds=STATUS_CHECK_INTERVAL_SECONDS,
            )
        )
        try:
            yield
        finally:
            status_check_task.cancel()
            await asyncio.gather(status_check_task, return_exceptions=True)
            await asyncio.gather(recovery_task, return_exceptions=True)


    application = FastAPI(title="PM Internship 2.0", lifespan=lifespan)
    application.add_middleware(
        SessionMiddleware,
        secret_key=configured_secret,
        session_cookie="pm_internship_session",
        max_age=SESSION_MAX_AGE,
        same_site="lax",
        https_only=SESSION_COOKIE_SECURE,
    )
    application.add_middleware(
        UploadRequestLimitMiddleware,
        max_request_bytes=max_resume_size_bytes + (64 * 1024),
    )
    application.state.templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
    application.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

    def current_student(request: Request, db: Session) -> Student | None:
        student_id = request.session.get("student_id")
        if not isinstance(student_id, int):
            return None
        student = db.get(Student, student_id)
        if student is None:
            request.session.clear()
        return student

    def page_context(
        request: Request,
        db: Session,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        context = {
            "student": current_student(request, db),
            "csrf_token": get_csrf_token(request),
            "flash_message": request.session.pop("flash_message", None),
            "flash_type": request.session.pop("flash_type", "info"),
            "current_year": datetime.now().year,
        }
        if extra:
            context.update(extra)
        return context

    def render_page(
        request: Request,
        db: Session,
        template_name: str,
        extra: dict[str, Any] | None = None,
        status_code: int = 200,
    ):
        return application.state.templates.TemplateResponse(
            request=request,
            name=template_name,
            context=page_context(request, db, extra),
            status_code=status_code,
        )

    def render_student_dashboard(
        request: Request,
        db: Session,
        student: Student,
        extra: dict[str, Any] | None = None,
        status_code: int = 200,
    ):
        context = {
            "resumes": db.scalars(
                select(Resume)
                .where(Resume.student_id == student.id)
                .order_by(Resume.uploaded_at.desc())
            ).all(),
            "resume_max_size_mb": max_resume_size_mb,
        }
        if extra:
            context.update(extra)
        return render_page(request, db, "dashboard.html", context, status_code)

    def redirect_with_message(request: Request, path: str, message: str, kind: str = "info"):
        request.session["flash_message"] = message
        request.session["flash_type"] = kind
        return RedirectResponse(path, status_code=303)

    def csrf_error(request: Request, db: Session, template_name: str, extra=None):
        return render_page(
            request,
            db,
            template_name,
            {**(extra or {}), "error_message": "Your form session expired. Please try again."},
            status_code=400,
        )


    @application.get("/")
    def home(request: Request, db: Session = Depends(get_application_db)):
        return render_page(
            request,
            db,
            "index.html",
            {"internships": search_internships(db)[:3]},
        )


    @application.get("/about")
    def about(request: Request, db: Session = Depends(get_application_db)):
        return render_page(request, db, "about.html")


    @application.get("/skill-gap-learning")
    def skill_gap_learning(
        request: Request,
        skill: str = "",
        db: Session = Depends(get_application_db),
    ):
        skill_query = skill.strip()
        return render_page(
            request,
            db,
            "skill_gap_learning.html",
            {
                "skill_query": skill_query,
                "learning_resources": search_learning_resources(skill_query),
            },
        )


    @application.get("/internships")
    def internships(
        request: Request,
        keyword: str = "",
        sector: str = "",
        location: str = "",
        db: Session = Depends(get_application_db),
    ):
        sectors, locations = get_filter_options(db)
        context = {
            "internships": search_internships(db, keyword, sector, location),
            "keyword": keyword,
            "selected_sector": sector,
            "selected_location": location,
            "sectors": sectors,
            "locations": locations,
        }
        return render_page(request, db, "internships.html", context)


    @application.get("/recommendations")
    def recommendations_page(request: Request, db: Session = Depends(get_application_db)):
        student = current_student(request, db)
        if student is None:
            return redirect_with_message(
                request,
                "/login",
                "Please log in to view internship recommendations.",
            )

        resume = db.scalar(
            select(Resume)
            .where(
                Resume.student_id == student.id,
                Resume.structured_status.in_(("processed", "partial")),
            )
            .order_by(Resume.uploaded_at.desc())
            .limit(1)
        )
        internship_records = db.scalars(select(Internship).order_by(Internship.id)).all()
        return render_page(
            request,
            db,
            "recommendations.html",
            {
                "recommendations": recommend_internships(student, resume, internship_records),
                "has_resume_data": bool(resume and resume.structured_data),
            },
        )


    @application.get("/register")
    def register_page(request: Request, db: Session = Depends(get_application_db)):
        return render_page(request, db, "register.html")

    @application.post("/register")
    def register(
        request: Request,
        full_name: str = Form(""),
        email: str = Form(""),
        password: str = Form(""),
        password_confirmation: str = Form(""),
        csrf_token: str = Form(""),
        db: Session = Depends(get_application_db),
    ):
        form_values = {"full_name": full_name.strip(), "email": email.strip()}
        if not verify_csrf_token(request, csrf_token):
            return csrf_error(request, db, "register.html", {"form_values": form_values})

        normalized_email = email.strip().casefold()
        cleaned_name = " ".join(full_name.split())
        error = None
        if not cleaned_name or len(cleaned_name) > 120:
            error = "Enter your full name (up to 120 characters)."
        elif len(normalized_email) > 254 or not EMAIL_PATTERN.fullmatch(normalized_email):
            error = "Enter a valid email address."
        elif len(password) < PASSWORD_MIN_LENGTH or len(password) > PASSWORD_MAX_LENGTH:
            error = f"Choose a password between {PASSWORD_MIN_LENGTH} and {PASSWORD_MAX_LENGTH} characters."
        elif password != password_confirmation:
            error = "The password confirmation does not match."
        elif db.scalar(select(Student.id).where(Student.email == normalized_email)) is not None:
            error = "An account with this email address already exists. Please log in instead."

        if error:
            return render_page(
                request,
                db,
                "register.html",
                {"error_message": error, "form_values": form_values},
                status_code=400,
            )

        student = Student(
            full_name=cleaned_name,
            email=normalized_email,
            password_hash=hash_password(password),
        )
        db.add(student)
        try:
            db.commit()
            db.refresh(student)
        except IntegrityError:
            db.rollback()
            return render_page(
                request,
                db,
                "register.html",
                {
                    "error_message": "An account with this email address already exists. Please log in instead.",
                    "form_values": form_values,
                },
                status_code=400,
            )
        except SQLAlchemyError:
            db.rollback()
            return render_page(
                request,
                db,
                "register.html",
                {
                    "error_message": "We could not create your account. Please try again.",
                    "form_values": form_values,
                },
                status_code=500,
            )

        request.session.clear()
        request.session["student_id"] = student.id
        return redirect_with_message(request, "/dashboard", "Your account is ready.", "success")

    @application.get("/login")
    def login_page(request: Request, db: Session = Depends(get_application_db)):
        return render_page(request, db, "login.html")

    @application.post("/login")
    def login(
        request: Request,
        email: str = Form(""),
        password: str = Form(""),
        csrf_token: str = Form(""),
        db: Session = Depends(get_application_db),
    ):
        form_values = {"email": email.strip()}
        if not verify_csrf_token(request, csrf_token):
            return csrf_error(request, db, "login.html", {"form_values": form_values})

        normalized_email = email.strip().casefold()
        student = db.scalar(select(Student).where(Student.email == normalized_email))
        if not student or not verify_password(password, student.password_hash):
            return render_page(
                request,
                db,
                "login.html",
                {"error_message": "Email or password is incorrect.", "form_values": form_values},
                status_code=400,
            )

        request.session.clear()
        request.session["student_id"] = student.id
        return redirect_with_message(request, "/dashboard", "You are now logged in.", "success")

    @application.post("/logout")
    def logout(
        request: Request,
        csrf_token: str = Form(""),
    ):
        if not verify_csrf_token(request, csrf_token):
            return redirect_with_message(
                request,
                "/login",
                "Your form session expired. Please log in again.",
                "error",
            )
        if not request.session.get("student_id"):
            request.session.clear()
            return redirect_with_message(request, "/login", "You are already logged out.")
        request.session.clear()
        return redirect_with_message(request, "/login", "You are now logged out.", "success")

    @application.get("/dashboard")
    def dashboard(request: Request, db: Session = Depends(get_application_db)):
        student = current_student(request, db)
        if student is None:
            return redirect_with_message(request, "/login", "Please log in to view your dashboard.")
        return render_student_dashboard(request, db, student)

    @application.get("/resume/status")
    def resume_status(request: Request, db: Session = Depends(get_application_db)):
        student = current_student(request, db)
        if student is None:
            return JSONResponse(
                {"detail": "Please log in to view resume status."},
                status_code=401,
                headers={"Cache-Control": "no-store"},
            )

        resumes = db.scalars(
            select(Resume)
            .where(Resume.student_id == student.id)
            .order_by(Resume.uploaded_at.desc())
        ).all()
        return JSONResponse(
            {
                "resumes": [
                    {
                        "id": resume.id,
                        "status": resume.extraction_status,
                        "message": resume.extraction_message or "Resume uploaded and processing.",
                    }
                    for resume in resumes
                ]
            },
            headers={"Cache-Control": "no-store"},
        )

    @application.post("/resume/upload")
    def upload_resume(
        request: Request,
        background_tasks: BackgroundTasks,
        resume_file: UploadFile | None = File(None),
        csrf_token: str = Form(""),
        db: Session = Depends(get_application_db),
    ):
        student = current_student(request, db)
        if student is None:
            return redirect_with_message(request, "/login", "Please log in to upload a resume.")

        def render_upload_error(message: str, status_code: int):
            return render_student_dashboard(
                request,
                db,
                student,
                {"upload_error": message},
                status_code=status_code,
            )

        if not verify_csrf_token(request, csrf_token):
            return render_upload_error("Your form session expired. Please try again.", 400)
        if resume_file is None:
            return render_upload_error("Choose a PDF file to upload.", 400)

        original_filename = PurePosixPath((resume_file.filename or "").replace("\\", "/")).name
        declared_type = (resume_file.content_type or "").split(";", 1)[0].strip().lower()
        if not original_filename or Path(original_filename).suffix.lower() != ".pdf":
            return render_upload_error("Choose a file with a .pdf extension.", 400)
        if declared_type != "application/pdf":
            return render_upload_error("The uploaded file must declare PDF content type.", 400)

        if resume_file.file.read(5) != b"%PDF-":
            return render_upload_error("The file does not have a valid PDF signature.", 400)
        resume_file.file.seek(0)

        safe_original_filename = "".join(
            character for character in original_filename if character.isprintable()
        )[:255]
        stored_filename = f"{secrets.token_hex(24)}.pdf"
        destination = resume_upload_dir / stored_filename

        size_bytes = 0
        too_large = False
        saved_file_created = False
        try:
            resume_upload_dir.mkdir(parents=True, exist_ok=True)
            with destination.open("xb") as saved_file:
                saved_file_created = True
                while chunk := resume_file.file.read(64 * 1024):
                    size_bytes += len(chunk)
                    if size_bytes > max_resume_size_bytes:
                        too_large = True
                        break
                    saved_file.write(chunk)
        except OSError:
            if saved_file_created:
                destination.unlink(missing_ok=True)
            return render_upload_error("The resume could not be saved. Please try again.", 500)

        if too_large:
            destination.unlink(missing_ok=True)
            return render_upload_error(
                f"Choose a PDF no larger than {max_resume_size_mb} MB.",
                413,
            )

        resume = Resume(
            student_id=student.id,
            stored_filename=stored_filename,
            original_filename=safe_original_filename or "resume.pdf",
            content_type="application/pdf",
            size_bytes=size_bytes,
            extraction_status="queued",
            extraction_message="Resume uploaded and processing.",
        )
        db.add(resume)
        try:
            db.commit()
        except SQLAlchemyError:
            db.rollback()
            destination.unlink(missing_ok=True)
            return render_upload_error("The resume could not be saved. Please try again.", 500)

        background_tasks.add_task(
            process_resume_record,
            database_sessions,
            resume_upload_dir,
            max_resume_size_bytes,
            resume.id,
            student.id,
        )
        return RedirectResponse("/dashboard", status_code=303)

    @application.get("/resume/{resume_id}/download")
    def download_resume(
        resume_id: int,
        request: Request,
        db: Session = Depends(get_application_db),
    ):
        student = current_student(request, db)
        if student is None:
            return redirect_with_message(request, "/login", "Please log in to access your resume.")

        resume = db.scalar(
            select(Resume).where(
                Resume.id == resume_id,
                Resume.student_id == student.id,
            )
        )
        if resume is None:
            raise HTTPException(status_code=404, detail="Resume not found.")
        stored_path = (resume_upload_dir / resume.stored_filename).resolve()
        if stored_path.parent != resume_upload_dir.resolve() or not stored_path.is_file():
            raise HTTPException(status_code=404, detail="Resume file is no longer available.")
        return FileResponse(stored_path, media_type="application/pdf", filename="resume.pdf")

    @application.get("/profile/edit")
    def edit_profile_page(request: Request, db: Session = Depends(get_application_db)):
        student = current_student(request, db)
        if student is None:
            return redirect_with_message(request, "/login", "Please log in to edit your profile.")
        return render_page(request, db, "profile_edit.html")

    @application.post("/profile/edit")
    def edit_profile(
        request: Request,
        full_name: str = Form(""),
        education_qualification: str = Form(""),
        graduation_year: str = Form(""),
        skills: str = Form(""),
        career_interests: str = Form(""),
        preferred_location: str = Form(""),
        csrf_token: str = Form(""),
        db: Session = Depends(get_application_db),
    ):
        student = current_student(request, db)
        if student is None:
            return redirect_with_message(request, "/login", "Please log in to edit your profile.")

        form_values = {
            "full_name": full_name.strip(),
            "education_qualification": education_qualification.strip(),
            "graduation_year": graduation_year.strip(),
            "skills": skills.strip(),
            "career_interests": career_interests.strip(),
            "preferred_location": preferred_location.strip(),
        }
        if not verify_csrf_token(request, csrf_token):
            return csrf_error(request, db, "profile_edit.html", {"form_values": form_values})

        year = None
        error = None
        if not form_values["full_name"] or len(form_values["full_name"]) > 120:
            error = "Enter your full name (up to 120 characters)."
        elif not form_values["education_qualification"] or len(form_values["education_qualification"]) > 200:
            error = "Enter your education and qualification (up to 200 characters)."
        elif not re.fullmatch(r"[0-9]{4}", form_values["graduation_year"]):
            error = "Enter your graduation year as a four-digit year."
        else:
            year = int(form_values["graduation_year"])
            if year < 1950 or year > datetime.now().year + 10:
                error = "Enter a graduation year between 1950 and ten years from now."
        if not form_values["skills"] or len(form_values["skills"]) > 1000:
            error = error or "Enter your skills (up to 1,000 characters)."
        if not form_values["career_interests"] or len(form_values["career_interests"]) > 1000:
            error = error or "Enter your career interests (up to 1,000 characters)."
        if not form_values["preferred_location"] or len(form_values["preferred_location"]) > 120:
            error = error or "Enter your preferred location (up to 120 characters)."

        if error:
            return render_page(
                request,
                db,
                "profile_edit.html",
                {"error_message": error, "form_values": form_values},
                status_code=400,
            )

        student.full_name = " ".join(form_values["full_name"].split())
        student.education_qualification = form_values["education_qualification"]
        student.graduation_year = year
        student.skills = form_values["skills"]
        student.career_interests = form_values["career_interests"]
        student.preferred_location = form_values["preferred_location"]
        try:
            db.commit()
        except SQLAlchemyError:
            db.rollback()
            return render_page(
                request,
                db,
                "profile_edit.html",
                {
                    "error_message": "We could not save your profile. Please try again.",
                    "form_values": form_values,
                },
                status_code=500,
            )
        return redirect_with_message(request, "/dashboard", "Your profile has been updated.", "success")

    @application.get("/health")
    def health():
        return {"status": "running"}

    return application


app = create_app()