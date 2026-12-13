"""Automated tests for attendance tracking and dashboard statistics accuracy."""

from app.extensions import db
from app.models import Registration
from app.services.registration_service import cancel_registration, register_student
from app.services.stats_service import get_admin_dashboard_data, get_student_dashboard_data
from tests.conftest import get_csrf_for_path


def test_admin_attendance_management_and_dashboard_stats(
    app,
    client,
    admin_user,
    student_user,
    second_student,
    create_event_record,
    login_as,
):
    """Attendance updates reflect accurately in both admin and student dashboard metrics."""
    e1 = create_event_record(title="Tech Summit", category="Technology", capacity=25)
    e2 = create_event_record(title="Career Workshop", category="Career", capacity=15)

    with app.app_context():
        r1 = register_student(student_user.id, e1.id)
        r2 = register_student(second_student.id, e1.id)
        r3 = register_student(student_user.id, e2.id)
        cancel_registration(student_user.id, r3.id)
        r1_id, r2_id, e1_id = r1.id, r2.id, e1.id

    login_as(admin_user.email, "AdminPass123")

    # Mark r1 present, r2 absent
    token = get_csrf_for_path(client, f"/admin/events/{e1_id}/attendees")
    resp1 = client.post(
        f"/admin/registrations/{r1_id}/attendance",
        data={"csrf_token": token, "attendance_status": "present"},
        follow_redirects=True,
    )
    assert "marked as Present" in resp1.get_data(as_text=True)

    token2 = get_csrf_for_path(client, f"/admin/events/{e1_id}/attendees")
    resp2 = client.post(
        f"/admin/registrations/{r2_id}/attendance",
        data={"csrf_token": token2, "attendance_status": "absent"},
        follow_redirects=True,
    )
    assert "marked as Absent" in resp2.get_data(as_text=True)

    with app.app_context():
        admin_stats = get_admin_dashboard_data()
        assert admin_stats["kpis"]["total_events"] == 2
        assert admin_stats["kpis"]["published_events"] == 2
        assert admin_stats["kpis"]["total_active_registrations"] == 2
        assert admin_stats["kpis"]["present_count"] == 1
        assert admin_stats["kpis"]["absent_count"] == 1
        assert admin_stats["kpis"]["pending_count"] == 0
        assert admin_stats["kpis"]["attendance_rate"] == 50.0
        assert admin_stats["attendance_chart"]["counts"] == [1, 1, 0]

        student_stats = get_student_dashboard_data(student_user.id)
        assert student_stats["upcoming_count"] == 1
        assert student_stats["active_count"] == 1
        assert student_stats["attended_count"] == 1
        assert student_stats["cancelled_count"] == 1

    dash_html = client.get("/admin/dashboard").get_data(as_text=True)
    assert "50.0%" in dash_html
    assert "Tech Summit" in dash_html
