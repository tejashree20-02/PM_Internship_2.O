import http.client
import ipaddress
import os
import queue
import re
import socket
import ssl
import threading
import time
import uuid
import math
from dataclasses import dataclass
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit
from urllib.request import Request

from sqlalchemy import select, text, update
from sqlalchemy.orm import sessionmaker

from app.models import Internship

USER_AGENT = "PM-Internship-Status-Checker/1.0 (automated listing status check)"
REQUEST_TIMEOUT_SECONDS = 5
DNS_RESOLUTION_TIMEOUT_SECONDS = 3
MAX_IN_FLIGHT_DNS_LOOKUPS = 4
MAX_RESPONSE_READ_SECONDS = 15
MAX_RESPONSE_BYTES = 1_000_000
REQUEST_DELAY_SECONDS = 1.0
DEFAULT_MAX_LISTINGS_PER_RUN = 100
LOCK_LEASE_SECONDS = 60
_RUN_LOCK = threading.Lock()
_DNS_LOOKUP_SLOTS = threading.BoundedSemaphore(MAX_IN_FLIGHT_DNS_LOOKUPS)


def configured_max_listings() -> int:
    raw_value = os.getenv("INTERNSHIP_STATUS_CHECK_MAX_LISTINGS", str(DEFAULT_MAX_LISTINGS_PER_RUN))
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ValueError("INTERNSHIP_STATUS_CHECK_MAX_LISTINGS must be a positive whole number.") from exc
    if value < 1:
        raise ValueError("INTERNSHIP_STATUS_CHECK_MAX_LISTINGS must be at least 1.")
    return value

OPEN_PATTERNS = (
    re.compile(r"\bapplications?\s+(?:are\s+)?open\b", re.IGNORECASE),
    re.compile(r"\baccepting applications\b", re.IGNORECASE),
    re.compile(r"\bapply now\b", re.IGNORECASE),
    re.compile(r"\bsubmit your application\b", re.IGNORECASE),
)
CLOSED_PATTERNS = (
    re.compile(r"\bapplications?\s+(?:are\s+)?closed\b", re.IGNORECASE),
    re.compile(r"\bapplications? have closed\b", re.IGNORECASE),
    re.compile(r"\bno longer accepting applications\b", re.IGNORECASE),
    re.compile(r"\bnot accepting applications\b", re.IGNORECASE),
    re.compile(r"\bapplication period has ended\b", re.IGNORECASE),
    re.compile(r"\bposition (?:is )?filled\b", re.IGNORECASE),
    re.compile(r"\brole (?:is )?filled\b", re.IGNORECASE),
    re.compile(r"\bjob posting has expired\b", re.IGNORECASE),
    re.compile(r"\bapplication deadline has passed\b", re.IGNORECASE),
)
DEADLINE_CONTEXT_PATTERN = re.compile(
    r"(?:application deadline|deadline|apply by|applications close|closing date)"
    r"[^.\n]{0,80}",
    re.IGNORECASE,
)
DATE_PATTERNS = (
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(
        r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
        r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|"
        r"Dec(?:ember)?)\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|"
        r"Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|"
        r"Nov(?:ember)?|Dec(?:ember)?)\s+\d{4}\b",
        re.IGNORECASE,
    ),
)
MONTH_FORMATS = ("%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y")


@dataclass(frozen=True)
class StatusAssessment:
    status: str
    reason: str


@dataclass(frozen=True)
class CheckRunResult:
    checked: int
    busy: bool = False


class _VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ignored_tags: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style", "noscript", "svg"}:
            self._ignored_tags.append(tag.lower())

    def handle_endtag(self, tag: str) -> None:
        if self._ignored_tags and tag.lower() == self._ignored_tags[-1]:
            self._ignored_tags.pop()

    def handle_data(self, data: str) -> None:
        if not self._ignored_tags:
            self.parts.append(data)


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host: str, port: int, address: str):
        super().__init__(host=host, port=port, timeout=REQUEST_TIMEOUT_SECONDS)
        self.resolved_address = address

    def connect(self):
        self.sock = socket.create_connection(
            (self.resolved_address, self.port),
            self.timeout,
            self.source_address,
        )


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, port: int, address: str):
        super().__init__(
            host=host,
            port=port,
            timeout=REQUEST_TIMEOUT_SECONDS,
            context=ssl.create_default_context(),
        )
        self.resolved_address = address

    def connect(self):
        raw_socket = socket.create_connection(
            (self.resolved_address, self.port),
            self.timeout,
            self.source_address,
        )
        self.sock = self._context.wrap_socket(raw_socket, server_hostname=self.host)


class _ConnectionResponse:
    def __init__(self, response: http.client.HTTPResponse, connection: http.client.HTTPConnection):
        self._response = response
        self._connection = connection

    def __enter__(self):
        return self._response

    def __exit__(self, exc_type, exc_value, traceback):
        self._response.close()
        self._connection.close()
        return False


