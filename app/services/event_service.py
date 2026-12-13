"""Business logic for event lifecycle management, discovery, announcements, feedback, and ICS."""

from datetime import datetime, time, timedelta
from typing import Optional

from sqlalchemy import func, or_

from app.extensions import db
from app.models import (
    Bookmark,
    Event,
    EventAnnouncement,
    EventFeedback,
    Registration,
    current_time,
)
from app.services import ServiceError
from app.services.audit_service import log_audit_action
from app.services.notification_service import notify_event_participants


def _escape_like(term: str) -> str:
    """Escape SQL LIKE wildcard characters in user search input."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def validate_event_inputs(
    *,
    title: str,
    description: str,
    category: str,
    department: str,
    venue: str,
    start_datetime: datetime,
    end_datetime: datetime,
    capacity: int,
    allowed_categories: list[str],
    allowed_departments: list[str],
) -> dict:
    """Validate and normalize event attributes before persistence."""
    cleaned_title = (title or "").strip()
    cleaned_description = (description or "").strip()
    cleaned_category = (category or "").strip()
    cleaned_department = (department or "All Students").strip()
    cleaned_venue = (venue or "").strip()

    if len(cleaned_title) < 3 or len(cleaned_title) > 160:
        raise ServiceError("Event title must be between 3 and 160 characters.")
    if len(cleaned_description) < 10:
        raise ServiceError("Event description must be at least 10 characters long.")
    if cleaned_category not in allowed_categories:
        raise ServiceError("Please select a valid event category.")
    if cleaned_department not in allowed_departments:
        raise ServiceError("Please select a valid department or audience.")
    if len(cleaned_venue) < 2 or len(cleaned_venue) > 160:
        raise ServiceError("Event venue must be between 2 and 160 characters.")
    if not isinstance(start_datetime, datetime) or not isinstance(end_datetime, datetime):
        raise ServiceError("Valid start and end dates/times are required.")
    if end_datetime <= start_datetime:
        raise ServiceError("End date and time must be after the start date and time.")
    if capacity is None or int(capacity) < 1:
        raise ServiceError("Event capacity must be at least 1.")

    return {
        "title": cleaned_title,
        "description": cleaned_description,
        "category": cleaned_category,
        "department": cleaned_department,
        "venue": cleaned_venue,
        "start_datetime": start_datetime.replace(microsecond=0),
        "end_datetime": end_datetime.replace(microsecond=0),
        "capacity": int(capacity),
    }


def create_event(
    *,
    creator_id: int,
    title: str,
    description: str,
    category: str,
    venue: str,
    start_datetime: datetime,
    end_datetime: datetime,
    capacity: int,
    allowed_categories: list[str],
    department: str = "All Students",
    allowed_departments: list[str] | None = None,
    status: str = Event.STATUS_DRAFT,
) -> Event:
    """Create a new university event."""
    if status not in (Event.STATUS_DRAFT, Event.STATUS_PUBLISHED):
        raise ServiceError("New events can only be created as draft or published.")

    departments = allowed_departments or ["All Students"]
    data = validate_event_inputs(
        title=title,
        description=description,
        category=category,
        department=department,
        venue=venue,
        start_datetime=start_datetime,
        end_datetime=end_datetime,
        capacity=capacity,
        allowed_categories=allowed_categories,
        allowed_departments=departments,
    )

    event = Event(
        **data,
        status=status,
        created_by=creator_id,
    )
    db.session.add(event)
    db.session.flush()
    log_audit_action(
        actor_id=creator_id,
        action="EVENT_CREATED",
        target_type="Event",
        target_id=event.id,
        details=f"Created event '{event.title}' ({event.status}, capacity={event.capacity}).",
    )
    db.session.commit()
    return event


def update_event(
    event: Event,
    *,
    actor_id: int | None = None,
    title: str,
    description: str,
    category: str,
    venue: str,
    start_datetime: datetime,
    end_datetime: datetime,
    capacity: int,
    allowed_categories: list[str],
    department: str = "All Students",
    allowed_departments: list[str] | None = None,
) -> Event:
    """Update an existing event while preserving capacity integrity and promoting waitlist if expanded."""
    if event.status == Event.STATUS_CANCELLED:
        raise ServiceError("Cancelled events cannot be edited.")

    departments = allowed_departments or ["All Students"]
    data = validate_event_inputs(
        title=title,
        description=description,
        category=category,
        department=department,
        venue=venue,
        start_datetime=start_datetime,
        end_datetime=end_datetime,
        capacity=capacity,
        allowed_categories=allowed_categories,
        allowed_departments=departments,
    )

    active_count = event.active_registrations_count
    if data["capacity"] < active_count:
        raise ServiceError(
            f"Capacity cannot be reduced below the {active_count} active registrations."
        )

    old_capacity = event.capacity
    for key, value in data.items():
        setattr(event, key, value)

    log_audit_action(
        actor_id=actor_id,
        action="EVENT_UPDATED",
        target_type="Event",
        target_id=event.id,
        details=f"Updated event '{event.title}' (capacity {old_capacity} -> {event.capacity}).",
    )
    db.session.commit()

    if event.capacity > old_capacity and event.status == Event.STATUS_PUBLISHED:
        from app.services.registration_service import promote_waitlist_for_event

        promote_waitlist_for_event(event.id)

    return event


def publish_event(event: Event, *, actor_id: int | None = None) -> Event:
    """Publish a draft event so students can discover and register for it."""
    if event.status == Event.STATUS_CANCELLED:
        raise ServiceError("Cancelled events cannot be published.")
    if event.status == Event.STATUS_PUBLISHED:
        raise ServiceError("Event is already published.")

    event.status = Event.STATUS_PUBLISHED
    log_audit_action(
        actor_id=actor_id,
        action="EVENT_PUBLISHED",
        target_type="Event",
        target_id=event.id,
        details=f"Published event '{event.title}'.",
    )
    db.session.commit()
    return event


def unpublish_event(event: Event, *, actor_id: int | None = None) -> Event:
    """Revert a published event back to draft."""
    if event.status == Event.STATUS_CANCELLED:
        raise ServiceError("Cancelled events cannot be unpublished.")
    if event.status == Event.STATUS_DRAFT:
        raise ServiceError("Event is already a draft.")
    if event.active_registrations_count > 0 or event.waitlisted_count > 0:
        raise ServiceError(
            "Cannot unpublish an event that already has active or waitlisted registrations. Cancel it instead if it will not take place."
        )

    event.status = Event.STATUS_DRAFT
    log_audit_action(
        actor_id=actor_id,
        action="EVENT_UNPUBLISHED",
        target_type="Event",
        target_id=event.id,
        details=f"Reverted event '{event.title}' to draft.",
    )
    db.session.commit()
    return event


def cancel_event(event: Event, *, actor_id: int | None = None) -> Event:
    """Cancel an event, notify registered/waitlisted students, and preserve history."""
    if event.status == Event.STATUS_CANCELLED:
        raise ServiceError("Event is already cancelled.")

    event.status = Event.STATUS_CANCELLED
    notify_event_participants(
        event_id=event.id,
        title=f"Event Cancelled: {event.title}",
        message=(
            f"The event '{event.title}' scheduled for "
            f"{event.start_datetime.strftime('%b %d, %Y %H:%M')} at {event.venue} has been cancelled."
        ),
        category="warning",
        link_url=f"/events/{event.id}",
    )
    log_audit_action(
        actor_id=actor_id,
        action="EVENT_CANCELLED",
        target_type="Event",
        target_id=event.id,
        details=f"Cancelled event '{event.title}' and notified participants.",
    )
    db.session.commit()
    return event


def delete_event(event: Event, *, actor_id: int | None = None) -> None:
    """Delete an event only when it has no registration records."""
    if event.registrations.count() > 0:
        raise ServiceError(
            "Events with existing registrations cannot be deleted. Cancel the event to preserve registration history."
        )

    title = event.title
    event_id = event.id
    db.session.delete(event)
    log_audit_action(
        actor_id=actor_id,
        action="EVENT_DELETED",
        target_type="Event",
        target_id=event_id,
        details=f"Permanently deleted unused event '{title}'.",
    )
    db.session.commit()


def post_event_announcement(
    *,
    event: Event,
    author_id: int,
    title: str,
    message: str,
) -> EventAnnouncement:
    """Publish an administrative announcement on an event and notify participants."""
    cleaned_title = (title or "").strip()
    cleaned_message = (message or "").strip()
    if len(cleaned_title) < 3 or len(cleaned_title) > 140:
        raise ServiceError("Announcement title must be between 3 and 140 characters.")
    if len(cleaned_message) < 5:
        raise ServiceError("Announcement message must be at least 5 characters.")

    announcement = EventAnnouncement(
        event_id=event.id,
        author_id=author_id,
        title=cleaned_title,
        message=cleaned_message,
    )
    db.session.add(announcement)
    notify_event_participants(
        event_id=event.id,
        title=f"Update for {event.title}: {cleaned_title}",
        message=cleaned_message,
        category="info",
        link_url=f"/events/{event.id}",
    )
    log_audit_action(
        actor_id=author_id,
        action="ANNOUNCEMENT_POSTED",
        target_type="Event",
        target_id=event.id,
        details=f"Posted announcement '{cleaned_title}' on '{event.title}'.",
    )
    db.session.commit()
    return announcement


def toggle_bookmark(user_id: int, event_id: int) -> bool:
    """Toggle saved bookmark for an event; returns True if now bookmarked."""
    event = db.session.get(Event, event_id)
    if event is None or event.status == Event.STATUS_DRAFT:
        raise ServiceError("Event not found.")

    existing = db.session.scalar(
        db.select(Bookmark).where(
            Bookmark.user_id == user_id,
            Bookmark.event_id == event_id,
        )
    )
    if existing is not None:
        db.session.delete(existing)
        db.session.commit()
        return False

    db.session.add(Bookmark(user_id=user_id, event_id=event_id))
    db.session.commit()
    return True


def submit_event_feedback(
    *,
    user_id: int,
    event_id: int,
    rating: int,
    comment: str | None = None,
) -> EventFeedback:
    """Submit or update feedback for an event the student attended."""
    if rating not in (1, 2, 3, 4, 5):
        raise ServiceError("Rating must be between 1 and 5 stars.")

    reg = db.session.scalar(
        db.select(Registration).where(
            Registration.user_id == user_id,
            Registration.event_id == event_id,
        )
    )
    if (
        reg is None
        or reg.status != Registration.STATUS_REGISTERED
        or reg.attendance_status != Registration.ATTENDANCE_PRESENT
    ):
        raise ServiceError("Only verified attendees marked Present can submit event feedback.")

    cleaned_comment = (comment or "").strip() or None
    existing = db.session.scalar(
        db.select(EventFeedback).where(
            EventFeedback.user_id == user_id,
            EventFeedback.event_id == event_id,
        )
    )
    if existing is not None:
        existing.rating = rating
        existing.comment = cleaned_comment
        db.session.commit()
        return existing

    feedback = EventFeedback(
        event_id=event_id,
        user_id=user_id,
        rating=rating,
        comment=cleaned_comment,
    )
    db.session.add(feedback)
    db.session.commit()
    return feedback


def build_ics_calendar(event: Event) -> str:
    """Build an RFC 5545 iCalendar (.ics) payload for an event."""

    def _escape_ics(value: str) -> str:
        return (
            value.replace("\\", "\\\\")
            .replace(";", "\\;")
            .replace(",", "\\,")
            .replace("\r\n", "\\n")
            .replace("\n", "\\n")
        )

    dt_start = event.start_datetime.strftime("%Y%m%dT%H%M%S")
    dt_end = event.end_datetime.strftime("%Y%m%dT%H%M%S")
    dt_stamp = current_time().strftime("%Y%m%dT%H%M%S")
    status_val = "CANCELLED" if event.status == Event.STATUS_CANCELLED else "CONFIRMED"

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//CampusConnect//University Events//EN",
        "CALSCALE:GREGORIAN",
        "BEGIN:VEVENT",
        f"UID:campusconnect-event-{event.id}@campusconnect.local",
        f"DTSTAMP:{dt_stamp}",
        f"DTSTART:{dt_start}",
        f"DTEND:{dt_end}",
        f"SUMMARY:{_escape_ics(event.title)}",
        f"LOCATION:{_escape_ics(event.venue)}",
        f"DESCRIPTION:{_escape_ics(event.description)}",
        f"CATEGORIES:{_escape_ics(event.category)}",
        f"STATUS:{status_val}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(lines) + "\r\n"


def list_discoverable_events(
    *,
    search: Optional[str] = None,
    category: Optional[str] = None,
    department: Optional[str] = None,
    date_filter: Optional[str] = None,
    status_filter: Optional[str] = None,
    sort_by: str = "soonest",
) -> list[Event]:
    """Return published and cancelled events matching search, filter, and sort criteria."""
    query = db.select(Event).where(Event.status != Event.STATUS_DRAFT)

    if search:
        cleaned = search.strip()
        if cleaned:
            pattern = f"%{_escape_like(cleaned)}%"
            query = query.where(
                or_(
                    Event.title.ilike(pattern, escape="\\"),
                    Event.description.ilike(pattern, escape="\\"),
                )
            )

    if category and category.strip() and category != "all":
        query = query.where(Event.category == category.strip())

    if department and department.strip() and department != "all":
        query = query.where(Event.department == department.strip())

    now = current_time()
    if date_filter and date_filter.strip():
        df = date_filter.strip()
        if df == "today":
            day_start = datetime.combine(now.date(), time.min)
            day_end = datetime.combine(now.date(), time.max)
            query = query.where(
                Event.start_datetime >= day_start,
                Event.start_datetime <= day_end,
            )
        elif df == "week":
            week_start = datetime.combine(now.date(), time.min)
            week_end = week_start + timedelta(days=7)
            query = query.where(
                Event.start_datetime >= week_start,
                Event.start_datetime <= week_end,
            )
        elif df == "upcoming":
            query = query.where(Event.start_datetime > now)
        elif df == "past":
            query = query.where(Event.end_datetime < now)
        else:
            try:
                parsed_date = datetime.strptime(df, "%Y-%m-%d").date()
                day_start = datetime.combine(parsed_date, time.min)
                day_end = datetime.combine(parsed_date, time.max)
                query = query.where(
                    Event.start_datetime <= day_end,
                    Event.end_datetime >= day_start,
                )
            except ValueError:
                pass

    if sort_by == "newest":
        query = query.order_by(Event.created_at.desc())
    else:
        query = query.order_by(Event.start_datetime.asc())

    events = db.session.scalars(query).all()

    if status_filter and status_filter.strip() and status_filter != "all":
        sf = status_filter.strip()
        events = [event for event in events if event.display_status == sf]

    if sort_by == "popular":
        events = sorted(
            events,
            key=lambda e: e.active_registrations_count,
            reverse=True,
        )

    return events


def list_admin_events(
    *,
    search: Optional[str] = None,
    status_filter: Optional[str] = None,
    category: Optional[str] = None,
    department: Optional[str] = None,
) -> list[Event]:
    """List all events for administrators with optional filtering."""
    query = db.select(Event)

    if search and search.strip():
        pattern = f"%{_escape_like(search.strip())}%"
        query = query.where(
            or_(
                Event.title.ilike(pattern, escape="\\"),
                Event.venue.ilike(pattern, escape="\\"),
            )
        )

    if status_filter and status_filter != "all":
        query = query.where(Event.status == status_filter)

    if category and category != "all":
        query = query.where(Event.category == category)

    if department and department != "all":
        query = query.where(Event.department == department)

    return db.session.scalars(
        query.order_by(Event.start_datetime.desc(), Event.created_at.desc())
    ).all()
