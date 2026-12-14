import argparse
import secrets
import asyncio
import csv
import datetime
import html
import io
import ipaddress
import json
import os
import random
import re
import socket
import sqlite3
import string
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from mcq_bank import (
    MCQ_BANK,
    analyze_code_ast,
    check_ast_sandbox_safety,
    compute_similarity_flags,
    get_candidate_mcqs,
    grade_mcqs,
)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("QA_DATA_DIR", BASE_DIR))
DB_PATH = DATA_DIR / "qa_portal.db"
SUBMISSIONS_DIR = DATA_DIR / "submissions"
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"
CERT_PATH = BASE_DIR / "cert.pem"
KEY_PATH = BASE_DIR / "key.pem"
REFERENCE_TEST_FILE = BASE_DIR / "reference_solution_tests.py"
ANSWER_KEY_MD = BASE_DIR / "ANSWER_KEY.md"

API_KEY = "raptee-qa-2026"
ADMIN_KEY = "raptee2026"
MAX_BODY_BYTES = 50 * 1024  # 50 KB strict limit
PORTAL_SCHEME = "http"
PORTAL_PORT = int(os.environ.get("PORT", "5000"))

SUBMISSIONS_DIR.mkdir(parents=True, exist_ok=True)
TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
STATIC_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Raptee.HV QA Intern Assessment Portal", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# Concurrency & transient state guards
ISOLATED_TESTS = os.environ.get("QA_TEST_MODE") == "isolated"
RUN_SEMAPHORE = asyncio.Semaphore(1 if ISOLATED_TESTS else 2)
OTA_LOCK = threading.Lock()
OTA_STATE: Dict[str, Dict[str, Any]] = {}
OTA_WINDOW_SECONDS = 8.0

# Strict allowlist regexes
RE_NAME = re.compile(r"^[A-Za-z0-9 ._-]{1,120}$")
RE_PHONE = re.compile(r"^[0-9+\- ]{7,20}$")
RE_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
RE_ROLL = re.compile(r"^[A-Za-z0-9._\-/ ]{1,60}$")
RE_CITY = re.compile(r"^[A-Za-z0-9 _-]{0,60}$")
RE_MODE = re.compile(r"^[A-Za-z0-9 _-]{1,30}$")
RE_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})?$")
RE_SESSION = re.compile(r"^[A-Za-z0-9_-]{0,80}$")
RE_DANGEROUS_HTML = re.compile(
    r"(<\s*/?\s*script\b|javascript\s*:|on[a-z]+\s*=|<\s*iframe\b|<\s*img\b|<\s*svg\b)",
    re.IGNORECASE,
)


def strip_control_chars(val: str) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", val)


def sanitize_user_text(val: str, max_len: int = 4000, reject_html_script: bool = True) -> str:
    cleaned = strip_control_chars(str(val or "")).strip()
    if len(cleaned) > max_len:
        raise ValueError(f"Input exceeds maximum length of {max_len} characters")
    if reject_html_script and RE_DANGEROUS_HTML.search(cleaned):
        raise ValueError("Disallowed HTML or script content detected")
    return html.escape(cleaned, quote=True)


# --- Pure ASGI Security Headers & 50KB Payload Guard Middleware ---
class _PayloadTooLargeError(Exception):
    pass


class SecurityAndSizeLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "GET")
        if method in ("POST", "PUT", "PATCH"):
            headers_dict = {k.lower(): v for k, v in scope.get("headers", [])}
            cl_raw = headers_dict.get(b"content-length")
            if cl_raw is not None:
                try:
                    if int(cl_raw.decode("ascii")) > MAX_BODY_BYTES:
                        resp = JSONResponse(
                            status_code=400,
                            content={"error": "Payload exceeds maximum allowed size of 50 KB"},
                        )
                        await self._send_with_headers(resp, scope, receive, send)
                        return
                except ValueError:
                    resp = JSONResponse(status_code=400, content={"error": "Invalid Content-Length header"})
                    await self._send_with_headers(resp, scope, receive, send)
                    return

        total_bytes = 0

        async def guarded_receive():
            nonlocal total_bytes
            message = await receive()
            if message["type"] == "http.request":
                total_bytes += len(message.get("body", b""))
                if total_bytes > MAX_BODY_BYTES:
                    raise _PayloadTooLargeError()
            return message

        async def send_with_security_headers(message):
            if message["type"] == "http.response.start":
                raw_headers = list(message.get("headers", []))
                sec_headers = [
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"),
                    (
                        b"content-security-policy",
                        b"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self';",
                    ),
                ]
                existing_keys = {k.lower() for k, _ in raw_headers}
                for hk, hv in sec_headers:
                    if hk not in existing_keys:
                        raw_headers.append((hk, hv))
                message = {**message, "headers": raw_headers}
            await send(message)

        try:
            await self.app(scope, guarded_receive, send_with_security_headers)
        except _PayloadTooLargeError:
            resp = JSONResponse(
                status_code=400,
                content={"error": "Payload exceeds maximum allowed size of 50 KB"},
            )
            await resp(scope, receive, send_with_security_headers)

    async def _send_with_headers(self, resp, scope, receive, send):
        async def send_sec(message):
            if message["type"] == "http.response.start":
                raw_headers = list(message.get("headers", []))
                raw_headers.extend(
                    [
                        (b"x-content-type-options", b"nosniff"),
                        (b"x-frame-options", b"DENY"),
                        (b"referrer-policy", b"no-referrer"),
                    ]
                )
                message = {**message, "headers": raw_headers}
            await send(message)

        await resp(scope, receive, send_sec)