def _bounded_getaddrinfo(host: str, port: int) -> tuple[list[str], str | None]:
    if not _DNS_LOOKUP_SLOTS.acquire(blocking=False):
        return [], "Source host resolution capacity is busy."

    result_queue: queue.Queue[tuple[list[str], str | None]] = queue.Queue(maxsize=1)

    def resolve():
        try:
            results = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            addresses = list(dict.fromkeys(result[4][0] for result in results))
            result_queue.put((addresses, None))
        except (OSError, ValueError):
            result_queue.put(([], "Source host could not be resolved."))
        finally:
            _DNS_LOOKUP_SLOTS.release()

    threading.Thread(target=resolve, daemon=True, name="internship-status-dns").start()
    try:
        return result_queue.get(timeout=DNS_RESOLUTION_TIMEOUT_SECONDS)
    except queue.Empty:
        return [], "Source host resolution timed out."


def _open_request(request: Request, resolved_address: str) -> _ConnectionResponse:
    parsed = urlsplit(request.full_url)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    connection_class = _PinnedHTTPSConnection if parsed.scheme == "https" else _PinnedHTTPConnection
    connection = connection_class(parsed.hostname, port, resolved_address)
    path = parsed.path or "/"
    if parsed.query:
        path += f"?{parsed.query}"
    try:
        connection.request("GET", path, headers=dict(request.header_items()))
        response = connection.getresponse()
        return _ConnectionResponse(response, connection)
    except Exception:
        connection.close()
        raise


def _read_limited_response(response) -> tuple[bytes | None, str | None]:
    deadline = time.monotonic() + MAX_RESPONSE_READ_SECONDS
    payload = bytearray()
    read_chunk = getattr(response, "read1", response.read)

    while True:
        if time.monotonic() >= deadline:
            return None, "Source response exceeded the read-time limit."
        remaining_capacity = MAX_RESPONSE_BYTES + 1 - len(payload)
        if remaining_capacity <= 0:
            return None, "Source page exceeded the response-size limit."
        chunk = read_chunk(min(64 * 1024, remaining_capacity))
        if not chunk:
            break
        payload.extend(chunk)
        if len(payload) > MAX_RESPONSE_BYTES:
            return None, "Source page exceeded the response-size limit."

    return bytes(payload), None


def _is_public_http_url(url: str) -> tuple[bool, str, list[str]]:
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return False, "Source URL is not an absolute HTTP(S) URL.", []
        if parsed.username or parsed.password:
            return False, "Source URL contains unsupported credentials.", []
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        return False, "Source URL is invalid.", []

    host = parsed.hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return False, "Source host is not publicly routable.", []

    try:
        address = ipaddress.ip_address(host)
        resolved_addresses = [str(address)]
    except ValueError:
        resolved_addresses, resolution_error = _bounded_getaddrinfo(host, port)
        if resolution_error:
            return False, resolution_error, []

    try:
        parsed_addresses = [ipaddress.ip_address(value) for value in resolved_addresses]
    except ValueError:
        return False, "Source host resolved to an invalid address.", []

    if not parsed_addresses or any(not address.is_global for address in parsed_addresses):
        return False, "Source host is not publicly routable.", []
    return True, "", resolved_addresses


def _fetch_page(url: str) -> tuple[str | None, str | None]:
    is_public, validation_reason, resolved_addresses = _is_public_http_url(url)
    if not is_public:
        return None, validation_reason

    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    try:
        with _open_request(request, resolved_addresses[0]) as response:
            status_code = getattr(response, "status", 200)
            if 300 <= status_code < 400:
                return None, "Source redirected; redirects are not followed."
            if status_code != 200:
                return None, f"Source returned HTTP {status_code}; status evidence is unavailable."
            content_type = response.headers.get_content_type()
            if content_type not in {"text/html", "application/xhtml+xml"}:
                return None, "Source did not return an HTML page."
            payload, read_error = _read_limited_response(response)
            if read_error:
                return None, read_error
            charset = response.headers.get_content_charset() or "utf-8"
            page = payload.decode(charset, errors="replace")
    except (TimeoutError, socket.timeout):
        return None, "Source request timed out."
    except (OSError, ValueError, http.client.HTTPException):
        return None, "Source page could not be reached."

    parser = _VisibleTextParser()
    parser.feed(page)
    return " ".join(" ".join(parser.parts).split()), None


def _parse_deadline_date(value: str) -> date | None:
    normalized = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", value, flags=re.IGNORECASE)
    try:
        return date.fromisoformat(normalized)
    except ValueError:
        pass
    for date_format in MONTH_FORMATS:
        try:
            return datetime.strptime(normalized, date_format).date()
        except ValueError:
            continue
    return None


def _find_deadlines(page_text: str) -> set[date]:
    deadlines: set[date] = set()
    for context_match in DEADLINE_CONTEXT_PATTERN.finditer(page_text):
        context = context_match.group(0)
        for date_pattern in DATE_PATTERNS:
            for date_match in date_pattern.finditer(context):
                parsed_date = _parse_deadline_date(date_match.group(0))
                if parsed_date is not None:
                    deadlines.add(parsed_date)
    return deadlines


