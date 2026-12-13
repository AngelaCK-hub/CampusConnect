"""Event discovery, registration, waitlist, QR pass, bookmarks, feedback, ICS, and student dashboard routes."""

from urllib.parse import urlsplit

from flask import (
    Response,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user

from app.decorators import student_required
from app.events import events_bp
from app.extensions import db
from app.models import Bookmark, Event, EventFeedback, Registration
from app.pagination import paginate_sequence
from app.services import ServiceError
from app.services.event_service import (
    build_ics_calendar,
    list_discoverable_events,
    submit_event_feedback,
    toggle_bookmark,
)
from app.services.registration_service import (
    cancel_registration,
    generate_qr_svg,
    get_student_registration_for_event,
    join_waitlist,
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
    """Browse, search, filter, sort, and paginate published and cancelled campus events."""
    search = request.args.get("q", "").strip()
    category = request.args.get("category", "all").strip()
    department = request.args.get("department", "all").strip()
    date_filter = request.args.get("date", "").strip()
    status_filter = request.args.get("status", "all").strip()
    sort_by = request.args.get("sort", "soonest").strip()
    page = request.args.get("page", 1, type=int)

    events = list_discoverable_events(
        search=search,
        category=category,
        department=department,
        date_filter=date_filter,
        status_filter=status_filter,
        sort_by=sort_by,
    )
    pagination = paginate_sequence(
        events,
        page,
        current_app.config.get("EVENTS_PER_PAGE", 9),
    )

    registered_event_ids = set()
    waitlisted_event_ids = set()
    bookmarked_event_ids = set()
    if current_user.is_authenticated and current_user.is_student:
        for reg in db.session.scalars(
            db.select(Registration).where(Registration.user_id == current_user.id)
        ).all():
            if reg.status == Registration.STATUS_REGISTERED:
                registered_event_ids.add(reg.event_id)
            elif reg.status == Registration.STATUS_WAITLISTED:
                waitlisted_event_ids.add(reg.event_id)

        bookmarked_event_ids = {
            b.event_id
            for b in db.session.scalars(
                db.select(Bookmark).where(Bookmark.user_id == current_user.id)
            ).all()
        }

    return render_template(
        "events/list.html",
        events=pagination.items,
        pagination=pagination,
        categories=current_app.config["EVENT_CATEGORIES"],
        departments=current_app.config["EVENT_DEPARTMENTS"],
        search=search,
        selected_category=category,
        selected_department=department,
        selected_date=date_filter,
        selected_status=status_filter,
        selected_sort=sort_by,
        registered_event_ids=registered_event_ids,
        waitlisted_event_ids=waitlisted_event_ids,
        bookmarked_event_ids=bookmarked_event_ids,
    )


@events_bp.route("/events/<int:event_id>")
def detail(event_id: int):
    """Display detailed information, announcements, feedback, and QR pass for an event."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)

    if event.status == Event.STATUS_DRAFT and not (
        current_user.is_authenticated and current_user.is_admin
    ):
        abort(404)

    user_registration = None
    is_bookmarked = False
    user_feedback = None
    qr_svg = None
    if current_user.is_authenticated and current_user.is_student:
        user_registration = get_student_registration_for_event(
            current_user.id, event.id
        )
        is_bookmarked = (
            db.session.scalar(
                db.select(Bookmark).where(
                    Bookmark.user_id == current_user.id,
                    Bookmark.event_id == event.id,
                )
            )
            is not None
        )
        user_feedback = db.session.scalar(
            db.select(EventFeedback).where(
                EventFeedback.user_id == current_user.id,
                EventFeedback.event_id == event.id,
            )
        )
        if (
            user_registration is not None
            and user_registration.status == Registration.STATUS_REGISTERED
        ):
            qr_svg = generate_qr_svg(user_registration.checkin_token)

    announcements = event.announcements.all()
    feedbacks = event.feedbacks.all()

    return render_template(
        "events/detail.html",
        event=event,
        user_registration=user_registration,
        is_bookmarked=is_bookmarked,
        announcements=announcements,
        feedbacks=feedbacks,
        user_feedback=user_feedback,
        qr_svg=qr_svg,
    )


@events_bp.route("/events/<int:event_id>/calendar.ics")
def download_ics(event_id: int):
    """Download an RFC 5545 .ics calendar invite for a published or cancelled event."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)
    if event.status == Event.STATUS_DRAFT and not (
        current_user.is_authenticated and current_user.is_admin
    ):
        abort(404)

    ics_payload = build_ics_calendar(event)
    return Response(
        ics_payload,
        mimetype="text/calendar",
        headers={
            "Content-Disposition": f'attachment; filename="campusconnect-event-{event.id}.ics"'
        },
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


@events_bp.route("/events/<int:event_id>/waitlist", methods=["POST"])
@student_required
def waitlist(event_id: int):
    """Place the authenticated student on the waitlist for a full event."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)

    try:
        join_waitlist(current_user.id, event.id)
        flash(f"You have joined the waitlist for '{event.title}'.", "info")
    except ServiceError as exc:
        flash(str(exc), "danger")

    return redirect(_safe_next_url(url_for("events.detail", event_id=event.id)))


@events_bp.route("/events/<int:event_id>/bookmark", methods=["POST"])
@student_required
def bookmark(event_id: int):
    """Bookmark or unbookmark an event."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)

    try:
        added = toggle_bookmark(current_user.id, event.id)
        flash(
            f"Saved '{event.title}' to your bookmarks."
            if added
            else f"Removed '{event.title}' from your bookmarks.",
            "info",
        )
    except ServiceError as exc:
        flash(str(exc), "danger")

    return redirect(_safe_next_url(url_for("events.detail", event_id=event.id)))


@events_bp.route("/events/<int:event_id>/feedback", methods=["POST"])
@student_required
def submit_feedback(event_id: int):
    """Submit a post-event rating and review for an attended event."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)

    rating = request.form.get("rating", type=int)
    comment = request.form.get("comment", "")
    try:
        submit_event_feedback(
            user_id=current_user.id,
            event_id=event.id,
            rating=rating,
            comment=comment,
        )
        flash("Thank you! Your event feedback has been saved.", "success")
    except ServiceError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("events.detail", event_id=event.id))


@events_bp.route("/registrations/<int:registration_id>/cancel", methods=["POST"])
@student_required
def cancel(registration_id: int):
    """Cancel an eligible student registration or waitlist entry."""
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


@events_bp.route("/registrations/<int:registration_id>/pass")
@student_required
def checkin_pass(registration_id: int):
    """Display the student's QR code check-in pass for an active registration."""
    registration = db.session.get(Registration, registration_id)
    if (
        registration is None
        or registration.user_id != current_user.id
        or registration.status != Registration.STATUS_REGISTERED
    ):
        abort(404)

    qr_svg = generate_qr_svg(registration.checkin_token)
    return render_template(
        "events/checkin_pass.html",
        registration=registration,
        event=registration.event,
        qr_svg=qr_svg,
    )


@events_bp.route("/student/dashboard")
@student_required
def student_dashboard():
    """Render personalised student dashboard with upcoming registrations, waitlist, bookmarks, and stats."""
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
