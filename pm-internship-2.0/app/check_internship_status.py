import argparse
import math
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.exc import SQLAlchemyError

from app.database import (
    Base,
    SessionLocal,
    engine,
    ensure_internship_application_status_schema,
    ensure_internship_eligibility_schema,
    ensure_internship_source_schema,
    ensure_internship_status_check_schema,
)
from app.status_checker import REQUEST_DELAY_SECONDS, check_application_statuses, configured_max_listings


def main() -> int:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    parser = argparse.ArgumentParser(
        description="Check internship source pages for explicit application-status evidence."
    )
    parser.add_argument(
        "--request-delay",
        type=float,
        default=REQUEST_DELAY_SECONDS,
        help="Seconds to wait between source requests (default: 1.0).",
    )
    parser.add_argument(
        "--max-listings",
        type=int,
        default=None,
        help="Maximum source URLs to check in this run (defaults to the environment setting or 100).",
    )
    args = parser.parse_args()
    if not math.isfinite(args.request_delay) or args.request_delay < 0:
        parser.error("--request-delay must be a finite non-negative number.")
    if args.max_listings is not None and args.max_listings < 1:
        parser.error("--max-listings must be at least 1.")

    try:
        Base.metadata.create_all(bind=engine)
        ensure_internship_eligibility_schema(engine)
        ensure_internship_source_schema(engine)
        ensure_internship_application_status_schema(engine)
        ensure_internship_status_check_schema(engine)
        max_listings = (
            args.max_listings
            if args.max_listings is not None
            else configured_max_listings()
        )
        result = check_application_statuses(
            SessionLocal,
            args.request_delay,
            max_listings=max_listings,
        )
    except (OSError, SQLAlchemyError, ValueError) as exc:
        print(f"Status check failed: {exc}", file=sys.stderr)
        return 1

    if result.busy:
        print("Another internship status check is already running.", file=sys.stderr)
        return 2
    print(f"Checked {result.checked} listing(s) with source URLs.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
