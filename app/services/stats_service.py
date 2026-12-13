"""Aggregation and analytics queries for student and admin dashboards."""

from sqlalchemy import func

from app.extensions import db
from app.models import Event, Registration, User, current_time


def get_student_dashboard_data(user_id: int) -> dict:
    """Compute personalised metrics and registration lists for a student."""
    now = current_time()
    registrations = db.session.scalars(
        db.select(Registration)
        .join(Event)
        .where(Registration.user_id == user_id)
        .order_by(Event.start_datetime.asc())
    ).all()

    upcoming_registrations = [
        r
        for r in registrations
        if r.status == Registration.STATUS_REGISTERED
        and r.event.status == Event.STATUS_PUBLISHED
        and r.event.end_datetime >= now
    ]
    past_registrations = sorted(
        [
            r
            for r in registrations
            if r.status == Registration.STATUS_CANCELLED
            or r.event.status == Event.STATUS_CANCELLED
            or r.event.end_datetime < now
        ],
        key=lambda r: r.event.start_datetime,
        reverse=True,
    )

    active_count = sum(
        1 for r in registrations if r.status == Registration.STATUS_REGISTERED
    )
    attended_count = sum(
        1
        for r in registrations
        if r.status == Registration.STATUS_REGISTERED
        and r.attendance_status == Registration.ATTENDANCE_PRESENT
    )
    cancelled_count = sum(
        1 for r in registrations if r.status == Registration.STATUS_CANCELLED
    )

    registered_active_event_ids = {
        r.event_id
        for r in registrations
        if r.status == Registration.STATUS_REGISTERED
    }
    recommended_events = [
        e
        for e in db.session.scalars(
            db.select(Event)
            .where(
                Event.status == Event.STATUS_PUBLISHED,
                Event.start_datetime > now,
            )
            .order_by(Event.start_datetime.asc())
        ).all()
        if e.id not in registered_active_event_ids and not e.is_full
    ][:4]

    return {
        "upcoming_registrations": upcoming_registrations,
        "past_registrations": past_registrations,
        "all_registrations": registrations,
        "upcoming_count": len(upcoming_registrations),
        "active_count": active_count,
        "attended_count": attended_count,
        "cancelled_count": cancelled_count,
        "recommended_events": recommended_events,
    }


def get_admin_dashboard_data() -> dict:
    """Compute real-time platform KPIs and Chart.js datasets for administrators."""
    now = current_time()

    total_events = db.session.scalar(db.select(func.count(Event.id))) or 0
    published_events = (
        db.session.scalar(
            db.select(func.count(Event.id)).where(
                Event.status == Event.STATUS_PUBLISHED
            )
        )
        or 0
    )
    upcoming_events_count = (
        db.session.scalar(
            db.select(func.count(Event.id)).where(
                Event.status == Event.STATUS_PUBLISHED,
                Event.start_datetime > now,
            )
        )
        or 0
    )
    total_students = (
        db.session.scalar(
            db.select(func.count(User.id)).where(User.role == User.ROLE_STUDENT)
        )
        or 0
    )

    total_active_registrations = (
        db.session.scalar(
            db.select(func.count(Registration.id)).where(
                Registration.status == Registration.STATUS_REGISTERED
            )
        )
        or 0
    )
    present_count = (
        db.session.scalar(
            db.select(func.count(Registration.id)).where(
                Registration.status == Registration.STATUS_REGISTERED,
                Registration.attendance_status == Registration.ATTENDANCE_PRESENT,
            )
        )
        or 0
    )
    absent_count = (
        db.session.scalar(
            db.select(func.count(Registration.id)).where(
                Registration.status == Registration.STATUS_REGISTERED,
                Registration.attendance_status == Registration.ATTENDANCE_ABSENT,
            )
        )
        or 0
    )
    pending_count = (
        db.session.scalar(
            db.select(func.count(Registration.id)).where(
                Registration.status == Registration.STATUS_REGISTERED,
                Registration.attendance_status == Registration.ATTENDANCE_PENDING,
            )
        )
        or 0
    )

    marked_total = present_count + absent_count
    attendance_rate = (
        round((present_count / marked_total) * 100, 1) if marked_total > 0 else 0.0
    )

    # Chart 1: Registrations by category
    category_rows = db.session.execute(
        db.select(
            Event.category,
            func.count(Registration.id),
        )
        .outerjoin(
            Registration,
            (Registration.event_id == Event.id)
            & (Registration.status == Registration.STATUS_REGISTERED),
        )
        .group_by(Event.category)
        .order_by(func.count(Registration.id).desc(), Event.category.asc())
    ).all()

    category_chart = {
        "labels": [row[0] for row in category_rows],
        "counts": [int(row[1]) for row in category_rows],
    }

    # Chart 2: Event capacity vs active registrations (up to 6 published events)
    published_list = db.session.scalars(
        db.select(Event)
        .where(Event.status == Event.STATUS_PUBLISHED)
        .order_by(Event.start_datetime.asc())
        .limit(6)
    ).all()

    capacity_chart = {
        "labels": [
            e.title[:22] + ("..." if len(e.title) > 22 else "")
            for e in published_list
        ],
        "registered": [e.active_registrations_count for e in published_list],
        "remaining": [e.available_spaces for e in published_list],
    }

    # Chart 3: Attendance breakdown
    attendance_chart = {
        "labels": ["Present", "Absent", "Pending"],
        "counts": [present_count, absent_count, pending_count],
    }

    recent_registrations = db.session.scalars(
        db.select(Registration)
        .order_by(Registration.registration_date.desc())
        .limit(8)
    ).all()

    return {
        "kpis": {
            "total_events": total_events,
            "published_events": published_events,
            "upcoming_events": upcoming_events_count,
            "total_students": total_students,
            "total_active_registrations": total_active_registrations,
            "present_count": present_count,
            "absent_count": absent_count,
            "pending_count": pending_count,
            "attendance_rate": attendance_rate,
        },
        "category_chart": category_chart,
        "capacity_chart": capacity_chart,
        "attendance_chart": attendance_chart,
        "recent_registrations": recent_registrations,
    }
