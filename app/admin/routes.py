"""Administrator routes for dashboard analytics, events, and attendance."""

from flask import abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user
from wtforms.fields import SelectChoice

from app.admin import admin_bp
from app.admin.forms import EventForm
from app.decorators import admin_required
from app.extensions import db
from app.models import Event, Registration
from app.services import ServiceError
from app.services.event_service import (
    cancel_event,
    create_event,
    delete_event,
    list_admin_events,
    publish_event,
    unpublish_event,
    update_event,
)
from app.services.registration_service import update_attendance
from app.services.stats_service import get_admin_dashboard_data


def _populate_category_choices(form: EventForm) -> None:
    """Populate EventForm category choices from application configuration."""
    categories = current_app.config["EVENT_CATEGORIES"]
    form.category.choices = [SelectChoice(c, c) for c in categories]


@admin_bp.route("/dashboard")
@admin_required
def dashboard():
    """Render administrator KPIs, Chart.js analytics, and recent registration feed."""
    stats = get_admin_dashboard_data()
    return render_template("admin/dashboard.html", **stats)


@admin_bp.route("/events")
@admin_required
def events():
    """Manage all events across draft, published, and cancelled states."""
    search = request.args.get("q", "").strip()
    status_filter = request.args.get("status", "all").strip()
    category = request.args.get("category", "all").strip()

    event_list = list_admin_events(
        search=search,
        status_filter=status_filter,
        category=category,
    )
    return render_template(
        "admin/events.html",
        events=event_list,
        categories=current_app.config["EVENT_CATEGORIES"],
        search=search,
        selected_status=status_filter,
        selected_category=category,
    )


@admin_bp.route("/events/create", methods=["GET", "POST"])
@admin_required
def create_event_view():
    """Create a new campus event."""
    form = EventForm()
    _populate_category_choices(form)

    if form.validate_on_submit():
        try:
            event = create_event(
                creator_id=current_user.id,
                title=form.title.data,
                description=form.description.data,
                category=form.category.data,
                venue=form.venue.data,
                start_datetime=form.start_datetime.data,
                end_datetime=form.end_datetime.data,
                capacity=form.capacity.data,
                allowed_categories=current_app.config["EVENT_CATEGORIES"],
                status=form.status.data,
            )
            flash(f"Event '{event.title}' created successfully.", "success")
            return redirect(url_for("admin.events"))
        except ServiceError as exc:
            flash(str(exc), "danger")

    return render_template(
        "admin/event_form.html",
        form=form,
        is_edit=False,
        event=None,
    )


@admin_bp.route("/events/<int:event_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_event_view(event_id: int):
    """Edit an existing campus event."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)

    if event.status == Event.STATUS_CANCELLED:
        flash("Cancelled events cannot be edited.", "warning")
        return redirect(url_for("admin.events"))

    form = EventForm(obj=event)
    _populate_category_choices(form)

    if form.validate_on_submit():
        try:
            update_event(
                event,
                title=form.title.data,
                description=form.description.data,
                category=form.category.data,
                venue=form.venue.data,
                start_datetime=form.start_datetime.data,
                end_datetime=form.end_datetime.data,
                capacity=form.capacity.data,
                allowed_categories=current_app.config["EVENT_CATEGORIES"],
            )
            flash(f"Event '{event.title}' updated successfully.", "success")
            return redirect(url_for("admin.events"))
        except ServiceError as exc:
            flash(str(exc), "danger")

    return render_template(
        "admin/event_form.html",
        form=form,
        is_edit=True,
        event=event,
    )


@admin_bp.route("/events/<int:event_id>/publish", methods=["POST"])
@admin_required
def publish_event_view(event_id: int):
    """Publish a draft event."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)

    try:
        publish_event(event)
        flash(f"Event '{event.title}' is now published.", "success")
    except ServiceError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin.events"))


@admin_bp.route("/events/<int:event_id>/unpublish", methods=["POST"])
@admin_required
def unpublish_event_view(event_id: int):
    """Revert a published event without active registrations to draft."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)

    try:
        unpublish_event(event)
        flash(f"Event '{event.title}' moved back to drafts.", "info")
    except ServiceError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin.events"))


@admin_bp.route("/events/<int:event_id>/cancel", methods=["POST"])
@admin_required
def cancel_event_view(event_id: int):
    """Cancel an event while preserving its registrations."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)

    try:
        cancel_event(event)
        flash(f"Event '{event.title}' has been cancelled.", "warning")
    except ServiceError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin.events"))


@admin_bp.route("/events/<int:event_id>/delete", methods=["POST"])
@admin_required
def delete_event_view(event_id: int):
    """Delete an event if it has no registration records."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)

    title = event.title
    try:
        delete_event(event)
        flash(f"Event '{title}' deleted permanently.", "info")
    except ServiceError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin.events"))


@admin_bp.route("/events/<int:event_id>/attendees")
@admin_required
def attendees(event_id: int):
    """View event registrations and manage attendee check-in/attendance."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)

    active_registrations = db.session.scalars(
        db.select(Registration)
        .where(
            Registration.event_id == event.id,
            Registration.status == Registration.STATUS_REGISTERED,
        )
        .order_by(Registration.registration_date.asc())
    ).all()

    cancelled_registrations = db.session.scalars(
        db.select(Registration)
        .where(
            Registration.event_id == event.id,
            Registration.status == Registration.STATUS_CANCELLED,
        )
        .order_by(Registration.registration_date.desc())
    ).all()

    present_count = sum(
        1 for r in active_registrations if r.attendance_status == Registration.ATTENDANCE_PRESENT
    )
    absent_count = sum(
        1 for r in active_registrations if r.attendance_status == Registration.ATTENDANCE_ABSENT
    )
    pending_count = sum(
        1 for r in active_registrations if r.attendance_status == Registration.ATTENDANCE_PENDING
    )

    return render_template(
        "admin/attendees.html",
        event=event,
        active_registrations=active_registrations,
        cancelled_registrations=cancelled_registrations,
        present_count=present_count,
        absent_count=absent_count,
        pending_count=pending_count,
    )


@admin_bp.route("/registrations/<int:registration_id>/attendance", methods=["POST"])
@admin_required
def mark_attendance(registration_id: int):
    """Record attendance status (present, absent, or pending) for an attendee."""
    registration = db.session.get(Registration, registration_id)
    if registration is None:
        abort(404)

    new_status = (request.form.get("attendance_status") or "").strip().lower()
    try:
        update_attendance(registration.id, new_status)
        flash(
            f"Attendance for {registration.user.full_name} marked as {new_status.title()}.",
            "success",
        )
    except ServiceError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin.attendees", event_id=registration.event_id))
