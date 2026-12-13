"""Business logic for atomic event registration, waitlist promotion, QR check-in, CSV export, and attendance."""

from contextlib import nullcontext
import csv
import io
import threading

import qrcode
import qrcode.image.svg
from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError, OperationalError

from app.extensions import db
from app.models import (
    Event,
    Registration,
    User,
    current_time,
    generate_checkin_token,
)
from app.services import ServiceError
from app.services.audit_service import log_audit_action
from app.services.notification_service import create_notification

_sqlite_registration_lock = threading.Lock()


def _is_sqlite_session() -> bool:
    """Return True if the active session is bound to a SQLite database."""
    session = db.session()
    bind = session.get_bind()
    return bind is not None and bind.dialect.name == "sqlite"


def _begin_immediate_if_sqlite() -> None:
    """Acquire an immediate SQLite write lock when starting a fresh transaction."""
    session = db.session()
    bind = session.get_bind()
    if bind is not None and bind.dialect.name == "sqlite" and not session.in_transaction():
        try:
            session.execute(text("BEGIN IMMEDIATE"))
        except OperationalError as exc:
            if "within a transaction" not in str(exc).lower():
                raise


def register_student(user_id: int, event_id: int) -> Registration:
    """Register a student for an available published event atomically."""
    lock_ctx = _sqlite_registration_lock if _is_sqlite_session() else nullcontext()
    with lock_ctx:
        try:
            _begin_immediate_if_sqlite()

            user = db.session.get(User, user_id)
            if user is None:
                raise ServiceError("User account not found.")
            if not user.is_student:
                raise ServiceError("Only student accounts can register for events.")

            event = db.session.get(Event, event_id)
            if event is None:
                raise ServiceError("Event not found.")

            if event.status == Event.STATUS_DRAFT:
                raise ServiceError("This event is not open for registration.")
            if event.status == Event.STATUS_CANCELLED:
                raise ServiceError("Registration is closed because this event has been cancelled.")

            now = current_time()
            if now >= event.start_datetime:
                raise ServiceError(
                    "Registration is closed because this event has already started or ended."
                )

            existing = db.session.scalar(
                db.select(Registration).where(
                    Registration.user_id == user_id,
                    Registration.event_id == event_id,
                )
            )
            if existing is not None and existing.status == Registration.STATUS_REGISTERED:
                raise ServiceError("You are already registered for this event.")

            active_count = db.session.scalar(
                db.select(func.count(Registration.id)).where(
                    Registration.event_id == event_id,
                    Registration.status == Registration.STATUS_REGISTERED,
                )
            )
            if active_count >= event.capacity:
                raise ServiceError("This event is fully booked.")

            if existing is not None:
                existing.status = Registration.STATUS_REGISTERED
                existing.registration_date = now
                existing.attendance_status = Registration.ATTENDANCE_PENDING
                if not existing.checkin_token:
                    existing.checkin_token = generate_checkin_token()
                registration = existing
            else:
                registration = Registration(
                    user_id=user_id,
                    event_id=event_id,
                    registration_date=now,
                    status=Registration.STATUS_REGISTERED,
                    attendance_status=Registration.ATTENDANCE_PENDING,
                    checkin_token=generate_checkin_token(),
                )
                db.session.add(registration)

            create_notification(
                user_id=user_id,
                title=f"Registration Confirmed: {event.title}",
                message=(
                    f"You are confirmed for '{event.title}' on "
                    f"{event.start_datetime.strftime('%b %d, %Y %H:%M')} at {event.venue}."
                ),
                category="success",
                link_url=f"/events/{event.id}",
            )

            db.session.commit()
            return registration
        except ServiceError:
            db.session.rollback()
            raise
        except IntegrityError as exc:
            db.session.rollback()
            raise ServiceError("Could not complete registration due to a duplicate or conflicting request.") from exc


