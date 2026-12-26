import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def _bool(name, default=False):
    return os.getenv(name, str(default)).lower() in ("1", "true", "yes")


class Config:
    APP_ENV = os.getenv("APP_ENV", "development")
    SECRET_KEY = os.getenv("SECRET_KEY", "")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "")
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
    BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:5000").rstrip("/")
    FRONTEND_DIR = str(ROOT / "frontend")
    SCHEMA_FILE = str(ROOT / "db" / "schema.sql")

    # Sessions: HttpOnly + SameSite=Lax always; Secure outside development.
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = APP_ENV != "development"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=2)  # sliding: refreshed on every request
    SESSION_REFRESH_EACH_REQUEST = True

    # Mail
    MAIL_MODE = os.getenv("MAIL_MODE", "console")  # console | smtp
    MAIL_HOST = os.getenv("MAIL_HOST", "")
    MAIL_PORT = int(os.getenv("MAIL_PORT", "2525"))
    MAIL_USERNAME = os.getenv("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")
    MAIL_FROM = os.getenv("MAIL_FROM", "TextSwap <no-reply@textswap.local>")

    # Auth tuning
    BCRYPT_ROUNDS = int(os.getenv("BCRYPT_ROUNDS", "12"))
    MAX_FAILED_LOGINS = int(os.getenv("MAX_FAILED_LOGINS", "5"))
    LOCKOUT_MINUTES = int(os.getenv("LOCKOUT_MINUTES", "15"))
    VERIFY_TOKEN_HOURS = 24
    RESET_TOKEN_MINUTES = 60
    RATELIMIT_ENABLED = True
    RATELIMIT_STORAGE_URI = "memory://"

    # Listings and photos
    UPLOAD_DIR = os.getenv("UPLOAD_DIR", str(ROOT / "uploads"))
    MAX_PHOTO_BYTES = 2 * 1024 * 1024
    MAX_PHOTOS = 4
    MAX_CONTENT_LENGTH = 12 * 1024 * 1024  # 4 photos + form fields
    LISTING_DAYS = int(os.getenv("LISTING_DAYS", "90"))
    CURRENCIES = tuple(os.getenv("CURRENCIES", "INR,USD,EUR,GBP").split(","))

    # Requests, meetups and background jobs
    REQUEST_EXPIRY_DAYS = int(os.getenv("REQUEST_EXPIRY_DAYS", "7"))
    RESERVATION_REMINDER_DAYS = int(os.getenv("RESERVATION_REMINDER_DAYS", "14"))
    SCHEDULER_ENABLED = _bool("SCHEDULER_ENABLED", True)
    JOB_INTERVAL_MINUTES = int(os.getenv("JOB_INTERVAL_MINUTES", "15"))

    # Product settings used by later phases (kept here so they stay configurable)
    VERIFY_THRESHOLD = int(os.getenv("VERIFY_THRESHOLD", "2"))
    QUEUE_PENDING_ON_ACCEPT = _bool("QUEUE_PENDING_ON_ACCEPT", True)


class TestConfig(Config):
    TESTING = True
    APP_ENV = "testing"
    SECRET_KEY = "test-secret"
    SQLALCHEMY_DATABASE_URI = os.getenv("TEST_DATABASE_URL", "")
    BCRYPT_ROUNDS = 4
    SESSION_COOKIE_SECURE = False
    MAIL_MODE = "memory"
    RATELIMIT_ENABLED = False
    SCHEDULER_ENABLED = False
    UPLOAD_DIR = __import__("tempfile").mkdtemp(prefix="textswap-test-uploads-")