app.add_middleware(SecurityAndSizeLimitMiddleware)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    errs = exc.errors()
    msg = errs[0].get("msg", "Invalid request payload") if errs else "Invalid request payload"
    return JSONResponse(status_code=400, content={"error": msg})


# --- SQLite Helpers ---
def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=15000;")
    return conn


def init_db() -> None:
    conn = get_db()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS bookings (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                phone TEXT NOT NULL,
                email TEXT NOT NULL,
                city TEXT NOT NULL,
                ride_mode TEXT NOT NULL,
                ride_date TEXT NOT NULL,
                source TEXT NOT NULL,
                session_id TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS submissions (
                submission_id TEXT PRIMARY KEY,
                session_id TEXT,
                candidate_name TEXT NOT NULL,
                candidate_email TEXT NOT NULL,
                candidate_roll TEXT,
                code TEXT NOT NULL,
                pytest_log TEXT NOT NULL,
                task_c_json TEXT NOT NULL,
                telemetry_json TEXT NOT NULL,
                mcq_answers_json TEXT DEFAULT '{}',
                mcq_score INTEGER DEFAULT 0,
                coding_score REAL,
                qa_score REAL,
                ast_report_json TEXT DEFAULT '{}',
                evaluator_score_a REAL,
                evaluator_score_b REAL,
                evaluator_score_c REAL,
                evaluator_notes TEXT,
                submitted_at TEXT NOT NULL
            )
            """
        )
        existing_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(submissions)").fetchall()
        }
        migrations = [
            ("mcq_answers_json", "TEXT DEFAULT '{}'"),
            ("mcq_score", "INTEGER DEFAULT 0"),
            ("coding_score", "REAL"),
            ("qa_score", "REAL"),
            ("ast_report_json", "TEXT DEFAULT '{}'"),
        ]
        for col, col_def in migrations:
            if col not in existing_cols:
                conn.execute(f"ALTER TABLE submissions ADD COLUMN {col} {col_def}")
        conn.commit()
    finally:
        conn.close()


init_db()


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def generate_booking_id(conn: sqlite3.Connection) -> str:
    chars = string.ascii_uppercase + string.digits
    for _ in range(20):
        suffix = "".join(random.choices(chars, k=4))
        bid = f"RPT-BK-{suffix}"
        row = conn.execute("SELECT 1 FROM bookings WHERE id = ?", (bid,)).fetchone()
        if not row:
            return bid
    return f"RPT-BK-{int(time.time()) % 10000:04d}"


def generate_submission_id(conn: sqlite3.Connection) -> str:
    date_part = datetime.datetime.now().strftime("%Y%m%d")
    chars = string.ascii_uppercase + string.digits
    for _ in range(20):
        suffix = "".join(random.choices(chars, k=4))
        sid = f"SUB-{date_part}-{suffix}"
        row = conn.execute(
            "SELECT 1 FROM submissions WHERE submission_id = ?", (sid,)
        ).fetchone()
        if not row:
            return sid
    return f"SUB-{date_part}-{int(time.time()) % 10000:04d}"


def get_lan_ipv4() -> str:
    # 1. Try outbound socket probe to detect primary active LAN interface
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                return ip
    except OSError:
        pass
    # 2. Fallback to hostname interface enumeration (works offline without default gateway)
    candidates = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                candidates.append(ip)
    except OSError:
        pass
    for ip in candidates:
        if ip.startswith(("192.168.", "10.", "172.")):
            return ip
    if candidates:
        return candidates[0]
    return "127.0.0.1"


def ensure_self_signed_cert(lan_ip: str) -> None:
    if CERT_PATH.exists() and KEY_PATH.exists():
        try:
            existing_cert = x509.load_pem_x509_certificate(CERT_PATH.read_bytes())
            san = existing_cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            ips = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
            if "127.0.0.1" in ips and lan_ip in ips:
                return
        except Exception:
            pass

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "IN"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Raptee.HV QA Assessment Portal"),
            x509.NameAttribute(NameOID.COMMON_NAME, "localhost"),
        ]
    )

    san_entries = [
        x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
    ]
    try:
        parsed_lan = ipaddress.ip_address(lan_ip)
        if str(parsed_lan) != "127.0.0.1":
            san_entries.append(x509.IPAddress(parsed_lan))
    except ValueError:
        pass

    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .sign(key, hashes.SHA256())
    )

    KEY_PATH.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    CERT_PATH.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


# --- Telemetry Mock Data ---
TELEMETRY_RECORDS: Dict[str, Dict[str, Any]] = {
    "RPT30IND2026001": {
        "vin": "RPT30IND2026001",
        "soc": 82,
        "mode": "Sprint",
        "speed_kmph": 48.5,
        "gps_locked": True,
        "fw_version": "2.4.1",
    },
    "RPT30IND2026002": {
        "vin": "RPT30IND2026002",
        "soc": 64,
        "mode": "Comfort",
        "speed_kmph": 0.0,
        "gps_locked": True,
        "fw_version": "2.4.1",
    },
    "RPT30BUG9999999": {
        "vin": "RPT30BUG9999999",
        "soc": 145,
        "mode": None,
        "speed_kmph": 48.5,
        "gps_locked": True,
        "fw_version": "2.4.1",
    },
}


# --- Request Models ---
def _validate_booking_fields(
    name: str,
    phone: str,
    email: str,
    city: str,
    ride_mode: str,
    ride_date: str,
    session_id: Optional[str],
) -> Dict[str, Any]:
    n = strip_control_chars(name).strip()
    p = strip_control_chars(phone).strip()
    em = strip_control_chars(email).strip()
    c = strip_control_chars(city).strip()
    rm = strip_control_chars(ride_mode).strip() or "Comfort"
    rd = strip_control_chars(ride_date).strip()
    sid = strip_control_chars(session_id or "").strip()

    if not RE_NAME.fullmatch(n):
        raise ValueError("Invalid name: only alphanumeric characters and basic punctuation allowed (1-120 chars)")
    if not RE_PHONE.fullmatch(p):
        raise ValueError("Invalid phone: expected 7-20 digits/phone characters")
    if em and (len(em) > 160 or not RE_EMAIL.fullmatch(em)):
        raise ValueError("Invalid email format")
    if not RE_CITY.fullmatch(c):
        raise ValueError("Invalid city characters")
    if not RE_MODE.fullmatch(rm):
        raise ValueError("Invalid ride_mode")
    if not RE_DATE.fullmatch(rd):
        raise ValueError("Invalid ride_date format (expected YYYY-MM-DD)")
    if not RE_SESSION.fullmatch(sid):
        raise ValueError("Invalid session_id")

    return {
        "name": html.escape(n, quote=True),
        "phone": html.escape(p, quote=True),
        "email": html.escape(em, quote=True),
        "city": html.escape(c, quote=True),
        "ride_mode": html.escape(rm, quote=True),
        "ride_date": html.escape(rd, quote=True),
        "session_id": sid or None,
    }


class BookingCreate(BaseModel):
    name: str
    phone: str
    email: str = ""
    city: str = ""
    ride_mode: str = "Comfort"
    ride_date: str = ""
    session_id: Optional[str] = None

    @field_validator("name", "phone", "email", "city", "ride_mode", "ride_date")
    @classmethod
    def check_length(cls, v: str) -> str:
        if len(v) > 300:
            raise ValueError("Field exceeds maximum allowed length")
        return v


class RunTestsRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=50000)

    @field_validator("code")
    @classmethod
    def check_code(cls, v: str) -> str:
        if "\x00" in v:
            raise ValueError("Null bytes are not allowed in code")
        return v


class ResetSessionRequest(BaseModel):
    session_id: Optional[str] = None

    @field_validator("session_id")
    @classmethod
    def check_sid(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not RE_SESSION.fullmatch(v.strip()):
            raise ValueError("Invalid session_id")
        return v.strip() if v else None


class SubmitAssessmentRequest(BaseModel):
    session_id: Optional[str] = None
    candidate_name: str = Field(..., min_length=1, max_length=120)
    candidate_email: str = Field(..., min_length=3, max_length=160)
    candidate_roll: str = Field(..., min_length=1, max_length=60)
    mcq_answers: Dict[str, str] = Field(default_factory=dict)
    code: str = Field("", max_length=50000)
    pytest_log: str = Field("", max_length=50000)
    task_c: Dict[str, Any] = Field(default_factory=dict)
    telemetry: Dict[str, Any] = Field(default_factory=dict)
    auto_submitted_violation: bool = False

    @field_validator("candidate_name")
    @classmethod
    def val_name(cls, v: str) -> str:
        s = strip_control_chars(v).strip()
        if not RE_NAME.fullmatch(s):
            raise ValueError("Candidate name contains invalid characters")
        return html.escape(s, quote=True)

    @field_validator("candidate_email")
    @classmethod
    def val_email(cls, v: str) -> str:
        s = strip_control_chars(v).strip()
        if not RE_EMAIL.fullmatch(s):
            raise ValueError("Candidate email is invalid")
        return html.escape(s, quote=True)

    @field_validator("candidate_roll")
    @classmethod
    def val_roll(cls, v: str) -> str:
        s = strip_control_chars(v).strip()
        if not RE_ROLL.fullmatch(s):
            raise ValueError("Candidate Roll Number is required and must be alphanumeric")
        return html.escape(s, quote=True)

    @field_validator("session_id")
    @classmethod
    def val_sid(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        s = v.strip()
        if not RE_SESSION.fullmatch(s):
            raise ValueError("Invalid session_id")
        return s

    @field_validator("code")
    @classmethod
    def val_code(cls, v: str) -> str:
        if "\x00" in v:
            raise ValueError("Null bytes are not allowed")
        return v


class AdminGradeRequest(BaseModel):
    submission_id: str
    coding_score: Optional[float] = None
    qa_score: Optional[float] = None
    notes: str = ""


# --- Page & Health Routes ---
@app.get("/health")
async def health_check():
    return JSONResponse(status_code=200, content={"status": "ok"})


@app.get("/", response_class=HTMLResponse)
async def serve_portal():
    index_path = TEMPLATES_DIR / "index.html"
    if not index_path.exists():
        return HTMLResponse("<h1>Portal UI missing</h1>", status_code=500)
    local_base_url = f"{PORTAL_SCHEME}://127.0.0.1:{PORTAL_PORT}"
    content = index_path.read_text(encoding="utf-8").replace("__SERVER_LOCAL_BASE_URL__", local_base_url)
    return HTMLResponse(content)


def admin_access(
    key: Optional[str] = Query(default=None),
    credentials: Optional[HTTPBasicCredentials] = Depends(HTTPBasic(auto_error=False)),
):
    password = os.environ.get("QA_ADMIN_PASSWORD")
    if password is None:
        return key
    if credentials and credentials.username == "admin" and secrets.compare_digest(
        credentials.password.encode(), password.encode()
    ):
        return ADMIN_KEY
    raise HTTPException(401, "Administrator sign-in required", headers={"WWW-Authenticate": 'Basic realm="QA Portal"'})


@app.get("/admin", response_class=HTMLResponse)
async def serve_admin(key: Optional[str] = Depends(admin_access)):
    if key != ADMIN_KEY:
        return RedirectResponse(url="/", status_code=302)
    admin_path = TEMPLATES_DIR / "admin.html"
    if not admin_path.exists():
        return HTMLResponse("<h1>Admin UI missing</h1>", status_code=500)
    return HTMLResponse(admin_path.read_text(encoding="utf-8"))


# --- Section 1: Candidate MCQ Endpoint (Strictly zero answer keys) ---
@app.get("/api/mcqs")
async def get_mcqs(session_id: str = Query(default="default")):
    clean_sid = strip_control_chars(session_id).strip()[:80]
    return JSONResponse(status_code=200, content={"questions": get_candidate_mcqs(clean_sid)})


# --- Section 2: REST API Targets ---
@app.get("/api/v1/telemetry/{vin}")
async def get_telemetry(vin: str):
    clean_vin = strip_control_chars(vin).strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", clean_vin):
        return JSONResponse(status_code=400, content={"error": "Invalid VIN format"})
    record = TELEMETRY_RECORDS.get(clean_vin)
    if not record:
        return JSONResponse(status_code=404, content={"error": "Vehicle VIN not found"})
    return JSONResponse(status_code=200, content=record)


@app.post("/api/v1/bookings")
async def create_api_booking(
    request: Request,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
):
    if x_api_key != API_KEY:
        return JSONResponse(
            status_code=401,
            content={"error": "Unauthorized: invalid or missing X-API-Key"},
        )
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "Invalid JSON body"})

    if not isinstance(payload, dict):
        return JSONResponse(status_code=400, content={"error": "JSON object expected"})

    try:
        clean = _validate_booking_fields(
            name=str(payload.get("name", "")),
            phone=str(payload.get("phone", "")),
            email=str(payload.get("email", "")),
            city=str(payload.get("city", "")),
            ride_mode=str(payload.get("ride_mode", "Comfort")),
            ride_date=str(payload.get("ride_date", "")),
            session_id=payload.get("session_id"),
        )
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})

    city = clean["city"] or "Chennai"

    conn = get_db()
    try:
        booking_id = generate_booking_id(conn)
        created_at = utc_now_iso()
        conn.execute(
            """
            INSERT INTO bookings (id, name, phone, email, city, ride_mode, ride_date, source, session_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                booking_id,
                clean["name"],
                clean["phone"],
                clean["email"],
                city,
                clean["ride_mode"],
                clean["ride_date"],
                "api",
                clean["session_id"],
                created_at,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return JSONResponse(
        status_code=201,
        content={
            "booking_id": booking_id,
            "status": "confirmed",
            "name": clean["name"],
            "phone": clean["phone"],
            "email": clean["email"],
            "city": city,
            "ride_mode": clean["ride_mode"],
            "ride_date": clean["ride_date"],
            "source": "api",
            "created_at": created_at,
        },
    )


@app.post("/api/ui/bookings")
async def create_ui_booking(payload: BookingCreate):
    """UI booking endpoint used by Section 2's booking form. Preserves intentional city validation defect."""
    try:
        clean = _validate_booking_fields(
            name=payload.name,
            phone=payload.phone,
            email=payload.email,
            city=payload.city,
            ride_mode=payload.ride_mode,
            ride_date=payload.ride_date,
            session_id=payload.session_id,
        )
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})

    # Intentional defect: unselected city becomes UNDEFINED_CITY and succeeds
    city = clean["city"] if clean["city"] else "UNDEFINED_CITY"

    conn = get_db()
    try:
        booking_id = generate_booking_id(conn)
        created_at = utc_now_iso()
        conn.execute(
            """
            INSERT INTO bookings (id, name, phone, email, city, ride_mode, ride_date, source, session_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                booking_id,
                clean["name"],
                clean["phone"],
                clean["email"],
                city,
                clean["ride_mode"],
                clean["ride_date"],
                "ui",
                clean["session_id"],
                created_at,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return JSONResponse(
        status_code=201,
        content={
            "booking_id": booking_id,
            "status": "confirmed",
            "name": clean["name"],
            "phone": clean["phone"],
            "email": clean["email"],
            "city": city,
            "ride_mode": clean["ride_mode"],
            "ride_date": clean["ride_date"],
            "source": "ui",
            "created_at": created_at,
        },
    )


@app.get("/api/v1/bookings/{booking_id}")
async def get_booking(booking_id: str):
    clean_id = strip_control_chars(booking_id).strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", clean_id):
        return JSONResponse(status_code=400, content={"error": "Invalid booking_id format"})
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT id, name, phone, email, city, ride_mode, ride_date, source, created_at FROM bookings WHERE id = ?",
            (clean_id,),
        ).fetchone()
    finally:
        conn.close()

    if not row:
        return JSONResponse(status_code=404, content={"error": "Booking not found"})

    return JSONResponse(
        status_code=200,
        content={
            "booking_id": row["id"],
            "name": row["name"],
            "phone": row["phone"],
            "email": row["email"],
            "city": row["city"],
            "ride_mode": row["ride_mode"],
            "ride_date": row["ride_date"],
            "source": row["source"],
            "created_at": row["created_at"],
        },
    )


@app.get("/api/v1/ota/status")
async def get_ota_status(request: Request):
    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()

    with OTA_LOCK:
        entry = OTA_STATE.get(client_ip)
        if not entry or (now - entry["last_ts"]) > OTA_WINDOW_SECONDS:
            OTA_STATE[client_ip] = {"last_ts": now, "count": 1}
            return JSONResponse(
                status_code=503,
                content={
                    "error": "OTA service temporarily unavailable, please retry",
                    "retry_after_ms": 300,
                },
            )
        entry["last_ts"] = now
        entry["count"] += 1

    return JSONResponse(
        status_code=200,
        content={"ota_ready": True, "target_fw": "2.5.0"},
    )


# --- Candidate Runner & Session Endpoints ---
@app.post("/api/reset-session")
async def reset_session(request: Request, payload: ResetSessionRequest):
    client_ip = request.client.host if request.client else "unknown"
    with OTA_LOCK:
        OTA_STATE.pop(client_ip, None)

    deleted_count = 0
    if payload.session_id:
        conn = get_db()
        try:
            cur = conn.execute(
                "DELETE FROM bookings WHERE session_id = ?", (payload.session_id,)
            )
            deleted_count = cur.rowcount
            conn.commit()
        finally:
            conn.close()

    return {"status": "ok", "cleared_bookings": deleted_count}


def _kill_process_tree(proc: subprocess.Popen) -> None:
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
            )
        else:
            proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _run_pytest_sync(code: str, filename: str = "test_assessment.py") -> Dict[str, Any]:
    if os.environ.get("QA_TEST_MODE") == "target":
        raise HTTPException(403, "Test execution unavailable on the exercise target")
    if ISOLATED_TESTS:
        result = subprocess.run(
            ["sudo", "-n", "/usr/local/sbin/qa-isolated-test"],
            input=code, capture_output=True, text=True, encoding="utf-8", timeout=100,
        )
        if result.returncode:
            raise HTTPException(503, "Test worker unavailable")
        return json.loads(result.stdout)
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="qa_run_") as tmpdir:
        tmp_path = Path(tmpdir)
        test_file = tmp_path / filename
        test_file.write_text(code, encoding="utf-8")

        env: Dict[str, str] = {}
        for key in (
            "PATH",
            "SYSTEMROOT",
            "COMSPEC",
            "TEMP",
            "TMP",
            "LOCALAPPDATA",
            "USERPROFILE",
            "HOME",
            "PLAYWRIGHT_BROWSERS_PATH",
            "WINDIR",
        ):
            val = os.environ.get(key)
            if val:
                env[key] = val
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PORTAL_BASE_URL"] = f"{PORTAL_SCHEME}://127.0.0.1:{PORTAL_PORT}"

        cmd = [
            sys.executable,
            "-m",
            "pytest",
            str(test_file),
            "-v",
            "--tb=short",
            "-p",
            "no:cacheprovider",
        ]

        proc = subprocess.Popen(
            cmd,
            cwd=tmpdir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        timed_out = False
        try:
            stdout, stderr = proc.communicate(timeout=20)
            returncode = proc.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_process_tree(proc)
            try:
                stdout, stderr = proc.communicate(timeout=3)
            except Exception:
                stdout, stderr = "", ""
            stderr = (stderr or "") + "\n[EXECUTION TERMINATED: Hard 20-second timeout exceeded.]\n"
            returncode = -1

    duration_ms = int((time.monotonic() - start) * 1000)
    return {
        "stdout": stdout or "",
        "stderr": stderr or "",
        "returncode": returncode,
        "timed_out": timed_out,
        "duration_ms": duration_ms,
    }


@app.post("/api/run-tests")
async def run_tests(payload: RunTestsRequest):
    safe, reason = check_ast_sandbox_safety(payload.code)
    if not safe:
        return JSONResponse(
            status_code=200,
            content={
                "stdout": "",
                "stderr": f"[SANDBOX SECURITY] {reason}\n",
                "returncode": 1,
                "timed_out": False,
                "duration_ms": 0,
            },
        )
    async with RUN_SEMAPHORE:
        result = await asyncio.to_thread(_run_pytest_sync, payload.code, "test_assessment.py")
    # Candidate sees ONLY raw pytest output & execution status (no scores or AST checks)
    return JSONResponse(status_code=200, content=result)


@app.post("/api/submit")
async def submit_assessment(payload: SubmitAssessmentRequest):
    raw_tc = payload.task_c if isinstance(payload.task_c, dict) else {}
    raw_bug = raw_tc.get("bug_report") if isinstance(raw_tc.get("bug_report"), dict) else {}
    try:
        sanitized_task_c = {
            "tc_positive": sanitize_user_text(raw_tc.get("tc_positive", ""), 4000),
            "tc_boundary": sanitize_user_text(raw_tc.get("tc_boundary", ""), 4000),
            "tc_negative": sanitize_user_text(raw_tc.get("tc_negative", ""), 4000),
            "bug_report": {
                "title": sanitize_user_text(raw_bug.get("title", ""), 300),
                "severity": sanitize_user_text(raw_bug.get("severity", ""), 100),
                "steps": sanitize_user_text(raw_bug.get("steps", ""), 4000),
                "expected": sanitize_user_text(raw_bug.get("expected", ""), 2000),
                "actual": sanitize_user_text(raw_bug.get("actual", ""), 2000),
            },
        }
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})

    raw_tel = payload.telemetry if isinstance(payload.telemetry, dict) else {}
    violation_events = [
        {
            "count": int(ev.get("count", 0) or 0),
            "reason": strip_control_chars(str(ev.get("reason", "")))[:64],
            "at": strip_control_chars(str(ev.get("at", "")))[:64],
        }
        for ev in (raw_tel.get("violation_events") or [])[:50]
        if isinstance(ev, dict)
    ]
    is_auto_lock = bool(payload.auto_submitted_violation or raw_tel.get("auto_submitted_violation"))
    sanitized_telemetry = {
        "tab_switches": max(0, int(raw_tel.get("tab_switches", 0) or 0)),
        "dom_tamper_attempts": max(0, int(raw_tel.get("dom_tamper_attempts", 0) or 0)),
        "time_remaining_sec": max(0, int(raw_tel.get("time_remaining_sec", 0) or 0)),
        "started_at": strip_control_chars(str(raw_tel.get("started_at", "")))[:64],
        "auto_submitted_violation": is_auto_lock,
        "proctoring_flag": "PROCTORING_AUTO_LOCK" if is_auto_lock else "NONE",
        "violation_events": violation_events,
        "large_pastes": [
            {
                "field": strip_control_chars(str(p.get("field", "")))[:64],
                "length": int(p.get("length", 0) or 0),
                "at": strip_control_chars(str(p.get("at", "")))[:64],
            }
            for p in (raw_tel.get("large_pastes") or [])[:50]
            if isinstance(p, dict)
        ],
    }

    # Auto-grade 20 MCQs and analyze coding AST strictly server-side
    clean_mcq_answers = {
        str(k)[:16]: strip_control_chars(str(v or "")).strip()[:16]
        for k, v in (payload.mcq_answers or {}).items()
    }
    mcq_score, mcq_breakdown = grade_mcqs(clean_mcq_answers)
    ast_report = analyze_code_ast(payload.code)

    conn = get_db()
    try:
        submission_id = generate_submission_id(conn)
        submitted_at = utc_now_iso()
        task_c_str = json.dumps(sanitized_task_c, ensure_ascii=False, indent=2)
        telemetry_str = json.dumps(sanitized_telemetry, ensure_ascii=False, indent=2)
        mcq_answers_str = json.dumps(clean_mcq_answers, ensure_ascii=False, indent=2)
        ast_report_str = json.dumps(ast_report, ensure_ascii=False, indent=2)

        conn.execute(
            """
            INSERT INTO submissions (
                submission_id, session_id, candidate_name, candidate_email,
                candidate_roll, code, pytest_log, task_c_json, telemetry_json,
                mcq_answers_json, mcq_score, ast_report_json, submitted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                submission_id,
                payload.session_id,
                payload.candidate_name,
                payload.candidate_email,
                payload.candidate_roll,
                payload.code,
                payload.pytest_log,
                task_c_str,
                telemetry_str,
                mcq_answers_str,
                mcq_score,
                ast_report_str,
                submitted_at,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    py_file = SUBMISSIONS_DIR / f"{submission_id}.py"
    py_file.write_text(payload.code, encoding="utf-8")

    json_file = SUBMISSIONS_DIR / f"{submission_id}.json"
    record_data = {
        "submission_id": submission_id,
        "session_id": payload.session_id,
        "candidate_name": payload.candidate_name,
        "candidate_email": payload.candidate_email,
        "candidate_roll": payload.candidate_roll,
        "submitted_at": submitted_at,
        "mcq_score": mcq_score,
        "mcq_answers": clean_mcq_answers,
        "mcq_breakdown": mcq_breakdown,
        "ast_report": ast_report,
        "pytest_log": payload.pytest_log,
        "task_c": sanitized_task_c,
        "telemetry": sanitized_telemetry,
        "code": payload.code,
    }
    json_file.write_text(json.dumps(record_data, ensure_ascii=False, indent=2), encoding="utf-8")

    # CRITICAL: Return only neutral confirmation, zero scores or grading info
    return JSONResponse(
        status_code=201,
        content={
            "status": "submitted",
            "submission_id": submission_id,
            "submitted_at": submitted_at,
        },
    )


# --- Evaluator-Only Admin APIs (?key=raptee2026) ---
def _verify_admin_key(key: Optional[str]) -> None:
    if key != ADMIN_KEY:
        raise HTTPException(status_code=403, detail="Forbidden")


@app.get("/api/admin/answer-key")
async def admin_answer_key(key: Optional[str] = Depends(admin_access)):
    _verify_admin_key(key)
    ref_code = REFERENCE_TEST_FILE.read_text(encoding="utf-8") if REFERENCE_TEST_FILE.exists() else ""
    answer_md = ANSWER_KEY_MD.read_text(encoding="utf-8") if ANSWER_KEY_MD.exists() else ""
    return JSONResponse(
        status_code=200,
        content={
            "mcq_key": [
                {
                    "id": q["id"],
                    "category": q["category"],
                    "question": q["question"],
                    "correct_option": next((o["text"] for o in q["options"] if o["id"] == q["answer"]), ""),
                    "explanation": q["explanation"],
                }
                for q in MCQ_BANK
            ],
            "reference_solution": ref_code,
            "answer_key_markdown": answer_md,
        },
    )


@app.post("/api/admin/run-reference")
async def admin_run_reference(key: Optional[str] = Depends(admin_access)):
    _verify_admin_key(key)
    if not REFERENCE_TEST_FILE.exists():
        raise HTTPException(status_code=404, detail="reference_solution_tests.py not found")
    ref_code = REFERENCE_TEST_FILE.read_text(encoding="utf-8")
    async with RUN_SEMAPHORE:
        result = await asyncio.to_thread(_run_pytest_sync, ref_code, "reference_solution_tests.py")
    return JSONResponse(status_code=200, content=result)


@app.get("/api/admin/submissions")
async def admin_list_submissions(key: Optional[str] = Depends(admin_access)):
    _verify_admin_key(key)
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT * FROM submissions ORDER BY submitted_at DESC"
        ).fetchall()
    finally:
        conn.close()

    raw_rows = [dict(r) for r in rows]
    items = []
    for r in raw_rows:
        task_c = json.loads(r.get("task_c_json") or "{}")
        telemetry = json.loads(r.get("telemetry_json") or "{}")
        mcq_answers = json.loads(r.get("mcq_answers_json") or "{}")
        mcq_score, mcq_breakdown = grade_mcqs(mcq_answers)
        ast_report = analyze_code_ast(r.get("code", ""))
        similarity_flags = compute_similarity_flags(r["submission_id"], r.get("code", ""), raw_rows, threshold=0.85)
        pytest_log = r.get("pytest_log") or ""
        coding_score = r.get("coding_score")
        qa_score = r.get("qa_score")
        total_score = (
            mcq_score + (coding_score or 0) + (qa_score or 0)
            if (coding_score is not None or qa_score is not None)
            else mcq_score
        )
        items.append(
            {
                "submission_id": r["submission_id"],
                "session_id": r.get("session_id"),
                "candidate_name": r["candidate_name"],
                "candidate_email": r["candidate_email"],
                "candidate_roll": r.get("candidate_roll") or "",
                "code": r["code"],
                "pytest_log": pytest_log,
                "pytest_passed_mentions": len(re.findall(r"\bPASSED\b", pytest_log)),
                "pytest_failed_mentions": len(re.findall(r"\bFAILED\b", pytest_log)),
                "task_c": task_c,
                "telemetry": telemetry,
                "mcq_score": mcq_score,
                "mcq_breakdown": mcq_breakdown,
                "ast_report": ast_report,
                "similarity_flags": similarity_flags,
                "coding_score": coding_score,
                "qa_score": qa_score,
                "total_score": total_score,
                "evaluator_notes": r.get("evaluator_notes") or "",
                "submitted_at": r["submitted_at"],
            }
        )
    return {"submissions": items}


@app.post("/api/admin/grade")
async def admin_save_grade(
    payload: AdminGradeRequest,
    key: Optional[str] = Depends(admin_access),
):
    _verify_admin_key(key)
    try:
        safe_notes = sanitize_user_text(payload.notes, 4000, reject_html_script=True)
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})

    conn = get_db()
    try:
        cur = conn.execute(
            """
            UPDATE submissions
            SET coding_score = ?, qa_score = ?, evaluator_notes = ?
            WHERE submission_id = ?
            """,
            (
                payload.coding_score,
                payload.qa_score,
                safe_notes,
                payload.submission_id,
            ),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Submission not found")
        conn.commit()
    finally:
        conn.close()

    json_file = SUBMISSIONS_DIR / f"{payload.submission_id}.json"
    if json_file.exists():
        try:
            data = json.loads(json_file.read_text(encoding="utf-8"))
            data["evaluator_grade"] = {
                "coding_score": payload.coding_score,
                "qa_score": payload.qa_score,
                "notes": safe_notes,
                "graded_at": utc_now_iso(),
            }
            json_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    return {"status": "saved", "submission_id": payload.submission_id}


@app.get("/api/admin/export")
async def admin_export_csv(key: Optional[str] = Depends(admin_access)):
    _verify_admin_key(key)
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT * FROM submissions ORDER BY submitted_at DESC"
        ).fetchall()
    finally:
        conn.close()

    raw_rows = [dict(r) for r in rows]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "submission_id",
            "candidate_name",
            "candidate_email",
            "candidate_roll",
            "submitted_at",
            "mcq_score_20",
            "coding_score_20",
            "qa_scenario_score_10",
            "total_score_50",
            "assertions_count",
            "explicit_waits",
            "time_sleep_warning",
            "similarity_flag",
            "proctoring_status",
            "tab_switches",
            "violation_timestamps",
            "dom_tamper_attempts",
            "large_pastes",
            "evaluator_notes",
        ]
    )
    for r in raw_rows:
        telemetry = json.loads(r.get("telemetry_json") or "{}")
        mcq_answers = json.loads(r.get("mcq_answers_json") or "{}")
        mcq_score, _ = grade_mcqs(mcq_answers)
        ast_report = analyze_code_ast(r.get("code", ""))
        sim = compute_similarity_flags(r["submission_id"], r.get("code", ""), raw_rows, threshold=0.85)
        sim_str = "; ".join(f"{m['peer_submission_id']} ({m['similarity_pct']}%)" for m in sim) or "None"
        cs = r.get("coding_score")
        qs = r.get("qa_score")
        total = mcq_score + (cs or 0) + (qs or 0)
        switches = int(telemetry.get("tab_switches", 0) or 0)
        auto_locked = bool(telemetry.get("auto_submitted_violation")) or switches >= 3
        if auto_locked:
            proc_status = f"Auto-Locked ({switches} switches)"
        elif switches >= 1:
            proc_status = f"Warned ({switches} switches)"
        else:
            proc_status = "Clean (0 switches)"
        ts_list = "; ".join(
            f"{ev.get('reason', 'switch')}@{ev.get('at', '')}"
            for ev in (telemetry.get("violation_events") or [])
        )
        writer.writerow(
            [
                r["submission_id"],
                r["candidate_name"],
                r["candidate_email"],
                r.get("candidate_roll") or "",
                r["submitted_at"],
                mcq_score,
                cs if cs is not None else "",
                qs if qs is not None else "",
                total,
                ast_report["assertions_count"],
                ast_report["explicit_waits"],
                ast_report["time_sleep_warning"],
                sim_str,
                proc_status,
                switches,
                ts_list,
                int(telemetry.get("dom_tamper_attempts", 0) or 0),
                len(telemetry.get("large_pastes", []) or []),
                r.get("evaluator_notes") or "",
            ]
        )

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=raptee_qa_shortlist.csv"},
    )


