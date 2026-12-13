"""Event discovery, registration, cancellation, and student dashboard routes."""

from urllib.parse import urlsplit

from flask import abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.decorators import student_required
from app.extensions import db
from app.events import events_bp
from app.models import Event, Registration
from app.services import ServiceError
from app.services.event_service import list_discoverable_events
from app.services.registration_service import (
    cancel_registration,
    get_student_registration_for_event,
    register_student,
)
from app.services.stats_service import get_student_dashboard_data


def _safe_next_url(default_url: str) -> str:
    """Return validated relative redirect target or fallback URL."""
    target = request.form.get("next") or request.args.get("next")
    if target:
        parsed = urlsplit(target)
        if not parsed.scheme and not parsed.netloc and target.startswith("/"):
            return target
    return default_url


@events_bp.route("/events")
def list_events():
    """Browse, search, and filter published and cancelled campus events."""
    search = request.args.get("q", "").strip()
    category = request.args.get("category", "all").strip()
    date_filter = request.args.get("date", "").strip()
    status_filter = request.args.get("status", "all").strip()

    events = list_discoverable_events(
        search=search,
        category=category,
        date_filter=date_filter,
        status_filter=status_filter,
    )

    registered_event_ids = set()
    if current_user.is_authenticated and current_user.is_student:
        registered_event_ids = {
            reg.event_id
            for reg in db.session.scalars(
                db.select(Registration).where(
                    Registration.user_id == current_user.id,
                    Registration.status == Registration.STATUS_REGISTERED,
                )
            ).all()
        }

    return render_template(
        "events/list.html",
        events=events,
        categories=current_app.config["EVENT_CATEGORIES"],
        search=search,
        selected_category=category,
        selected_date=date_filter,
        selected_status=status_filter,
        registered_event_ids=registered_event_ids,
    )


@events_bp.route("/events/<int:event_id>")
def detail(event_id: int):
    """Display detailed information for a specific event."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)

    if event.status == Event.STATUS_DRAFT and not (
        current_user.is_authenticated and current_user.is_admin
    ):
        abort(404)

    user_registration = None
    if current_user.is_authenticated and current_user.is_student:
        user_registration = get_student_registration_for_event(
            current_user.id, event.id
        )

    return render_template(
        "events/detail.html",
        event=event,
        user_registration=user_registration,
    )


@events_bp.route("/events/<int:event_id>/register", methods=["POST"])
@student_required
def register(event_id: int):
    """Register the authenticated student for an event."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)

    try:
        register_student(current_user.id, event.id)
        flash(f"You are registered for '{event.title}'.", "success")
    except ServiceError as exc:
        flash(str(exc), "danger")

    return redirect(_safe_next_url(url_for("events.detail", event_id=event.id)))


@events_bp.route("/registrations/<int:registration_id>/cancel", methods=["POST"])
@student_required
def cancel(registration_id: int):
    """Cancel an eligible student registration."""
    registration = db.session.get(Registration, registration_id)
    if registration is None or registration.user_id != current_user.id:
        abort(404)

    try:
        cancel_registration(current_user.id, registration_id)
        flash(
            f"Your registration for '{registration.event.title}' has been cancelled.",
            "info",
        )
    except ServiceError as exc:
        flash(str(exc), "danger")

    return redirect(_safe_next_url(url_for("events.student_dashboard")))


@events_bp.route("/student/dashboard")
@student_required
def student_dashboard():
    """Render personalised student dashboard with upcoming registrations and stats."""
    dashboard_data = get_student_dashboard_data(current_user.id)
    return render_template(
        "events/student_dashboard.html",
        **dashboard_data,
    )


@events_bp.route("/student/history")
@student_required
def history():
    """Render full registration and attendance history for the authenticated student."""
    dashboard_data = get_student_dashboard_data(current_user.id)
    return render_template(
        "events/history.html",
        **dashboard_data,
    )
