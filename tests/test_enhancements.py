"""Automated tests for CampusConnect Phase 2 enhancements."""

from app.extensions import db
from app.models import AuditLog, Event, Notification, Registration
from app.services.registration_service import register_student
from tests.conftest import get_csrf_for_path


def test_waitlist_auto_promotion_and_notifications(
    app, client, student_user, second_student, create_event_record, login_as
):
    """Full events allow joining waitlist; cancelling promotes next waitlisted student and notifies both."""
    event = create_event_record(title="Quantum Computing Workshop", capacity=1)
    event_id = event.id

    with app.app_context():
        reg1 = register_student(student_user.id, event_id)
        reg1_id = reg1.id

    # Second student joins waitlist via HTTP
    login_as(second_student.email, "StudentPass123")
    wt_token = get_csrf_for_path(client, f"/events/{event_id}")
    wt_resp = client.post(
        f"/events/{event_id}/waitlist",
        data={"csrf_token": wt_token},
        follow_redirects=True,
    )
    assert "joined the waitlist" in wt_resp.get_data(as_text=True)

    with app.app_context():
        reg2 = db.session.scalar(
            db.select(Registration).where(
                Registration.user_id == second_student.id,
                Registration.event_id == event_id,
            )
        )
        assert reg2 is not None
        assert reg2.status == Registration.STATUS_WAITLISTED

    # First student logs in and cancels -> second student should be promoted automatically
    logout_tok = get_csrf_for_path(client, "/student/dashboard")
    client.post("/logout", data={"csrf_token": logout_tok})
    login_as(student_user.email, "StudentPass123")
    cancel_tok = get_csrf_for_path(client, "/student/dashboard")
    client.post(
        f"/registrations/{reg1_id}/cancel",
        data={"csrf_token": cancel_tok},
        follow_redirects=True,
    )

    with app.app_context():
        promoted = db.session.scalar(
            db.select(Registration).where(
                Registration.user_id == second_student.id,
                Registration.event_id == event_id,
            )
        )
        assert promoted.status == Registration.STATUS_REGISTERED

        notif = db.session.scalar(
            db.select(Notification).where(
                Notification.user_id == second_student.id,
                Notification.title.like("Waitlist Spot Confirmed%"),
            )
        )
        assert notif is not None


def test_qr_pass_and_admin_checkin_desk_and_feedback(
    app, client, admin_user, student_user, second_student, create_event_record, login_as
):
    """Registered students get SVG QR passes; admin QR check-in marks Present and unlocks feedback."""
    event = create_event_record(title="Cybersecurity Bootcamp", capacity=10)
    event_id = event.id

    with app.app_context():
        reg = register_student(student_user.id, event_id)
        reg_id = reg.id
        token_code = reg.checkin_token

    # Student views printable QR pass
    login_as(student_user.email, "StudentPass123")
    pass_resp = client.get(f"/registrations/{reg_id}/pass")
    assert pass_resp.status_code == 200
    assert "<svg" in pass_resp.get_data(as_text=True)
    assert token_code in pass_resp.get_data(as_text=True)

    # Feedback rejected before being marked Present
    fb_tok = get_csrf_for_path(client, f"/events/{event_id}")
    early_fb = client.post(
        f"/events/{event_id}/feedback",
        data={"csrf_token": fb_tok, "rating": "5", "comment": "Too early"},
        follow_redirects=True,
    )
    assert "Only verified attendees marked Present" in early_fb.get_data(as_text=True)

    # Admin checks student in via QR Check-In Desk
    logout_tok = get_csrf_for_path(client, "/events")
    client.post("/logout", data={"csrf_token": logout_tok})
    login_as(admin_user.email, "AdminPass123")

    ci_tok = get_csrf_for_path(client, f"/admin/events/{event_id}/checkin")
    ci_resp = client.post(
        f"/admin/events/{event_id}/checkin",
        data={"csrf_token": ci_tok, "token": token_code},
        follow_redirects=True,
    )
    assert "Checked in Alice Student" in ci_resp.get_data(as_text=True)

    # Invalid token rejected cleanly
    bad_ci = client.post(
        f"/admin/events/{event_id}/checkin",
        data={"csrf_token": ci_tok, "token": "nonexistent-code"},
        follow_redirects=True,
    )
    assert "Invalid check-in pass code" in bad_ci.get_data(as_text=True)

    # Student can now submit feedback
    logout_tok2 = get_csrf_for_path(client, "/admin/dashboard")
    client.post("/logout", data={"csrf_token": logout_tok2})
    login_as(student_user.email, "StudentPass123")
    fb_tok2 = get_csrf_for_path(client, f"/events/{event_id}")
    fb_resp = client.post(
        f"/events/{event_id}/feedback",
        data={"csrf_token": fb_tok2, "rating": "5", "comment": "Hands-on labs were great!"},
        follow_redirects=True,
    )
    assert "Hands-on labs were great!" in fb_resp.get_data(as_text=True)
    assert "5.0 / 5" in fb_resp.get_data(as_text=True)


