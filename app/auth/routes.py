"""Authentication routes for registration, login, and logout."""

from urllib.parse import urlsplit

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.auth import auth_bp
from app.auth.forms import LoginForm, RegistrationForm
from app.extensions import db
from app.models import User


def _is_safe_redirect_url(target: str | None) -> bool:
    """Allow redirects only to relative local URLs."""
    if not target:
        return False
    parsed = urlsplit(target)
    return not parsed.scheme and not parsed.netloc and target.startswith("/")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Register a new student account (public registration always assigns student role)."""
    if current_user.is_authenticated:
        return redirect(
            url_for("admin.dashboard")
            if current_user.is_admin
            else url_for("events.student_dashboard")
        )

    form = RegistrationForm()
    if form.validate_on_submit():
        user = User(
            full_name=form.full_name.data.strip(),
            email=form.email.data.strip().lower(),
            role=User.ROLE_STUDENT,
        )
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()

        flash(
            "Your student account has been created. Please sign in to continue.",
            "success",
        )
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate an existing student or administrator."""
    if current_user.is_authenticated:
        return redirect(
            url_for("admin.dashboard")
            if current_user.is_admin
            else url_for("events.student_dashboard")
        )

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = db.session.scalar(db.select(User).where(User.email == email))

        if user is None or not user.check_password(form.password.data):
            flash("Invalid email address or password.", "danger")
            return render_template("auth/login.html", form=form), 401

        login_user(user, remember=form.remember_me.data)
        flash(f"Welcome back, {user.full_name}.", "success")

        next_page = request.args.get("next")
        if _is_safe_redirect_url(next_page):
            return redirect(next_page)

        return redirect(
            url_for("admin.dashboard")
            if user.is_admin
            else url_for("events.student_dashboard")
        )

    return render_template("auth/login.html", form=form)


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    """End the current user session safely via POST."""
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("main.index"))
