"""Application configuration classes for CampusConnect."""

from datetime import timedelta
import os


def _normalize_database_url(url: str | None) -> str | None:
    """Normalize legacy postgres:// URLs to SQLAlchemy postgresql://."""
    if url and url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql://", 1)
    return url


class BaseConfig:
    """Shared baseline configuration."""

    SECRET_KEY = os.environ.get("SECRET_KEY")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "connect_args": {"timeout": 15},
    }

    WTF_CSRF_ENABLED = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)

    APP_NAME = "CampusConnect"
    EVENTS_PER_PAGE = 9
    ADMIN_ROWS_PER_PAGE = 12

    EVENT_CATEGORIES = [
        "Academic",
        "Technology",
        "Career",
        "Sports",
        "Arts & Culture",
        "Community",
        "Workshop",
    ]
    EVENT_DEPARTMENTS = [
        "All Students",
        "Computer Science & IT",
        "Engineering",
        "Business & Economics",
        "Sciences & Mathematics",
        "Arts & Humanities",
        "Health Sciences",
        "Student Affairs",
    ]

    # Optional SMTP settings for automated email delivery (disabled if MAIL_SERVER is unset)
    MAIL_SERVER = os.environ.get("MAIL_SERVER", "")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", "587"))
    MAIL_USE_TLS = os.environ.get("MAIL_USE_TLS", "true").lower() in ("1", "true", "yes")
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD", "")
    MAIL_DEFAULT_SENDER = os.environ.get("MAIL_DEFAULT_SENDER", "noreply@campusconnect.local")


class DevelopmentConfig(BaseConfig):
    """Local development configuration."""

    DEBUG = True
    SECRET_KEY = (
        os.environ.get("SECRET_KEY")
        or "dev-only-secret-key-configure-in-env"
    )
    SQLALCHEMY_DATABASE_URI = (
        _normalize_database_url(os.environ.get("DATABASE_URL"))
        or "sqlite:///campusconnect.db"
    )


class TestingConfig(BaseConfig):
    """Automated test suite configuration."""

    TESTING = True
    SECRET_KEY = "testing-secret-key"
    SQLALCHEMY_DATABASE_URI = (
        _normalize_database_url(os.environ.get("TEST_DATABASE_URI"))
        or "sqlite:///:memory:"
    )
    SQLALCHEMY_ENGINE_OPTIONS = {}
    WTF_CSRF_ENABLED = True
    MAIL_SERVER = ""


class ProductionConfig(BaseConfig):
    """Production configuration requiring explicit environment secrets."""

    DEBUG = False
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True
    SQLALCHEMY_DATABASE_URI = _normalize_database_url(os.environ.get("DATABASE_URL"))


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