# --- Canonical Route Locking ---
@app.api_route("/{full_path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def catch_all_redirect(request: Request, full_path: str):
    if full_path.startswith("api/"):
        return JSONResponse(status_code=404, content={"error": "Endpoint not found"})
    return RedirectResponse(url="/", status_code=302)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Raptee.HV QA Intern Assessment Portal")
    parser.add_argument("--https", action="store_true", help="Serve over HTTPS using an auto-generated self-signed TLS cert")
    parser.add_argument("--http", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "5000")), help="Port to bind")
    args = parser.parse_args()

    lan_ip = get_lan_ipv4()
    use_https = bool(args.https and not args.http)
    scheme = "https" if use_https else "http"
    PORTAL_SCHEME = scheme
    PORTAL_PORT = args.port

    print("=" * 72)
    print("  Raptee.HV — QA Intern Assessment Portal")
    print(f"  Local URL   : {scheme}://127.0.0.1:{args.port}")
    print(f"  LAN IPv4 URL: {scheme}://{lan_ip}:{args.port}")
    print(f"  Health Check: {scheme}://{lan_ip}:{args.port}/health")
    print(f"  Admin Panel : {scheme}://{lan_ip}:{args.port}/admin?key={ADMIN_KEY}")
    if use_https:
        ensure_self_signed_cert(lan_ip)
        print(f"  TLS Cert    : {CERT_PATH} (SANs: localhost, 127.0.0.1, {lan_ip})")
    else:
        print("  TLS Mode    : HTTP (default for lab compatibility; pass --https to enable TLS)")
    print("=" * 72)

    uvicorn_kwargs: Dict[str, Any] = {
        "host": "0.0.0.0",
        "port": args.port,
        "log_level": "info",
        "limit_concurrency": 200,
        "backlog": 2048,
        "timeout_keep_alive": 15,
    }
    if use_https:
        uvicorn_kwargs["ssl_certfile"] = str(CERT_PATH)
        uvicorn_kwargs["ssl_keyfile"] = str(KEY_PATH)

    uvicorn.run(app, **uvicorn_kwargs)
