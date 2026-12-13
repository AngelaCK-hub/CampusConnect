"""Automated tests for authentication, authorization, and CLI admin creation."""

from app.extensions import db
from app.models import User
from tests.conftest import get_csrf_for_path


def test_student_registration_success_and_role_enforcement(app, client):
    """Public registration creates a hashed student account and ignores tampered role fields."""
    token = get_csrf_for_path(client, "/register")
    resp = client.post(
        "/register",
        data={
            "csrf_token": token,
            "full_name": "Jane Doe",
            "email": "JANE.DOE@UNIVERSITY.EDU",
            "password": "SecurePass1",
            "confirm_password": "SecurePass1",
            "role": "admin",  # Attempted privilege escalation must be ignored
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert "Your student account has been created" in resp.get_data(as_text=True)

    with app.app_context():
        user = db.session.scalar(
            db.select(User).where(User.email == "jane.doe@university.edu")
        )
        assert user is not None
        assert user.role == User.ROLE_STUDENT
        assert user.password_hash != "SecurePass1"
        assert user.check_password("SecurePass1") is True


def test_duplicate_email_registration_rejected(client, student_user):
    """Registering with an existing email fails validation cleanly."""
    token = get_csrf_for_path(client, "/register")
    resp = client.post(
        "/register",
        data={
            "csrf_token": token,
            "full_name": "Duplicate User",
            "email": student_user.email,
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert resp.status_code == 200
    assert "An account with this email address already exists." in resp.get_data(
        as_text=True
    )


def test_login_invalid_credentials_and_role_redirects(
    client, student_user, admin_user, login_as
):
    """Invalid login returns 401; valid login routes students and admins to their dashboards."""
    token = get_csrf_for_path(client, "/login")
    bad_resp = client.post(
        "/login",
        data={
            "csrf_token": token,
            "email": student_user.email,
            "password": "WrongPassword1",
        },
    )
    assert bad_resp.status_code == 401
    assert "Invalid email address or password." in bad_resp.get_data(as_text=True)

    student_resp = login_as(student_user.email, "StudentPass123")
    assert student_resp.status_code == 200
    assert "Student Dashboard" in student_resp.get_data(as_text=True)

    # Logout via POST
    logout_token = get_csrf_for_path(client, "/student/dashboard")
    logout_resp = client.post(
        "/logout",
        data={"csrf_token": logout_token},
        follow_redirects=True,
    )
    assert "You have been signed out." in logout_resp.get_data(as_text=True)

    admin_resp = login_as(admin_user.email, "AdminPass123")
    assert admin_resp.status_code == 200
    assert "Administrator Dashboard" in admin_resp.get_data(as_text=True)


def test_role_based_access_control(client, student_user, admin_user, login_as):
    """Ordinary students cannot access admin routes and guests are redirected to login."""
    # Unauthenticated access redirects to login
    guest_admin_resp = client.get("/admin/dashboard")
    assert guest_admin_resp.status_code == 302
    assert "/login" in guest_admin_resp.headers["Location"]

    # Student accessing admin route gets 403 Forbidden
    login_as(student_user.email, "StudentPass123")
    for path in ("/admin/dashboard", "/admin/events", "/admin/events/create"):
        resp = client.get(path)
        assert resp.status_code == 403

    # Admin accessing student-only dashboard gets 403 Forbidden
    logout_token = get_csrf_for_path(client, "/events")
    client.post("/logout", data={"csrf_token": logout_token})
    login_as(admin_user.email, "AdminPass123")
    assert client.get("/student/dashboard").status_code == 403


def test_open_redirect_prevented_on_login(client, student_user):
    """External ?next= redirect targets are ignored after login."""
    token = get_csrf_for_path(client, "/login?next=https://evil.example.com")
    resp = client.post(
        "/login?next=https://evil.example.com",
        data={
            "csrf_token": token,
            "email": student_user.email,
            "password": "StudentPass123",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/student/dashboard")


def test_create_admin_cli_from_env(app, monkeypatch):
    """CLI create-admin --from-env creates an administrator without hardcoded defaults."""
    monkeypatch.setenv("ADMIN_NAME", "System Admin")
    monkeypatch.setenv("ADMIN_EMAIL", "sysadmin@university.edu")
    monkeypatch.setenv("ADMIN_PASSWORD", "StrongAdmin99")

    runner = app.test_cli_runner()
    result = runner.invoke(args=["create-admin", "--from-env"])
    assert result.exit_code == 0
    assert "Administrator account created" in result.output

    with app.app_context():
        admin = db.session.scalar(
            db.select(User).where(User.email == "sysadmin@university.edu")
        )
        assert admin is not None
        assert admin.is_admin is True
        assert admin.check_password("StrongAdmin99") is True