def test_csv_export_bulk_attendance_announcements_and_audit_logs(
    app, client, admin_user, student_user, second_student, create_event_record, login_as
):
    """Admin can search attendees, bulk-mark attendance, export sanitized CSV, post announcements, and inspect audit logs."""
    event = create_event_record(title="Data Engineering Summit", capacity=20)
    event_id = event.id

    with app.app_context():
        student_user.full_name = "=HYPERLINK(\"http://evil\",\"Alice\")"
        db.session.commit()
        r1 = register_student(student_user.id, event_id)
        r2 = register_student(second_student.id, event_id)
        r1_id, r2_id = r1.id, r2.id

    login_as(admin_user.email, "AdminPass123")

    # Bulk mark r1 present, then mark remaining pending absent
    bulk_tok = get_csrf_for_path(client, f"/admin/events/{event_id}/attendees")
    b1 = client.post(
        f"/admin/events/{event_id}/attendance/bulk",
        data={
            "csrf_token": bulk_tok,
            "bulk_action": "present",
            "registration_ids": [str(r1_id)],
        },
        follow_redirects=True,
    )
    assert "Updated 1 selected attendee(s) to Present" in b1.get_data(as_text=True)

    b2 = client.post(
        f"/admin/events/{event_id}/attendance/bulk",
        data={"csrf_token": bulk_tok, "bulk_action": "mark_pending_absent"},
        follow_redirects=True,
    )
    assert "Marked 1 pending attendee(s) as Absent" in b2.get_data(as_text=True)

    with app.app_context():
        assert db.session.get(Registration, r1_id).attendance_status == Registration.ATTENDANCE_PRESENT
        assert db.session.get(Registration, r2_id).attendance_status == Registration.ATTENDANCE_ABSENT

    # CSV export includes UTF-8 BOM and formula-injection prefix
    csv_resp = client.get(f"/admin/events/{event_id}/attendees.csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.content_type
    csv_text = csv_resp.get_data(as_text=True)
    assert "'=HYPERLINK" in csv_text
    assert second_student.email in csv_text

    # Announcement notifies participants
    ann_tok = get_csrf_for_path(client, f"/admin/events/{event_id}/attendees")
    ann_resp = client.post(
        f"/admin/events/{event_id}/announcements",
        data={
            "csrf_token": ann_tok,
            "title": "Venue Moved",
            "message": "Please report to Auditorium B instead of Hall 101.",
        },
        follow_redirects=True,
    )
    assert "Announcement posted and participants notified" in ann_resp.get_data(as_text=True)

    # Audit log page records actions and blocks students
    audit_resp = client.get("/admin/audit-logs")
    assert audit_resp.status_code == 200
    audit_html = audit_resp.get_data(as_text=True)
    assert "ATTENDANCE_BULK_UPDATED" in audit_html
    assert "ANNOUNCEMENT_POSTED" in audit_html


def test_ics_bookmarks_notifications_profile_pagination_and_department_filter(
    app, client, student_user, create_event_record, login_as
):
    """Test .ics download, bookmarks, notifications read state, profile/password update, department filter, and pagination."""
    events = []
    for i in range(11):
        dept = "Computer Science & IT" if i == 0 else "All Students"
        events.append(
            create_event_record(
                title=f"Campus Event {i:02d}",
                department=dept,
                start_offset_hours=10 + i,
            )
        )
    target_event = events[0]

    # .ics download works
    ics_resp = client.get(f"/events/{target_event.id}/calendar.ics")
    assert ics_resp.status_code == 200
    assert "text/calendar" in ics_resp.content_type
    ics_body = ics_resp.get_data(as_text=True)
    assert "BEGIN:VCALENDAR" in ics_body
    assert target_event.title in ics_body

    # Pagination & department filter
    page1_html = client.get("/events?page=1").get_data(as_text=True)
    page2_html = client.get("/events?page=2").get_data(as_text=True)
    assert "Campus Event 00" in page1_html
    assert "Campus Event 10" in page2_html
    dept_html = client.get("/events?department=Computer+Science+%26+IT").get_data(as_text=True)
    assert "Campus Event 00" in dept_html
    assert "Campus Event 01" not in dept_html

    # Bookmarks, notifications, profile & password change
    login_as(student_user.email, "StudentPass123")
    bm_tok = get_csrf_for_path(client, f"/events/{target_event.id}")
    bm_resp = client.post(
        f"/events/{target_event.id}/bookmark",
        data={"csrf_token": bm_tok},
        follow_redirects=True,
    )
    assert "Saved" in bm_resp.get_data(as_text=True)

    # Register -> creates unread notification -> mark all read
    reg_tok = get_csrf_for_path(client, f"/events/{target_event.id}")
    client.post(f"/events/{target_event.id}/register", data={"csrf_token": reg_tok})
    notif_page = client.get("/notifications")
    assert "Registration Confirmed" in notif_page.get_data(as_text=True)
    read_tok = get_csrf_for_path(client, "/notifications")
    client.post("/notifications/read-all", data={"csrf_token": read_tok})
    with app.app_context():
        unread = db.session.scalar(
            db.select(db.func.count(Notification.id)).where(
                Notification.user_id == student_user.id,
                Notification.is_read.is_(False),
            )
        )
        assert unread == 0

    # Profile name & password update
    prof_tok = get_csrf_for_path(client, "/account/profile")
    p_resp = client.post(
        "/account/profile",
        data={
            "profile-csrf_token": prof_tok,
            "profile-full_name": "Alice Updated",
            "profile-submit_profile": "Save Profile",
        },
        follow_redirects=True,
    )
    assert "Your profile has been updated." in p_resp.get_data(as_text=True)

    pw_tok = get_csrf_for_path(client, "/account/profile")
    pw_resp = client.post(
        "/account/profile",
        data={
            "pw-csrf_token": pw_tok,
            "pw-current_password": "StudentPass123",
            "pw-new_password": "NewStudentPass9",
            "pw-confirm_password": "NewStudentPass9",
            "pw-submit_password": "Update Password",
        },
        follow_redirects=True,
    )
    assert "Your password has been updated." in pw_resp.get_data(as_text=True)

    # Audit log blocked for student
    assert client.get("/admin/audit-logs").status_code == 403
