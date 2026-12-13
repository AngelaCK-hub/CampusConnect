"""Administrator routes for dashboard analytics, events, CSV export, QR check-in, announcements, and audit logs."""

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
from wtforms.fields import SelectChoice

from app.admin import admin_bp
from app.admin.forms import AnnouncementForm, EventForm
from app.decorators import admin_required
from app.extensions import db
from app.models import AuditLog, Event, Registration
from app.pagination import paginate_sequence
from app.services import ServiceError
from app.services.event_service import (
    cancel_event,
    create_event,
    delete_event,
    list_admin_events,
    post_event_announcement,
    publish_event,
    unpublish_event,
    update_event,
)
from app.services.registration_service import (
    bulk_update_attendance,
    checkin_by_token,
    export_attendees_csv,
    mark_pending_absent,
    update_attendance,
)
from app.services.stats_service import get_admin_dashboard_data


def _populate_event_form_choices(form: EventForm) -> None:
    """Populate category and department SelectFields from configuration."""
    form.category.choices = [
        SelectChoice(c, c) for c in current_app.config["EVENT_CATEGORIES"]
    ]
    form.department.choices = [
        SelectChoice(d, d) for d in current_app.config["EVENT_DEPARTMENTS"]
    ]


@admin_bp.route("/dashboard")
@admin_required
def dashboard():
    """Render administrator KPIs, Chart.js analytics, and recent registration feed."""
    stats = get_admin_dashboard_data()
    return render_template("admin/dashboard.html", **stats)


@admin_bp.route("/events")
@admin_required
def events():
    """Manage all events across draft, published, and cancelled states with pagination."""
    search = request.args.get("q", "").strip()
    status_filter = request.args.get("status", "all").strip()
    category = request.args.get("category", "all").strip()
    department = request.args.get("department", "all").strip()
    page = request.args.get("page", 1, type=int)

    event_list = list_admin_events(
        search=search,
        status_filter=status_filter,
        category=category,
        department=department,
    )
    pagination = paginate_sequence(
        event_list,
        page,
        current_app.config.get("ADMIN_ROWS_PER_PAGE", 12),
    )

    return render_template(
        "admin/events.html",
        events=pagination.items,
        pagination=pagination,
        categories=current_app.config["EVENT_CATEGORIES"],
        departments=current_app.config["EVENT_DEPARTMENTS"],
        search=search,
        selected_status=status_filter,
        selected_category=category,
        selected_department=department,
    )


