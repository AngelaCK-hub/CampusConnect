"""CampusConnect Flask application factory."""

import os

import click
from dotenv import load_dotenv
from flask import Flask, render_template
from flask_wtf.csrf import CSRFError
from sqlalchemy import event
from sqlalchemy.engine import Engine

from app.extensions import csrf, db, login_manager, migrate
from config import CONFIG_MAP


@event.listens_for(Engine, "connect")
def _set_sqlite_pragma(dbapi_connection, _connection_record):
    """Enforce SQLite foreign key constraints on every connection."""
    module_name = getattr(type(dbapi_connection), "__module__", "")
    if "sqlite3" in module_name:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def create_app(
    config_name: str | None = None,
    config_overrides: dict | None = None,
) -> Flask:
    """Create and configure the CampusConnect Flask application."""
    load_dotenv()

    app = Flask(__name__, instance_relative_config=True)
    selected_config = (
        config_name
        or os.environ.get("FLASK_ENV", "development").lower()
    )
    config_cls = CONFIG_MAP.get(selected_config, CONFIG_MAP["development"])
    app.config.from_object(config_cls)
    if config_overrides:
        app.config.update(config_overrides)

    if selected_config == "production":
        if not app.config.get("SECRET_KEY"):
            raise RuntimeError("SECRET_KEY environment variable is required in production.")
        if not app.config.get("SQLALCHEMY_DATABASE_URI"):
            raise RuntimeError("DATABASE_URL environment variable is required in production.")

    os.makedirs(app.instance_path, exist_ok=True)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    from app import models  # noqa: F401
    from app.admin import admin_bp
    from app.auth import auth_bp
    from app.events import events_bp
    from app.main import main_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(events_bp)
    app.register_blueprint(admin_bp)

    _register_error_handlers(app)
    _register_security_headers(app)
    _register_cli_commands(app)
    _register_template_helpers(app)

    return app


def _register_template_helpers(app: Flask) -> None:
    """Register reusable Jinja2 template helper functions."""
    from flask import request, url_for

    def page_url(page_num: int) -> str:
        params = dict(request.view_args or {})
        params.update(request.args.to_dict())
        params["page"] = page_num
        return url_for(request.endpoint, **params)

    app.jinja_env.globals["page_url"] = page_url


def _register_error_handlers(app: Flask) -> None:
    """Register centralized HTTP and CSRF error pages."""

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def internal_error(_error):
        db.session.rollback()
        return render_template("errors/500.html"), 500

    @app.errorhandler(CSRFError)
    def csrf_error(error):
        return (
            render_template(
                "errors/400.html",
                message="Your form session expired or failed security verification. Please go back, refresh, and try again.",
                reason=error.description,
            ),
            400,
        )


def _register_security_headers(app: Flask) -> None:
    """Attach baseline security headers to HTTP responses."""

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response


def _register_cli_commands(app: Flask) -> None:
    """Register administrative Flask CLI commands."""

    @app.cli.command("create-admin")
    @click.option(
        "--from-env",
        is_flag=True,
        help="Read ADMIN_NAME, ADMIN_EMAIL, and ADMIN_PASSWORD from environment variables.",
    )
    def create_admin(from_env: bool) -> None:
        """Create the initial administrator account securely."""
        from email_validator import EmailNotValidError, validate_email
        from app.models import User

        if from_env:
            full_name = (os.environ.get("ADMIN_NAME") or "").strip()
            email = (os.environ.get("ADMIN_EMAIL") or "").strip().lower()
            password = os.environ.get("ADMIN_PASSWORD") or ""
        else:
            full_name = click.prompt("Administrator full name").strip()
            email = click.prompt("Administrator email").strip().lower()
            password = click.prompt(
                "Administrator password (min 8 chars, include letter & number)",
                hide_input=True,
                confirmation_prompt=True,
            )

        if len(full_name) < 2:
            raise click.ClickException("Full name must be at least 2 characters.")

        try:
            validate_email(email, check_deliverability=False)
        except EmailNotValidError as exc:
            raise click.ClickException(f"Invalid email address: {exc}") from exc

        if (
            len(password) < 8
            or not any(ch.isalpha() for ch in password)
            or not any(ch.isdigit() for ch in password)
        ):
            raise click.ClickException(
                "Password must be at least 8 characters and include both letters and numbers."
            )

        existing = db.session.scalar(db.select(User).where(User.email == email))
        if existing is not None:
            raise click.ClickException(f"An account with email '{email}' already exists.")

        admin = User(
            full_name=full_name,
            email=email,
            role=User.ROLE_ADMIN,
        )
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()
        click.echo(f"Administrator account created for {admin.email}.")
