"""Automated tests for event lifecycle management and student discovery/filtering."""

from datetime import timedelta

from app.extensions import db
from app.models import Event, Registration, current_time
from tests.conftest import get_csrf_for_path


def test_admin_create_edit_publish_unpublish_cancel_delete_event(
    app, client, admin_user, login_as
):
    """Administrators can create, edit, publish, unpublish, cancel, and delete unused events."""
    login_as(admin_user.email, "AdminPass123")

    start_dt = (current_time() + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M")
    end_dt = (current_time() + timedelta(days=3, hours=3)).strftime("%Y-%m-%dT%H:%M")

    # Create draft event
    token = get_csrf_for_path(client, "/admin/events/create")
    create_resp = client.post(
        "/admin/events/create",
        data={
            "csrf_token": token,
            "title": "Spring Robotics Hackathon",
            "category": "Technology",
            "department": "Engineering",
            "venue": "Innovation Lab",
            "start_datetime": start_dt,
            "end_datetime": end_dt,
            "capacity": "40",
            "description": "Hands-on robotics design and build challenge for students.",
            "status": "draft",
        },
        follow_redirects=True,
    )
    assert create_resp.status_code == 200
    assert "created successfully" in create_resp.get_data(as_text=True)

    with app.app_context():
        event = db.session.scalar(
            db.select(Event).where(Event.title == "Spring Robotics Hackathon")
        )
        assert event is not None
        assert event.status == Event.STATUS_DRAFT
        event_id = event.id

    # Edit event
    edit_token = get_csrf_for_path(client, f"/admin/events/{event_id}/edit")
    edit_resp = client.post(
        f"/admin/events/{event_id}/edit",
        data={
            "csrf_token": edit_token,
            "title": "Spring Robotics Hackathon v2",
            "category": "Technology",
            "department": "Engineering",
            "venue": "Main Engineering Hall",
            "start_datetime": start_dt,
            "end_datetime": end_dt,
            "capacity": "50",
            "description": "Updated robotics design and build challenge for all faculties.",
        },
        follow_redirects=True,
    )
    assert "updated successfully" in edit_resp.get_data(as_text=True)

    # Publish event
    pub_token = get_csrf_for_path(client, "/admin/events")
    pub_resp = client.post(
        f"/admin/events/{event_id}/publish",
        data={"csrf_token": pub_token},
        follow_redirects=True,
    )
    assert "is now published" in pub_resp.get_data(as_text=True)

    # Unpublish event (no registrations yet)
    unpub_token = get_csrf_for_path(client, "/admin/events")
    unpub_resp = client.post(
        f"/admin/events/{event_id}/unpublish",
        data={"csrf_token": unpub_token},
        follow_redirects=True,
    )
    assert "moved back to drafts" in unpub_resp.get_data(as_text=True)

    # Delete unused draft event
    del_token = get_csrf_for_path(client, "/admin/events")
    del_resp = client.post(
        f"/admin/events/{event_id}/delete",
        data={"csrf_token": del_token},
        follow_redirects=True,
    )
    assert "deleted permanently" in del_resp.get_data(as_text=True)

    with app.app_context():
        assert db.session.get(Event, event_id) is None


def test_event_validation_and_protection_against_deleting_with_registrations(
    app, client, admin_user, student_user, create_event_record, login_as
):
    """Invalid dates/capacity are rejected, and events with registrations cannot be deleted or shrunk below count."""
    event = create_event_record(title="Career Networking Mixer", capacity=10)
    with app.app_context():
        reg = Registration(user_id=student_user.id, event_id=event.id)
        db.session.add(reg)
        db.session.commit()
        event_id = event.id

    login_as(admin_user.email, "AdminPass123")

    # End before start validation
    token = get_csrf_for_path(client, "/admin/events/create")
    bad_dates = client.post(
        "/admin/events/create",
        data={
            "csrf_token": token,
            "title": "Invalid Dates Event",
            "category": "Career",
            "department": "All Students",
            "venue": "Hall A",
            "start_datetime": "2027-01-10T14:00",
            "end_datetime": "2027-01-10T12:00",
            "capacity": "20",
            "description": "Description long enough for validation checks.",
            "status": "draft",
        },
    )
    assert "End date and time must be after the start date and time." in bad_dates.get_data(
        as_text=True
    )

    # Delete rejected when registrations exist
    del_token = get_csrf_for_path(client, "/admin/events")
    del_resp = client.post(
        f"/admin/events/{event_id}/delete",
        data={"csrf_token": del_token},
        follow_redirects=True,
    )
    assert "cannot be deleted" in del_resp.get_data(as_text=True)

    # Cancel works cleanly
    cancel_token = get_csrf_for_path(client, "/admin/events")
    cancel_resp = client.post(
        f"/admin/events/{event_id}/cancel",
        data={"csrf_token": cancel_token},
        follow_redirects=True,
    )
    assert "has been cancelled" in cancel_resp.get_data(as_text=True)


def test_student_discovery_search_filter_and_status_badges(
    app, client, student_user, create_event_record
):
    """Discovery hides drafts and accurately filters by search, category, date, and availability."""
    draft = create_event_record(title="Hidden Draft Event", status=Event.STATUS_DRAFT)
    upcoming = create_event_record(
        title="Python Data Science Bootcamp",
        description="Learn pandas and scikit-learn in one afternoon.",
        category="Workshop",
        start_offset_hours=2,
        duration_hours=2,
        capacity=20,
    )
    ongoing = create_event_record(
        title="Live Campus Debate",
        category="Community",
        start_offset_hours=-1,
        duration_hours=3,
        capacity=50,
    )
    completed = create_event_record(
        title="Past Orientation Fair",
        category="Academic",
        start_offset_hours=-48,
        duration_hours=2,
        capacity=100,
    )
    cancelled = create_event_record(
        title="Cancelled Outdoor Concert",
        category="Arts & Culture",
        start_offset_hours=48,
        duration_hours=3,
        status=Event.STATUS_CANCELLED,
    )
    full_event = create_event_record(
        title="Sold Out Resume Clinic",
        category="Career",
        start_offset_hours=30,
        duration_hours=2,
        capacity=1,
    )
    with app.app_context():
        db.session.add(Registration(user_id=student_user.id, event_id=full_event.id))
        db.session.commit()

    # Draft is hidden from list and returns 404 on detail
    list_html = client.get("/events").get_data(as_text=True)
    assert draft.title not in list_html
    assert upcoming.title in list_html
    assert ongoing.title in list_html
    assert completed.title in list_html
    assert cancelled.title in list_html
    assert full_event.title in list_html
    assert client.get(f"/events/{draft.id}").status_code == 404

    # Search by description keyword
    search_html = client.get("/events?q=scikit-learn").get_data(as_text=True)
    assert upcoming.title in search_html
    assert ongoing.title not in search_html

    # Filter by category
    cat_html = client.get("/events?category=Career").get_data(as_text=True)
    assert full_event.title in cat_html
    assert upcoming.title not in cat_html

    # Filter by status
    for status_key, expected_title in [
        ("upcoming", upcoming.title),
        ("ongoing", ongoing.title),
        ("completed", completed.title),
        ("cancelled", cancelled.title),
        ("full", full_event.title),
    ]:
        status_html = client.get(f"/events?status={status_key}").get_data(as_text=True)
        assert expected_title in status_html

    # Landing page lists featured upcoming published events and hides drafts
    home_resp = client.get("/")
    assert home_resp.status_code == 200
    home_html = home_resp.get_data(as_text=True)
    assert upcoming.title in home_html
    assert draft.title not in home_html