@admin_bp.route("/events/create", methods=["GET", "POST"])
@admin_required
def create_event_view():
    """Create a new campus event."""
    form = EventForm()
    _populate_event_form_choices(form)

    if form.validate_on_submit():
        try:
            event = create_event(
                creator_id=current_user.id,
                title=form.title.data,
                description=form.description.data,
                category=form.category.data,
                department=form.department.data,
                venue=form.venue.data,
                start_datetime=form.start_datetime.data,
                end_datetime=form.end_datetime.data,
                capacity=form.capacity.data,
                allowed_categories=current_app.config["EVENT_CATEGORIES"],
                allowed_departments=current_app.config["EVENT_DEPARTMENTS"],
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
    _populate_event_form_choices(form)

    if form.validate_on_submit():
        try:
            update_event(
                event,
                actor_id=current_user.id,
                title=form.title.data,
                description=form.description.data,
                category=form.category.data,
                department=form.department.data,
                venue=form.venue.data,
                start_datetime=form.start_datetime.data,
                end_datetime=form.end_datetime.data,
                capacity=form.capacity.data,
                allowed_categories=current_app.config["EVENT_CATEGORIES"],
                allowed_departments=current_app.config["EVENT_DEPARTMENTS"],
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
        publish_event(event, actor_id=current_user.id)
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
        unpublish_event(event, actor_id=current_user.id)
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
        cancel_event(event, actor_id=current_user.id)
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
        delete_event(event, actor_id=current_user.id)
        flash(f"Event '{title}' deleted permanently.", "info")
    except ServiceError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin.events"))


@admin_bp.route("/events/<int:event_id>/attendees")
@admin_required
def attendees(event_id: int):
    """View event registrations, waitlist, announcements, and manage attendance."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)

    attendee_query = request.args.get("q", "").strip().lower()
    page = request.args.get("page", 1, type=int)

    all_active = db.session.scalars(
        db.select(Registration)
        .where(
            Registration.event_id == event.id,
            Registration.status == Registration.STATUS_REGISTERED,
        )
        .order_by(Registration.registration_date.asc())
    ).all()

    present_count = sum(
        1 for r in all_active if r.attendance_status == Registration.ATTENDANCE_PRESENT
    )
    absent_count = sum(
        1 for r in all_active if r.attendance_status == Registration.ATTENDANCE_ABSENT
    )
    pending_count = sum(
        1 for r in all_active if r.attendance_status == Registration.ATTENDANCE_PENDING
    )

    filtered_active = (
        [
            r
            for r in all_active
            if attendee_query in r.user.full_name.lower()
            or attendee_query in r.user.email.lower()
        ]
        if attendee_query
        else all_active
    )

    active_pagination = paginate_sequence(
        filtered_active,
        page,
        current_app.config.get("ADMIN_ROWS_PER_PAGE", 12),
    )

    waitlisted_registrations = db.session.scalars(
        db.select(Registration)
        .where(
            Registration.event_id == event.id,
            Registration.status == Registration.STATUS_WAITLISTED,
        )
        .order_by(Registration.registration_date.asc(), Registration.id.asc())
    ).all()

    cancelled_registrations = db.session.scalars(
        db.select(Registration)
        .where(
            Registration.event_id == event.id,
            Registration.status == Registration.STATUS_CANCELLED,
        )
        .order_by(Registration.registration_date.desc())
    ).all()

    announcement_form = AnnouncementForm()
    announcements = event.announcements.all()

    return render_template(
        "admin/attendees.html",
        event=event,
        active_registrations=active_pagination.items,
        active_total=len(all_active),
        pagination=active_pagination,
        attendee_query=attendee_query,
        waitlisted_registrations=waitlisted_registrations,
        cancelled_registrations=cancelled_registrations,
        present_count=present_count,
        absent_count=absent_count,
        pending_count=pending_count,
        announcement_form=announcement_form,
        announcements=announcements,
    )


@admin_bp.route("/events/<int:event_id>/attendees.csv")
@admin_required
def export_attendees(event_id: int):
    """Export event registrations and attendance roster as a CSV download."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)

    csv_data = export_attendees_csv(event)
    return Response(
        csv_data,
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="campusconnect-event-{event.id}-attendees.csv"'
        },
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
        update_attendance(registration.id, new_status, actor_id=current_user.id)
        flash(
            f"Attendance for {registration.user.full_name} marked as {new_status.title()}.",
            "success",
        )
    except ServiceError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin.attendees", event_id=registration.event_id))


@admin_bp.route("/events/<int:event_id>/attendance/bulk", methods=["POST"])
@admin_required
def bulk_attendance(event_id: int):
    """Perform bulk attendance actions on selected attendees or all pending attendees."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)

    bulk_action = (request.form.get("bulk_action") or "").strip().lower()
    try:
        if bulk_action == "mark_pending_absent":
            updated = mark_pending_absent(event_id=event.id, actor_id=current_user.id)
            flash(f"Marked {updated} pending attendee(s) as Absent.", "info")
        elif bulk_action in ("present", "absent", "pending"):
            raw_ids = request.form.getlist("registration_ids")
            reg_ids = [int(rid) for rid in raw_ids if rid.isdigit()]
            updated = bulk_update_attendance(
                event_id=event.id,
                registration_ids=reg_ids,
                attendance_status=bulk_action,
                actor_id=current_user.id,
            )
            flash(
                f"Updated {updated} selected attendee(s) to {bulk_action.title()}.",
                "success",
            )
        else:
            flash("Invalid bulk attendance action requested.", "danger")
    except ServiceError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin.attendees", event_id=event.id))


@admin_bp.route("/events/<int:event_id>/checkin", methods=["GET", "POST"])
@admin_required
def checkin_desk(event_id: int):
    """QR pass and manual token check-in desk for event staff."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)

    checked_in_reg = None
    if request.method == "POST":
        token = request.form.get("token", "")
        try:
            checked_in_reg = checkin_by_token(
                event_id=event.id,
                token=token,
                actor_id=current_user.id,
            )
            flash(
                f"Checked in {checked_in_reg.user.full_name} ({checked_in_reg.user.email}).",
                "success",
            )
        except ServiceError as exc:
            flash(str(exc), "danger")

    return render_template(
        "admin/checkin.html",
        event=event,
        checked_in_reg=checked_in_reg,
    )


@admin_bp.route("/events/<int:event_id>/announcements", methods=["POST"])
@admin_required
def create_announcement(event_id: int):
    """Post an event announcement and notify registered/waitlisted students."""
    event = db.session.get(Event, event_id)
    if event is None:
        abort(404)

    form = AnnouncementForm()
    if form.validate_on_submit():
        try:
            post_event_announcement(
                event=event,
                author_id=current_user.id,
                title=form.title.data,
                message=form.message.data,
            )
            flash("Announcement posted and participants notified.", "success")
        except ServiceError as exc:
            flash(str(exc), "danger")
    else:
        for field_errors in form.errors.values():
            for err in field_errors:
                flash(err, "danger")

    return redirect(url_for("admin.attendees", event_id=event.id))


@admin_bp.route("/audit-logs")
@admin_required
def audit_logs():
    """Display paginated administrative audit trail."""
    page = request.args.get("page", 1, type=int)
    logs = db.session.scalars(
        db.select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    ).all()
    pagination = paginate_sequence(
        logs,
        page,
        current_app.config.get("ADMIN_ROWS_PER_PAGE", 12),
    )
    return render_template("admin/audit_logs.html", pagination=pagination)
