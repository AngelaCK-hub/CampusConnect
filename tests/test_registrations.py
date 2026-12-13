"""Automated tests for event registration, capacity, concurrency, and cancellation."""

from concurrent.futures import ThreadPoolExecutor

from app import create_app
from app.extensions import db
from app.models import Event, Registration, User
from app.services import ServiceError
from app.services.registration_service import register_student
from tests.conftest import get_csrf_for_path


def test_student_register_duplicate_and_full_event_rejection(
    app, client, student_user, second_student, create_event_record, login_as
):
    """Students can register once; duplicate and full-capacity registrations are rejected."""
    event = create_event_record(title="Limited Robotics Lab", capacity=1)
    event_id = event.id

    login_as(student_user.email, "StudentPass123")
    token = get_csrf_for_path(client, f"/events/{event_id}")
    reg_resp = client.post(
        f"/events/{event_id}/register",
        data={"csrf_token": token},
        follow_redirects=True,
    )
    assert "You are registered for" in reg_resp.get_data(as_text=True)
    assert "1 student currently registered." in reg_resp.get_data(as_text=True)
    assert "Fully Booked" in reg_resp.get_data(as_text=True)

    # Duplicate registration attempt via service/HTTP
    with app.app_context():
        try:
            register_student(student_user.id, event_id)
            assert False, "Expected duplicate registration to fail"
        except ServiceError as exc:
            assert "already registered" in str(exc)

    # Second student rejected because capacity is 1
    logout_token = get_csrf_for_path(client, "/student/dashboard")
    client.post("/logout", data={"csrf_token": logout_token})
    login_as(second_student.email, "StudentPass123")
    token2 = get_csrf_for_path(client, f"/events/{event_id}")
    full_resp = client.post(
        f"/events/{event_id}/register",
        data={"csrf_token": token2},
        follow_redirects=True,
    )
    assert "fully booked" in full_resp.get_data(as_text=True)


def test_unavailable_event_registration_rejected(
    app, student_user, create_event_record
):
    """Draft, cancelled, ongoing, and completed events reject new registrations."""
    draft = create_event_record(title="Draft", status=Event.STATUS_DRAFT)
    cancelled = create_event_record(title="Cancelled", status=Event.STATUS_CANCELLED)
    ongoing = create_event_record(
        title="Ongoing", start_offset_hours=-1, duration_hours=3
    )
    completed = create_event_record(
        title="Completed", start_offset_hours=-10, duration_hours=2
    )

    with app.app_context():
        for evt in (draft, cancelled, ongoing, completed):
            try:
                register_student(student_user.id, evt.id)
                assert False, f"Expected registration to fail for {evt.title}"
            except ServiceError:
                pass


def test_student_cancellation_frees_space_and_preserves_history(
    app, client, student_user, second_student, create_event_record, login_as
):
    """Cancelling frees a seat for another student and retains history."""
    event = create_event_record(title="Cloud Engineering Talk", capacity=1)
    event_id = event.id

    with app.app_context():
        reg = register_student(student_user.id, event_id)
        reg_id = reg.id

    login_as(student_user.email, "StudentPass123")
    cancel_token = get_csrf_for_path(client, "/student/dashboard")
    cancel_resp = client.post(
        f"/registrations/{reg_id}/cancel",
        data={"csrf_token": cancel_token},
        follow_redirects=True,
    )
    assert "has been cancelled" in cancel_resp.get_data(as_text=True)

    # Check history preserves the cancelled registration
    history_resp = client.get("/student/history")
    history_html = history_resp.get_data(as_text=True)
    assert "Cloud Engineering Talk" in history_html
    assert "Cancelled" in history_html

    # Seat is now available for second student
    with app.app_context():
        ev = db.session.get(Event, event_id)
        assert ev.available_spaces == 1
        second_reg = register_student(second_student.id, event_id)
        assert second_reg.status == Registration.STATUS_REGISTERED


def test_simultaneous_registration_respects_capacity(tmp_path):
    """Simultaneous registration threads on a 1-seat event allow exactly 1 winner."""
    db_file = tmp_path / "concurrent.db"
    test_app = create_app(
        "testing",
        config_overrides={
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_file}",
            "SQLALCHEMY_ENGINE_OPTIONS": {"connect_args": {"timeout": 15}},
        },
    )

    with test_app.app_context():
        db.create_all()
        admin = User(full_name="Admin", email="admin@u.edu", role=User.ROLE_ADMIN)
        admin.set_password("AdminPass123")
        s1 = User(full_name="S1", email="s1@u.edu", role=User.ROLE_STUDENT)
        s1.set_password("StudentPass123")
        s2 = User(full_name="S2", email="s2@u.edu", role=User.ROLE_STUDENT)
        s2.set_password("StudentPass123")
        db.session.add_all([admin, s1, s2])
        db.session.flush()

        from datetime import timedelta
        from app.models import current_time

        now = current_time()
        evt = Event(
            title="One-Seat Seminar",
            description="Exclusive seminar with single seat capacity.",
            category="Academic",
            venue="Room 1",
            start_datetime=now + timedelta(days=1),
            end_datetime=now + timedelta(days=1, hours=2),
            capacity=1,
            status=Event.STATUS_PUBLISHED,
            created_by=admin.id,
        )
        db.session.add(evt)
        db.session.commit()
        s1_id, s2_id, evt_id = s1.id, s2.id, evt.id

    def attempt_register(uid: int) -> str:
        with test_app.app_context():
            try:
                register_student(uid, evt_id)
                return "ok"
            except ServiceError:
                return "rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt_register, [s1_id, s2_id]))

    assert sorted(results) == ["ok", "rejected"]
    with test_app.app_context():
        active_count = db.session.get(Event, evt_id).active_registrations_count
        assert active_count == 1
