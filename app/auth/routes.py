"""Authentication, profile, password management, and notification routes."""

from urllib.parse import urlsplit

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.auth import auth_bp
from app.auth.forms import ChangePasswordForm, LoginForm, ProfileForm, RegistrationForm
from app.extensions import db
from app.models import Notification, User
from app.pagination import paginate_sequence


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


@auth_bp.route("/account/profile", methods=["GET", "POST"])
@login_required
def profile():
    """View and update account profile details and password."""
    profile_form = ProfileForm(prefix="profile", obj=current_user)
    password_form = ChangePasswordForm(prefix="pw")

    if request.method == "POST":
        if "profile-submit_profile" in request.form and profile_form.validate_on_submit():
            current_user.full_name = profile_form.full_name.data.strip()
            db.session.commit()
            flash("Your profile has been updated.", "success")
            return redirect(url_for("auth.profile"))

        if "pw-submit_password" in request.form and password_form.validate_on_submit():
            if not current_user.check_password(password_form.current_password.data):
                flash("Your current password is incorrect.", "danger")
            else:
                current_user.set_password(password_form.new_password.data)
                db.session.commit()
                flash("Your password has been updated.", "success")
                return redirect(url_for("auth.profile"))

    return render_template(
        "auth/profile.html",
        profile_form=profile_form,
        password_form=password_form,
    )


@auth_bp.route("/notifications")
@login_required
def notifications():
    """Display the authenticated user's in-app notifications."""
    page = request.args.get("page", 1, type=int)
    all_items = db.session.scalars(
        db.select(Notification)
        .where(Notification.user_id == current_user.id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
    ).all()
    pagination = paginate_sequence(all_items, page, 12)
    return render_template("auth/notifications.html", pagination=pagination)


@auth_bp.route("/notifications/<int:notification_id>/read", methods=["POST"])
@login_required
def mark_notification_read(notification_id: int):
    """Mark a single notification as read."""
    item = db.session.get(Notification, notification_id)
    if item is None or item.user_id != current_user.id:
        abort(404)

    item.is_read = True
    db.session.commit()
    return redirect(url_for("auth.notifications"))


@auth_bp.route("/notifications/read-all", methods=["POST"])
@login_required
def mark_all_notifications_read():
    """Mark all unread notifications for the current user as read."""
    unread = db.session.scalars(
        db.select(Notification).where(
            Notification.user_id == current_user.id,
            Notification.is_read.is_(False),
        )
    ).all()
    for item in unread:
        item.is_read = True
    db.session.commit()
    flash("All notifications marked as read.", "info")
    return redirect(url_for("auth.notifications"))