def join_waitlist(user_id: int, event_id: int) -> Registration:
    """Add a student to the waitlist for a full upcoming published event."""
    lock_ctx = _sqlite_registration_lock if _is_sqlite_session() else nullcontext()
    with lock_ctx:
        try:
            _begin_immediate_if_sqlite()

            user = db.session.get(User, user_id)
            if user is None or not user.is_student:
                raise ServiceError("Only student accounts can join an event waitlist.")

            event = db.session.get(Event, event_id)
            if event is None or event.status != Event.STATUS_PUBLISHED:
                raise ServiceError("Waitlist is not available for this event.")

            now = current_time()
            if now >= event.start_datetime:
                raise ServiceError("Waitlist is closed because the event has already started.")

            existing = db.session.scalar(
                db.select(Registration).where(
                    Registration.user_id == user_id,
                    Registration.event_id == event_id,
                )
            )
            if existing is not None:
                if existing.status == Registration.STATUS_REGISTERED:
                    raise ServiceError("You are already registered for this event.")
                if existing.status == Registration.STATUS_WAITLISTED:
                    raise ServiceError("You are already on the waitlist for this event.")

            active_count = db.session.scalar(
                db.select(func.count(Registration.id)).where(
                    Registration.event_id == event_id,
                    Registration.status == Registration.STATUS_REGISTERED,
                )
            )
            if active_count < event.capacity:
                raise ServiceError("Spaces are currently available; please register directly.")

            if existing is not None:
                existing.status = Registration.STATUS_WAITLISTED
                existing.registration_date = now
                existing.attendance_status = Registration.ATTENDANCE_PENDING
                registration = existing
            else:
                registration = Registration(
                    user_id=user_id,
                    event_id=event_id,
                    registration_date=now,
                    status=Registration.STATUS_WAITLISTED,
                    attendance_status=Registration.ATTENDANCE_PENDING,
                    checkin_token=generate_checkin_token(),
                )
                db.session.add(registration)

            create_notification(
                user_id=user_id,
                title=f"Added to Waitlist: {event.title}",
                message=f"You have been placed on the waitlist for '{event.title}'. You will be promoted automatically if a space opens.",
                category="info",
                link_url=f"/events/{event.id}",
            )

            db.session.commit()
            return registration
        except ServiceError:
            db.session.rollback()
            raise


def promote_waitlist_for_event(event_id: int) -> list[Registration]:
    """Promote earliest waitlisted students up to available capacity."""
    lock_ctx = _sqlite_registration_lock if _is_sqlite_session() else nullcontext()
    with lock_ctx:
        _begin_immediate_if_sqlite()
        event = db.session.get(Event, event_id)
        if (
            event is None
            or event.status != Event.STATUS_PUBLISHED
            or current_time() >= event.start_datetime
        ):
            return []

        active_count = db.session.scalar(
            db.select(func.count(Registration.id)).where(
                Registration.event_id == event_id,
                Registration.status == Registration.STATUS_REGISTERED,
            )
        )
        open_slots = max(0, event.capacity - active_count)
        if open_slots <= 0:
            return []

        waitlisted = db.session.scalars(
            db.select(Registration)
            .where(
                Registration.event_id == event_id,
                Registration.status == Registration.STATUS_WAITLISTED,
            )
            .order_by(Registration.registration_date.asc(), Registration.id.asc())
            .limit(open_slots)
        ).all()

        if not waitlisted:
            return []

        now = current_time()
        for reg in waitlisted:
            reg.status = Registration.STATUS_REGISTERED
            reg.registration_date = now
            reg.attendance_status = Registration.ATTENDANCE_PENDING
            create_notification(
                user_id=reg.user_id,
                title=f"Waitlist Spot Confirmed: {event.title}",
                message=(
                    f"A space opened up and your registration for '{event.title}' "
                    f"on {event.start_datetime.strftime('%b %d, %Y %H:%M')} is now confirmed!"
                ),
                category="success",
                link_url=f"/events/{event.id}",
            )

        db.session.commit()
        return waitlisted


