"""Shared pytest fixtures and test helpers for CampusConnect."""

from datetime import timedelta
import re

import pytest

from app import create_app
from app.extensions import db
from app.models import Event, User, current_time


@pytest.fixture
def app():
    """Create a fresh application and in-memory database for each test."""
    test_app = create_app("testing")
    with test_app.app_context():
        db.create_all()
        yield test_app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    """Flask test client."""
    return app.test_client()


def extract_csrf_token(html: str) -> str:
    """Extract CSRF token value from a rendered HTML form."""
    match = re.search(
        r'name=["\']csrf_token["\'][^>]*value=["\']([^"\']+)["\']',
        html,
    )
    if not match:
        match = re.search(
            r'value=["\']([^"\']+)["\'][^>]*name=["\']csrf_token["\']',
            html,
        )
    assert match is not None, "Expected csrf_token hidden input in HTML response."
    return match.group(1)


def get_csrf_for_path(client, path: str) -> str:
    """Fetch a GET page and extract its CSRF token."""
    resp = client.get(path)
    assert resp.status_code == 200
    return extract_csrf_token(resp.get_data(as_text=True))


@pytest.fixture
def create_user(app):
    """Factory fixture to create student or admin users."""

    def _create_user(
        *,
        full_name: str = "Test Student",
        email: str = "student@university.edu",
        password: str = "Password123",
        role: str = User.ROLE_STUDENT,
    ) -> User:
        user = User(full_name=full_name, email=email.lower(), role=role)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        return user

    return _create_user


@pytest.fixture
def admin_user(create_user):
    """Default administrator account fixture."""
    return create_user(
        full_name="Campus Admin",
        email="admin@university.edu",
        password="AdminPass123",
        role=User.ROLE_ADMIN,
    )


@pytest.fixture
def student_user(create_user):
    """Default student account fixture."""
    return create_user(
        full_name="Alice Student",
        email="alice@university.edu",
        password="StudentPass123",
        role=User.ROLE_STUDENT,
    )


@pytest.fixture
def second_student(create_user):
    """Second student account fixture."""
    return create_user(
        full_name="Bob Student",
        email="bob@university.edu",
        password="StudentPass123",
        role=User.ROLE_STUDENT,
    )


@pytest.fixture
def login_as(client):
    """Helper to sign in a user through the real login form with CSRF."""

    def _login_as(email: str, password: str):
        token = get_csrf_for_path(client, "/login")
        return client.post(
            "/login",
            data={
                "csrf_token": token,
                "email": email,
                "password": password,
            },
            follow_redirects=True,
        )

    return _login_as


@pytest.fixture
def create_event_record(app, admin_user):
    """Factory fixture to persist an Event directly in the database."""

    def _create_event(
        *,
        title: str = "AI Research Colloquium",
        description: str = "A university colloquium exploring applied machine learning.",
        category: str = "Technology",
        department: str = "All Students",
        venue: str = "Engineering Hall 101",
        start_offset_hours: float = 24,
        duration_hours: float = 2,
        capacity: int = 30,
        status: str = Event.STATUS_PUBLISHED,
        creator_id: int | None = None,
    ) -> Event:
        now = current_time()
        start_dt = now + timedelta(hours=start_offset_hours)
        end_dt = start_dt + timedelta(hours=duration_hours)
        event = Event(
            title=title,
            description=description,
            category=category,
            department=department,
            venue=venue,
            start_datetime=start_dt,
            end_datetime=end_dt,
            capacity=capacity,
            status=status,
            created_by=creator_id or admin_user.id,
        )
        db.session.add(event)
        db.session.commit()
        return event

    return _create_event
