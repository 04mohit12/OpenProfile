
from fastapi.testclient import TestClient

from backend.app import main
from backend.app.services import auth_service


client = TestClient(main.app)


def test_me_requires_authentication():
    response = client.get("/api/v1/auth/me")

    assert response.status_code == 401


def test_invalid_otp_returns_401(monkeypatch):
    monkeypatch.setattr(
        auth_service, "verify_otp", lambda email, otp: False
    )

    response = client.post(
        "/api/v1/auth/verify-otp",
        json={
            "email": "approved@example.com",
            "otp": "123456",
        },
    )

    assert response.status_code == 401


def test_invalid_email_is_rejected():
    response = client.post(
        "/api/v1/auth/request-otp",
        json={"email": "not-an-email"},
    )

    assert response.status_code == 422


def test_malformed_otp_is_rejected():
    response = client.post(
        "/api/v1/auth/verify-otp",
        json={
            "email": "approved@example.com",
            "otp": "12AB",
        },
    )

    assert response.status_code == 422


def test_successful_verification_sets_session_cookie(monkeypatch):
    monkeypatch.setattr(
        auth_service, "verify_otp", lambda email, otp: True
    )
    monkeypatch.setattr(
        auth_service,
        "create_session",
        lambda email: "test-session-token",
    )

    response = client.post(
        "/api/v1/auth/verify-otp",
        json={
            "email": "approved@example.com",
            "otp": "123456",
        },
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Login successful."

    cookie = response.headers["set-cookie"]
    assert "openprofile_session=test-session-token" in cookie
    assert "httponly" in cookie.lower()


def test_logout_clears_session_cookie(monkeypatch):
    revoked = []

    monkeypatch.setattr(
        auth_service, "revoke_session", lambda token: revoked.append(token)
    )
    client.cookies.set("openprofile_session", "test-session-token")

    response = client.post("/api/v1/auth/logout")

    assert response.status_code == 200
    assert response.json()["message"] == "Logged out successfully."
    assert revoked == ["test-session-token"]
    assert "openprofile_session=" in response.headers["set-cookie"]
    assert "max-age=0" in response.headers["set-cookie"].lower()

    client.cookies.clear()


def test_otp_verification_database_failure(monkeypatch):
    def raise_database_error(email, otp):
        raise RuntimeError("Database unavailable")

    monkeypatch.setattr(
        auth_service,
        "verify_otp",
        raise_database_error,
    )

    response = client.post(
        "/api/v1/auth/verify-otp",
        json={
            "email": "approved@example.com",
            "otp": "123456",
        },
    )

    assert response.status_code == 503
    assert "Database unavailable" not in response.text


def test_me_returns_401_when_session_database_fails(monkeypatch):
    monkeypatch.setattr(
        auth_service,
        "get_session_email",
        lambda token: None,
    )

    client.cookies.set(
        "openprofile_session",
        "test-session-token",
    )

    response = client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert "invalid or expired" in response.json()["detail"].lower()

    client.cookies.clear()

def test_session_lookup_database_failure_fails_closed(monkeypatch):
    monkeypatch.setenv(
        "SESSION_SECRET",
        "test-secret-that-is-at-least-32-characters-long",
    )
    monkeypatch.setattr(
        auth_service,
        "_approved_emails",
        lambda: {"approved@example.com"},
    )

    token = auth_service._serializer().dumps({
        "email": "approved@example.com",
        "sid": "test-session-id",
        "iat": int(auth_service.time.time()),
    })

    def raise_database_error(session_id):
        raise RuntimeError("Database unavailable")

    monkeypatch.setattr(
        auth_service.auth_db,
        "get_session",
        raise_database_error,
    )

    result = auth_service.get_session_email(token)

    assert result is None


# --------------------------------------------------
# Login database unreachable (e.g. a network that blocks port 5432)
# --------------------------------------------------

import psycopg  # noqa: E402

DATABASE_DOWN = psycopg.OperationalError(
    "connection timeout expired\nMultiple connection attempts failed. All failures were:\n"
    "- host: 'ep-example-pooler.example.neon.tech', port: None, hostaddr: '192.0.2.1': connection timeout expired"
)


def _database_down(*args, **kwargs):
    raise DATABASE_DOWN


def _assert_clear_database_message(response):
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert "login database" in detail.lower()
    assert "5432" in detail                     # tells the user what to check
    assert "neon.tech" not in response.text      # no hostnames or raw errors
    assert "timeout expired" not in response.text


def test_request_otp_reports_an_unreachable_database_clearly(monkeypatch):
    monkeypatch.setattr(auth_service, "request_otp", _database_down)
    response = client.post("/api/v1/auth/request-otp", json={"email": "approved@example.com"})
    _assert_clear_database_message(response)


def test_verify_otp_reports_an_unreachable_database_clearly(monkeypatch):
    monkeypatch.setattr(auth_service, "verify_otp", _database_down)
    response = client.post("/api/v1/auth/verify-otp", json={"email": "approved@example.com", "otp": "123456"})
    _assert_clear_database_message(response)


def test_session_creation_reports_an_unreachable_database_clearly(monkeypatch):
    monkeypatch.setattr(auth_service, "verify_otp", lambda email, otp: True)
    monkeypatch.setattr(auth_service, "create_session", _database_down)
    response = client.post("/api/v1/auth/verify-otp", json={"email": "approved@example.com", "otp": "123456"})
    _assert_clear_database_message(response)
    client.cookies.clear()