def cancel_registration(user_id: int, registration_id: int) -> Registration:
    """Cancel an eligible registration or waitlist entry and promote next waitlisted student."""
    registration = db.session.get(Registration, registration_id)
    if registration is None or registration.user_id != user_id:
        raise ServiceError("Registration record not found.")

    if registration.status == Registration.STATUS_CANCELLED:
        raise ServiceError("This registration has already been cancelled.")

    if registration.event.status == Event.STATUS_CANCELLED:
        raise ServiceError("Cannot cancel a registration for an already cancelled event.")

    if registration.attendance_status == Registration.ATTENDANCE_PRESENT:
        raise ServiceError("Cannot cancel a registration after attendance has been marked.")

    if current_time() >= registration.event.start_datetime:
        raise ServiceError("Cancellation is no longer available once the event has started.")

    was_registered = registration.status == Registration.STATUS_REGISTERED
    event_id = registration.event_id
    registration.status = Registration.STATUS_CANCELLED
    db.session.commit()

    if was_registered:
        promote_waitlist_for_event(event_id)

    return registration


def update_attendance(
    registration_id: int,
    attendance_status: str,
    *,
    actor_id: int | None = None,
) -> Registration:
    """Update attendance status for an active event registration."""
    allowed = {
        Registration.ATTENDANCE_PENDING,
        Registration.ATTENDANCE_PRESENT,
        Registration.ATTENDANCE_ABSENT,
    }
    if attendance_status not in allowed:
        raise ServiceError("Invalid attendance status selected.")

    registration = db.session.get(Registration, registration_id)
    if registration is None:
        raise ServiceError("Registration record not found.")

    if registration.status != Registration.STATUS_REGISTERED:
        raise ServiceError("Attendance can only be updated for active registrations.")

    if registration.event.status != Event.STATUS_PUBLISHED:
        raise ServiceError("Attendance can only be recorded for published events.")

    registration.attendance_status = attendance_status
    log_audit_action(
        actor_id=actor_id,
        action="ATTENDANCE_UPDATED",
        target_type="Registration",
        target_id=registration.id,
        details=f"Marked {registration.user.email} as '{attendance_status}' for '{registration.event.title}'.",
    )
    db.session.commit()
    return registration


def bulk_update_attendance(
    *,
    event_id: int,
    registration_ids: list[int],
    attendance_status: str,
    actor_id: int | None = None,
) -> int:
    """Bulk update attendance status for selected active registrations on an event."""
    allowed = {
        Registration.ATTENDANCE_PENDING,
        Registration.ATTENDANCE_PRESENT,
        Registration.ATTENDANCE_ABSENT,
    }
    if attendance_status not in allowed:
        raise ServiceError("Invalid attendance status selected.")

    event = db.session.get(Event, event_id)
    if event is None or event.status != Event.STATUS_PUBLISHED:
        raise ServiceError("Attendance can only be updated for published events.")

    if not registration_ids:
        raise ServiceError("Select at least one registered attendee.")

    registrations = db.session.scalars(
        db.select(Registration).where(
            Registration.event_id == event_id,
            Registration.id.in_(registration_ids),
            Registration.status == Registration.STATUS_REGISTERED,
        )
    ).all()

    if not registrations:
        raise ServiceError("No eligible active registrations matched your selection.")

    for reg in registrations:
        reg.attendance_status = attendance_status

    log_audit_action(
        actor_id=actor_id,
        action="ATTENDANCE_BULK_UPDATED",
        target_type="Event",
        target_id=event.id,
        details=f"Bulk marked {len(registrations)} attendee(s) as '{attendance_status}' on '{event.title}'.",
    )
    db.session.commit()
    return len(registrations)


