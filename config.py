"""Application configuration classes for CampusConnect."""

from datetime import timedelta
import os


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
    EVENT_CATEGORIES = [
        "Academic",
        "Technology",
        "Career",
        "Sports",
        "Arts & Culture",
        "Community",
        "Workshop",
    ]


class DevelopmentConfig(BaseConfig):
    """Local development configuration."""

    DEBUG = True
    SECRET_KEY = (
        os.environ.get("SECRET_KEY")
        or "dev-only-secret-key-configure-in-env"
    )
    SQLALCHEMY_DATABASE_URI = (
        os.environ.get("DATABASE_URL") or "sqlite:///campusconnect.db"
    )


class TestingConfig(BaseConfig):
    """Automated test suite configuration."""

    TESTING = True
    SECRET_KEY = "testing-secret-key"
    SQLALCHEMY_DATABASE_URI = (
        os.environ.get("TEST_DATABASE_URI") or "sqlite:///:memory:"
    )
    SQLALCHEMY_ENGINE_OPTIONS = {}
    WTF_CSRF_ENABLED = True


class ProductionConfig(BaseConfig):
    """Production configuration requiring explicit environment secrets."""

    DEBUG = False
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL")


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