def assess_application_status(page_text: str, today: date | None = None) -> StatusAssessment:
    current_date = today or datetime.now(timezone.utc).date()
    has_open_signal = any(pattern.search(page_text) for pattern in OPEN_PATTERNS)
    has_closed_signal = any(pattern.search(page_text) for pattern in CLOSED_PATTERNS)
    deadlines = _find_deadlines(page_text)
    if len(deadlines) > 1:
        return StatusAssessment(
            "uncertain",
            "Multiple application deadlines were found; the current deadline is ambiguous.",
        )
    deadline = next(iter(deadlines), None)
    deadline_passed = deadline is not None and deadline < current_date

    if has_open_signal and (has_closed_signal or deadline_passed):
        return StatusAssessment(
            "uncertain",
            "Conflicting open and closed or expired signals were found.",
        )
    if has_closed_signal:
        return StatusAssessment(
            "closed",
            "The source has explicit closed, expired, or filled-status wording.",
        )
    if deadline_passed:
        return StatusAssessment(
            "closed",
            f"The application deadline passed on {deadline.isoformat()}.",
        )
    if has_open_signal:
        if deadline is not None:
            return StatusAssessment(
                "open",
                f"The source has an explicit open signal; its deadline is {deadline.isoformat()}.",
            )
        return StatusAssessment("open", "The source has an explicit open-application signal.")
    return StatusAssessment(
        "uncertain",
        "The source page did not provide clear application-status evidence.",
    )


def _acquire_run_lock(database_sessions: sessionmaker, owner_token: str) -> bool:
    now = time.time()
    with database_sessions() as db:
        result = db.execute(
            text(
                "UPDATE internship_status_check_lock "
                "SET lease_until = :lease_until, owner_token = :owner_token "
                "WHERE id = 1 AND lease_until < :now"
            ),
            {
                "lease_until": now + LOCK_LEASE_SECONDS,
                "owner_token": owner_token,
                "now": now,
            },
        )
        db.commit()
        return result.rowcount == 1


def _renew_run_lock(
    database_sessions: sessionmaker,
    owner_token: str,
    minimum_lease_seconds: float = LOCK_LEASE_SECONDS,
) -> None:
    with database_sessions() as db:
        db.execute(
            text(
                "UPDATE internship_status_check_lock "
                "SET lease_until = :lease_until "
                "WHERE id = 1 AND owner_token = :owner_token"
            ),
            {
                "lease_until": time.time() + max(LOCK_LEASE_SECONDS, minimum_lease_seconds),
                "owner_token": owner_token,
            },
        )
        db.commit()


def _release_run_lock(database_sessions: sessionmaker, owner_token: str) -> None:
    with database_sessions() as db:
        db.execute(
            text(
                "UPDATE internship_status_check_lock "
                "SET lease_until = 0, owner_token = NULL "
                "WHERE id = 1 AND owner_token = :owner_token"
            ),
            {"owner_token": owner_token},
        )
        db.commit()


def check_application_statuses(
    database_sessions: sessionmaker,
    request_delay: float = REQUEST_DELAY_SECONDS,
    max_listings: int | None = None,
) -> CheckRunResult:
    if not math.isfinite(request_delay) or request_delay < 0:
        raise ValueError("request_delay must be a finite non-negative number")
    listing_limit = configured_max_listings() if max_listings is None else max_listings
    if listing_limit < 1:
        raise ValueError("max_listings must be at least 1")
    if not _RUN_LOCK.acquire(blocking=False):
        return CheckRunResult(checked=0, busy=True)

    owner_token = str(uuid.uuid4())
    try:
        if not _acquire_run_lock(database_sessions, owner_token):
            return CheckRunResult(checked=0, busy=True)

        with database_sessions() as db:
            listings = db.execute(
                select(Internship.id, Internship.source_url).where(
                    Internship.source_url.is_not(None),
                    Internship.source_url != "",
                ).order_by(Internship.last_checked_at.asc().nulls_first(), Internship.id)
                .limit(listing_limit)
            ).all()

        checked = 0
        for index, (internship_id, source_url) in enumerate(listings):
            page_text, fetch_reason = _fetch_page(source_url)
            if fetch_reason is None and page_text is not None:
                assessment = assess_application_status(page_text)
            else:
                assessment = StatusAssessment(
                    "uncertain",
                    fetch_reason or "Source page did not provide status evidence.",
                )

            checked_at = datetime.now(timezone.utc)
            with database_sessions() as db:
                db.execute(
                    update(Internship)
                    .where(Internship.id == internship_id)
                    .values(
                        application_status=assessment.status,
                        status_reason=assessment.reason[:240],
                        last_checked_at=checked_at,
                    )
                )
                db.commit()
            checked += 1

            if index < len(listings) - 1:
                _renew_run_lock(
                    database_sessions,
                    owner_token,
                    minimum_lease_seconds=request_delay + LOCK_LEASE_SECONDS,
                )
                if request_delay > 0:
                    time.sleep(request_delay)

        return CheckRunResult(checked=checked)
    finally:
        try:
            _release_run_lock(database_sessions, owner_token)
        finally:
            _RUN_LOCK.release()