def mark_pending_absent(*, event_id: int, actor_id: int | None = None) -> int:
    """Mark all pending active registrations for an event as absent."""
    event = db.session.get(Event, event_id)
    if event is None or event.status != Event.STATUS_PUBLISHED:
        raise ServiceError("Attendance can only be updated for published events.")

    pending_regs = db.session.scalars(
        db.select(Registration).where(
            Registration.event_id == event_id,
            Registration.status == Registration.STATUS_REGISTERED,
            Registration.attendance_status == Registration.ATTENDANCE_PENDING,
        )
    ).all()

    if not pending_regs:
        raise ServiceError("There are no pending attendees left to mark absent.")

    for reg in pending_regs:
        reg.attendance_status = Registration.ATTENDANCE_ABSENT

    log_audit_action(
        actor_id=actor_id,
        action="ATTENDANCE_PENDING_ABSENT",
        target_type="Event",
        target_id=event.id,
        details=f"Marked {len(pending_regs)} pending attendee(s) absent on '{event.title}'.",
    )
    db.session.commit()
    return len(pending_regs)


def checkin_by_token(
    *,
    event_id: int,
    token: str,
    actor_id: int | None = None,
) -> Registration:
    """Verify a QR pass token for an event and mark the student Present."""
    cleaned_token = (token or "").strip()
    if not cleaned_token:
        raise ServiceError("Please enter or scan a valid check-in pass code.")

    event = db.session.get(Event, event_id)
    if event is None:
        raise ServiceError("Event not found.")
    if event.status != Event.STATUS_PUBLISHED:
        raise ServiceError("Check-in is only available for published events.")

    registration = db.session.scalar(
        db.select(Registration).where(
            Registration.checkin_token == cleaned_token,
            Registration.event_id == event_id,
        )
    )
    if registration is None:
        raise ServiceError("Invalid check-in pass code for this event.")
    if registration.status != Registration.STATUS_REGISTERED:
        raise ServiceError(
            f"This pass belongs to a {registration.status} registration and cannot be checked in."
        )

    registration.attendance_status = Registration.ATTENDANCE_PRESENT
    log_audit_action(
        actor_id=actor_id,
        action="QR_CHECKIN",
        target_type="Registration",
        target_id=registration.id,
        details=f"Checked in {registration.user.email} via QR token for '{event.title}'.",
    )
    db.session.commit()
    return registration


def generate_qr_svg(payload: str) -> str:
    """Render a crisp inline SVG QR code without requiring Pillow."""
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
    return img.to_string(encoding="unicode")


def _safe_csv_cell(value: object) -> str:
    """Prevent spreadsheet formula injection on exported CSV cells."""
    text_val = str(value or "")
    if text_val and text_val[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text_val
    return text_val


def export_attendees_csv(event: Event) -> str:
    """Export registered and waitlisted attendees for an event as UTF-8 BOM CSV."""
    rows = db.session.scalars(
        db.select(Registration)
        .where(Registration.event_id == event.id)
        .order_by(Registration.status.asc(), Registration.registration_date.asc())
    ).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Student Name",
            "Email",
            "Registration Status",
            "Attendance Status",
            "Registered At",
            "Check-In Code",
        ]
    )
    for reg in rows:
        writer.writerow(
            [
                _safe_csv_cell(reg.user.full_name),
                _safe_csv_cell(reg.user.email),
                _safe_csv_cell(reg.status.title()),
                _safe_csv_cell(reg.attendance_status.title()),
                _safe_csv_cell(reg.registration_date.strftime("%Y-%m-%d %H:%M:%S")),
                _safe_csv_cell(reg.checkin_token),
            ]
        )

    return "\ufeff" + buf.getvalue()


def get_student_registration_for_event(
    user_id: int, event_id: int
) -> Registration | None:
    """Return a student's registration record for a specific event, if any."""
    return db.session.scalar(
        db.select(Registration).where(
            Registration.user_id == user_id,
            Registration.event_id == event_id,
        )
    )
