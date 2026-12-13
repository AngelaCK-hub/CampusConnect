"""Main landing page route."""

from flask import render_template
from sqlalchemy import func

from app.extensions import db
from app.main import main_bp
from app.models import Event, Registration, current_time


@main_bp.route("/")
def index():
    """Render the CampusConnect landing page with featured upcoming events."""
    now = current_time()
    featured_events = db.session.scalars(
        db.select(Event)
        .where(
            Event.status == Event.STATUS_PUBLISHED,
            Event.end_datetime >= now,
        )
        .order_by(Event.start_datetime.asc())
        .limit(6)
    ).all()

    upcoming_count = (
        db.session.scalar(
            db.select(func.count(Event.id)).where(
                Event.status == Event.STATUS_PUBLISHED,
                Event.end_datetime >= now,
            )
        )
        or 0
    )
    active_registrations_count = (
        db.session.scalar(
            db.select(func.count(Registration.id)).where(
                Registration.status == Registration.STATUS_REGISTERED
            )
        )
        or 0
    )

    return render_template(
        "main/index.html",
        featured_events=featured_events,
        upcoming_count=upcoming_count,
        active_registrations_count=active_registrations_count,
    )
