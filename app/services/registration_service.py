"""Business logic for atomic event registration, cancellation, and attendance."""

from contextlib import nullcontext
import threading

from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Event, Registration, User, current_time
from app.services import ServiceError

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
        session.execute(text("BEGIN IMMEDIATE"))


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
                registration = existing
            else:
                registration = Registration(
                    user_id=user_id,
                    event_id=event_id,
                    registration_date=now,
                    status=Registration.STATUS_REGISTERED,
                    attendance_status=Registration.ATTENDANCE_PENDING,
                )
                db.session.add(registration)

            db.session.commit()
            return registration
        except ServiceError:
            db.session.rollback()
            raise
        except IntegrityError as exc:
            db.session.rollback()
            raise ServiceError("Could not complete registration due to a duplicate or conflicting request.") from exc


def cancel_registration(user_id: int, registration_id: int) -> Registration:
    """Cancel an eligible student registration while preserving history."""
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

    registration.status = Registration.STATUS_CANCELLED
    db.session.commit()
    return registration


def update_attendance(registration_id: int, attendance_status: str) -> Registration:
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
    db.session.commit()
    return registration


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
