"""Automated tests for centralized error handling, CSRF protection, and security headers."""


def test_custom_404_and_security_headers(client):
    """Missing pages return styled 404 without stack traces and include security headers."""
    resp = client.get("/nonexistent-page-xyz")
    assert resp.status_code == 404
    body = resp.get_data(as_text=True)
    assert "Resource Not Found" in body
    assert "Traceback" not in body
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


def test_missing_csrf_token_rejected(client):
    """POST requests without a valid CSRF token are rejected with 400."""
    resp = client.post(
        "/login",
        data={"email": "nobody@university.edu", "password": "Password123"},
    )
    assert resp.status_code == 400
    assert "Request Verification Failed" in resp.get_data(as_text=True)
