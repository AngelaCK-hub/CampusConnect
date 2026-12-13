"""Business logic for event lifecycle management and discovery."""

from datetime import datetime, time, timedelta
from typing import Optional

from sqlalchemy import func, or_

from app.extensions import db
from app.models import Event, Registration, current_time
from app.services import ServiceError


def _escape_like(term: str) -> str:
    """Escape SQL LIKE wildcard characters in user search input."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def validate_event_inputs(
    *,
    title: str,
    description: str,
    category: str,
    venue: str,
    start_datetime: datetime,
    end_datetime: datetime,
    capacity: int,
    allowed_categories: list[str],
) -> dict:
    """Validate and normalize event attributes before persistence."""
    cleaned_title = (title or "").strip()
    cleaned_description = (description or "").strip()
    cleaned_category = (category or "").strip()
    cleaned_venue = (venue or "").strip()

    if len(cleaned_title) < 3 or len(cleaned_title) > 160:
        raise ServiceError("Event title must be between 3 and 160 characters.")
    if len(cleaned_description) < 10:
        raise ServiceError("Event description must be at least 10 characters long.")
    if cleaned_category not in allowed_categories:
        raise ServiceError("Please select a valid event category.")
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
    status: str = Event.STATUS_DRAFT,
) -> Event:
    """Create a new university event."""
    if status not in (Event.STATUS_DRAFT, Event.STATUS_PUBLISHED):
        raise ServiceError("New events can only be created as draft or published.")

    data = validate_event_inputs(
        title=title,
        description=description,
        category=category,
        venue=venue,
        start_datetime=start_datetime,
        end_datetime=end_datetime,
        capacity=capacity,
        allowed_categories=allowed_categories,
    )

    event = Event(
        **data,
        status=status,
        created_by=creator_id,
    )
    db.session.add(event)
    db.session.commit()
    return event


def update_event(
    event: Event,
    *,
    title: str,
    description: str,
    category: str,
    venue: str,
    start_datetime: datetime,
    end_datetime: datetime,
    capacity: int,
    allowed_categories: list[str],
) -> Event:
    """Update an existing event while preserving registration capacity integrity."""
    if event.status == Event.STATUS_CANCELLED:
        raise ServiceError("Cancelled events cannot be edited.")

    data = validate_event_inputs(
        title=title,
        description=description,
        category=category,
        venue=venue,
        start_datetime=start_datetime,
        end_datetime=end_datetime,
        capacity=capacity,
        allowed_categories=allowed_categories,
    )

    active_count = event.active_registrations_count
    if data["capacity"] < active_count:
        raise ServiceError(
            f"Capacity cannot be reduced below the {active_count} active registrations."
        )

    for key, value in data.items():
        setattr(event, key, value)

    db.session.commit()
    return event


def publish_event(event: Event) -> Event:
    """Publish a draft event so students can discover and register for it."""
    if event.status == Event.STATUS_CANCELLED:
        raise ServiceError("Cancelled events cannot be published.")
    if event.status == Event.STATUS_PUBLISHED:
        raise ServiceError("Event is already published.")

    event.status = Event.STATUS_PUBLISHED
    db.session.commit()
    return event


def unpublish_event(event: Event) -> Event:
    """Revert a published event back to draft."""
    if event.status == Event.STATUS_CANCELLED:
        raise ServiceError("Cancelled events cannot be unpublished.")
    if event.status == Event.STATUS_DRAFT:
        raise ServiceError("Event is already a draft.")
    if event.active_registrations_count > 0:
        raise ServiceError(
            "Cannot unpublish an event that already has active registrations. Cancel it instead if it will not take place."
        )

    event.status = Event.STATUS_DRAFT
    db.session.commit()
    return event


def cancel_event(event: Event) -> Event:
    """Cancel an event while preserving its historical records."""
    if event.status == Event.STATUS_CANCELLED:
        raise ServiceError("Event is already cancelled.")

    event.status = Event.STATUS_CANCELLED
    db.session.commit()
    return event


def delete_event(event: Event) -> None:
    """Delete an event only when it has no registration records."""
    if event.registrations.count() > 0:
        raise ServiceError(
            "Events with existing registrations cannot be deleted. Cancel the event to preserve registration history."
        )

    db.session.delete(event)
    db.session.commit()


def list_discoverable_events(
    *,
    search: Optional[str] = None,
    category: Optional[str] = None,
    date_filter: Optional[str] = None,
    status_filter: Optional[str] = None,
) -> list[Event]:
    """Return published and cancelled events matching search and filter criteria."""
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

    events = db.session.scalars(
        query.order_by(Event.start_datetime.asc())
    ).all()

    if status_filter and status_filter.strip() and status_filter != "all":
        sf = status_filter.strip()
        events = [event for event in events if event.display_status == sf]

    return events


def list_admin_events(
    *,
    search: Optional[str] = None,
    status_filter: Optional[str] = None,
    category: Optional[str] = None,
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

    return db.session.scalars(
        query.order_by(Event.start_datetime.desc(), Event.created_at.desc())
    ).all()
