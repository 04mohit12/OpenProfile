"""Login service tests that never touch the production database.

Every test runs against an in-memory copy of the login store ("memory").
The same tests also run against a real, throwaway PostgreSQL database
("postgres") when TEST_DATABASE_URL is set, which checks the SQL in
auth_db.py and that the in-memory copy behaves the same way. Those runs
use their own schema (openprofile_test) and refuse to run against
DATABASE_URL, so the production tables are never read or changed.
"""

import os
import time
from contextlib import contextmanager

import psycopg
import pytest

from backend.app.services import auth_service
from backend.app.services import auth_db


EMAIL = "approved@example.com"
CLIENT_IP = "127.0.0.1"
TEST_SCHEMA = "openprofile_test"

STORE_FUNCTIONS = (
    "reserve_otp_request",
    "cancel_otp_request",
    "register_otp_request",
    "save_otp_if_latest",
    "verify_otp_record",
    "save_session",
    "get_session",
    "delete_session",
)


class MemoryAuthStore:
    """In-memory stand-in for auth_db with the same rules as its SQL."""

    def __init__(self):
        self.otps = {}
        self.sessions = {}
        self.rate_limits = []
        self.otp_requests = {}

    # --- the auth_db functions auth_service calls ---

    def reserve_otp_request(
        self, email, client_ip, now, cooldown_seconds,
        rate_window_seconds, email_hourly_limit, ip_hourly_limit,
    ):
        cutoff = now - rate_window_seconds
        same_pair = [
            at for e, ip, at in self.rate_limits
            if e == email and ip == client_ip
        ]
        if same_pair and now - max(same_pair) < cooldown_seconds:
            raise ValueError(
                "Please wait before requesting another verification code."
            )
        if sum(1 for e, _, at in self.rate_limits
               if e == email and at > cutoff) >= email_hourly_limit:
            raise ValueError(
                "Too many verification requests for this email. Try again later."
            )
        if sum(1 for _, ip, at in self.rate_limits
               if ip == client_ip and at > cutoff) >= ip_hourly_limit:
            raise ValueError(
                "Too many verification requests from this address. Try again later."
            )
        self.rate_limits.append((email, client_ip, now))
        self.rate_limits = [r for r in self.rate_limits if r[2] > cutoff]

    def cancel_otp_request(self, email, client_ip, requested_at):
        self.rate_limits = [
            r for r in self.rate_limits
            if r != (email, client_ip, requested_at)
        ]

    def register_otp_request(self, email, request_id):
        self.otp_requests[email] = request_id

    def save_otp_if_latest(self, email, request_id, digest, salt, expires_at):
        if self.otp_requests.get(email) != request_id:
            return False
        self.otps[email] = [digest, salt, expires_at, 0]
        return True

    def verify_otp_record(self, email, otp, digest_for_salt, max_attempts):
        record = self.otps.get(email)
        if record is None:
            return False
        digest, salt, expires_at, attempts = record
        if time.time() >= expires_at or attempts >= max_attempts:
            del self.otps[email]
            return False
        if digest != digest_for_salt(salt):
            record[3] = attempts + 1
            if record[3] >= max_attempts:
                del self.otps[email]
            return False
        del self.otps[email]
        return True

    def save_session(self, session_id, email, expires_at):
        self.sessions[session_id] = (email, expires_at)

    def get_session(self, session_id):
        return self.sessions.get(session_id)

    def delete_session(self, session_id):
        self.sessions.pop(session_id, None)

    # --- test helpers ---

    def add_rate_records(self, email, client_ip, times):
        self.rate_limits.extend((email, client_ip, at) for at in times)

    def expire_otp(self, email):
        self.otps[email][2] = time.time() - 1

    def otp_row(self, email):
        record = self.otps.get(email)
        return None if record is None else (record[0], record[1])


class PostgresAuthStore:
    """Test helpers that work on the real auth_db SQL."""

    def __init__(self, connect):
        self.connect = connect

    def add_rate_records(self, email, client_ip, times):
        with self.connect() as conn:
            for at in times:
                conn.execute(
                    "INSERT INTO auth_rate_limits (email, client_ip, requested_at)"
                    " VALUES (%s, %s, %s)",
                    (email, client_ip, at),
                )

    def expire_otp(self, email):
        with self.connect() as conn:
            conn.execute(
                "UPDATE auth_otps SET expires_at = %s WHERE email = %s",
                (time.time() - 1, email),
            )

    def otp_row(self, email):
        with self.connect() as conn:
            row = conn.execute(
                "SELECT digest, salt FROM auth_otps WHERE email = %s",
                (email,),
            ).fetchone()
        return None if row is None else tuple(row)


def refuse_real_database():
    raise AssertionError(
        "Login tests must not connect to DATABASE_URL (production)."
    )


def postgres_test_url():
    url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("TEST_DATABASE_URL not set (throwaway PostgreSQL only)")
    if url == os.environ.get("DATABASE_URL", "").strip():
        pytest.fail("TEST_DATABASE_URL must not be the production DATABASE_URL")
    return url


def clear_service_memory():
    with auth_service._lock:
        auth_service._otps.clear()
        auth_service._sessions.clear()
        auth_service._last_otp_request.clear()
        auth_service._email_otp_requests.clear()
        auth_service._ip_otp_requests.clear()
        auth_service._otp_request_generation.clear()


@pytest.fixture(params=["memory", "postgres"])
def store(request, monkeypatch):
    """Point auth_db at the in-memory store or at a throwaway database."""
    clear_service_memory()
    monkeypatch.setenv("ALLOWED_EMAILS", EMAIL)
    monkeypatch.setenv(
        "SESSION_SECRET",
        "test-secret-that-is-at-least-32-characters-long",
    )

    if request.param == "memory":
        memory = MemoryAuthStore()
        monkeypatch.setattr(auth_db, "get_connection", refuse_real_database)
        for name in STORE_FUNCTIONS:
            monkeypatch.setattr(auth_db, name, getattr(memory, name))
        yield memory
    else:
        url = postgres_test_url()

        @contextmanager
        def test_connection():
            with psycopg.connect(url, connect_timeout=10) as conn:
                # Only the test schema is visible for this transaction.
                conn.execute(f"SET LOCAL search_path TO {TEST_SCHEMA}")
                yield conn

        with psycopg.connect(url, connect_timeout=10) as conn:
            conn.execute(f"CREATE SCHEMA IF NOT EXISTS {TEST_SCHEMA}")
        monkeypatch.setattr(auth_db, "get_connection", test_connection)
        auth_db.initialize_auth_tables()
        with test_connection() as conn:
            conn.execute(
                "TRUNCATE auth_otps, auth_sessions, auth_rate_limits,"
                " auth_otp_requests"
            )
        yield PostgresAuthStore(test_connection)

    clear_service_memory()


@pytest.fixture
def sent(monkeypatch):
    """Capture login emails instead of sending them."""
    outbox = []
    monkeypatch.setattr(
        auth_service, "_send_otp_email",
        lambda email, otp: outbox.append(email),
    )
    return outbox


def fixed_otp(monkeypatch, code=123456):
    monkeypatch.setattr(auth_service.secrets, "randbelow", lambda limit: code)


def test_tests_cannot_reach_the_real_database(store):
    """Guard: in-memory runs refuse a real connection outright."""
    if isinstance(store, MemoryAuthStore):
        with pytest.raises(AssertionError, match="production"):
            auth_db.get_connection()


def test_otp_is_single_use(store, sent, monkeypatch):
    """A valid OTP succeeds once and then becomes invalid."""
    fixed_otp(monkeypatch)
    auth_service.request_otp(EMAIL, CLIENT_IP)

    assert sent == [EMAIL]
    assert auth_service.verify_otp(EMAIL, "123456")
    assert not auth_service.verify_otp(EMAIL, "123456")


def test_otp_expires(store, sent, monkeypatch):
    """An expired OTP cannot be used."""
    fixed_otp(monkeypatch)
    auth_service.request_otp(EMAIL, CLIENT_IP)
    store.expire_otp(EMAIL)

    assert not auth_service.verify_otp(EMAIL, "123456")


def test_otp_is_invalidated_after_five_failed_attempts(store, sent, monkeypatch):
    """Five wrong attempts invalidate the current OTP."""
    fixed_otp(monkeypatch)
    auth_service.request_otp(EMAIL, CLIENT_IP)

    for _ in range(auth_service.OTP_MAX_ATTEMPTS):
        assert not auth_service.verify_otp(EMAIL, "999999")

    assert not auth_service.verify_otp(EMAIL, "123456")


def test_wrong_attempts_below_the_limit_keep_the_otp(store, sent, monkeypatch):
    """Four wrong attempts still leave the right code usable."""
    fixed_otp(monkeypatch)
    auth_service.request_otp(EMAIL, CLIENT_IP)

    for _ in range(auth_service.OTP_MAX_ATTEMPTS - 1):
        assert not auth_service.verify_otp(EMAIL, "999999")

    assert auth_service.verify_otp(EMAIL, "123456")


def test_otp_resend_cooldown(store, sent):
    """A second request within 60 seconds is rejected."""
    auth_service.request_otp(EMAIL, CLIENT_IP)

    with pytest.raises(ValueError, match="wait"):
        auth_service.request_otp(EMAIL, CLIENT_IP)

    assert sent == [EMAIL]


def test_otp_resend_allowed_after_cooldown(store, sent, monkeypatch):
    """A new OTP request is allowed after 60 seconds have elapsed."""
    monkeypatch.setattr(auth_service, "EMAIL_OTP_HOURLY_LIMIT", 20)
    monkeypatch.setattr(auth_service, "IP_OTP_HOURLY_LIMIT", 20)
    store.add_rate_records(EMAIL, CLIENT_IP, [time.time() - 60])

    auth_service.request_otp(EMAIL, CLIENT_IP)

    assert sent == [EMAIL]


def test_unapproved_email_does_not_send_otp(store, sent):
    """Unapproved addresses do not trigger an email."""
    auth_service.request_otp("other@example.com", CLIENT_IP)

    assert sent == []


UNAPPROVED = "other@example.com"


def _raised(email, client_ip=CLIENT_IP):
    """The (type, message) request_otp raises for this email, or None."""
    try:
        auth_service.request_otp(email, client_ip)
    except Exception as exc:  # noqa: BLE001 - the test compares whatever is raised
        return type(exc).__name__, str(exc)
    return None


def test_unapproved_email_gets_the_same_cooldown(store, sent):
    """A second request within 60 seconds is refused the same way for any email."""
    approved = [_raised(EMAIL), _raised(EMAIL)]
    unapproved = [_raised(UNAPPROVED, "10.0.0.2"), _raised(UNAPPROVED, "10.0.0.2")]

    assert approved[0] is None and approved[1][0] == "ValueError"
    assert unapproved == approved
    assert sent == [EMAIL]


def test_unapproved_email_gets_the_same_hourly_limit(store, sent):
    """The per-email hourly limit is reached the same way for any email."""
    now = time.time()
    earlier = [now - 100, now - 200, now - 300, now - 400, now - 500]
    store.add_rate_records(EMAIL, "10.0.0.3", earlier)
    store.add_rate_records(UNAPPROVED, "10.0.0.4", earlier)

    approved = _raised(EMAIL, "10.0.0.5")
    unapproved = _raised(UNAPPROVED, "10.0.0.6")

    assert approved[0] == "ValueError" and "email" in approved[1]
    assert unapproved == approved
    assert sent == []


def test_unapproved_requests_count_towards_the_address_limit(store, sent, monkeypatch):
    """Requests for unapproved emails use up the per-address hourly limit too."""
    monkeypatch.setattr(auth_service, "EMAIL_OTP_HOURLY_LIMIT", 20)
    store.add_rate_records(EMAIL, CLIENT_IP, [time.time() - 100] * 9)

    assert _raised(UNAPPROVED) is None
    refused = _raised(EMAIL)

    assert refused[0] == "ValueError" and "address" in refused[1]
    assert sent == []


def test_unapproved_email_gets_the_same_api_replies(store, sent):
    """Status codes and messages never show whether an email is approved."""
    from fastapi.testclient import TestClient
    from backend.app import main

    client = TestClient(main.app)

    def replies(email):
        out = []
        for _ in range(2):
            response = client.post("/api/v1/auth/request-otp", json={"email": email})
            out.append((response.status_code, response.json()))
        return out

    approved = replies(EMAIL)
    unapproved = replies(UNAPPROVED)  # four requests stay under the address limit

    assert [status for status, _ in approved] == [200, 429]
    assert unapproved == approved
    assert sent == [EMAIL]


def test_failed_email_does_not_use_up_the_cooldown(store, monkeypatch):
    """If sending fails, the reservation is cancelled so the user can retry."""
    def fail(email, otp):
        raise RuntimeError("mail down")

    monkeypatch.setattr(auth_service, "_send_otp_email", fail)
    with pytest.raises(RuntimeError, match="send"):
        auth_service.request_otp(EMAIL, CLIENT_IP)

    outbox = []
    monkeypatch.setattr(
        auth_service, "_send_otp_email",
        lambda email, otp: outbox.append(email),
    )
    auth_service.request_otp(EMAIL, CLIENT_IP)

    assert outbox == [EMAIL]


def test_email_hourly_otp_limit(store, sent, monkeypatch):
    """Reject OTP requests after the hourly email limit."""
    monkeypatch.setattr(auth_service, "EMAIL_OTP_HOURLY_LIMIT", 5)
    now = time.time()
    store.add_rate_records(
        EMAIL, CLIENT_IP, [now - 100, now - 200, now - 300, now - 400, now - 500]
    )

    with pytest.raises(ValueError, match="email"):
        auth_service.request_otp(EMAIL, CLIENT_IP)

    assert sent == []


def test_email_hourly_limit_allows_last_permitted_request(store, sent):
    """The fifth request is allowed when four requests exist in the hour."""
    now = time.time()
    store.add_rate_records(
        EMAIL, CLIENT_IP, [now - 100, now - 200, now - 300, now - 400]
    )

    auth_service.request_otp(EMAIL, CLIENT_IP)

    assert sent == [EMAIL]


def test_ip_hourly_otp_limit(store, sent, monkeypatch):
    """Reject OTP requests after the hourly IP limit."""
    monkeypatch.setattr(auth_service, "IP_OTP_HOURLY_LIMIT", 10)
    monkeypatch.setattr(auth_service, "EMAIL_OTP_HOURLY_LIMIT", 20)
    store.add_rate_records(EMAIL, CLIENT_IP, [time.time() - 100] * 10)

    with pytest.raises(ValueError, match="address"):
        auth_service.request_otp(EMAIL, CLIENT_IP)

    assert sent == []


def test_ip_hourly_limit_allows_last_permitted_request(store, sent, monkeypatch):
    """The tenth request is allowed when nine requests exist in the hour."""
    monkeypatch.setattr(auth_service, "EMAIL_OTP_HOURLY_LIMIT", 20)
    store.add_rate_records(EMAIL, CLIENT_IP, [time.time() - 100] * 9)

    auth_service.request_otp(EMAIL, CLIENT_IP)

    assert sent == [EMAIL]


def test_requests_older_than_an_hour_do_not_count(store, sent):
    """Requests outside the hourly window do not count towards the limit."""
    old = time.time() - auth_service.OTP_RATE_WINDOW_SECONDS - 10
    store.add_rate_records(EMAIL, CLIENT_IP, [old] * 5)

    auth_service.request_otp(EMAIL, CLIENT_IP)

    assert sent == [EMAIL]


def test_older_otp_request_cannot_overwrite_newer_request(store, monkeypatch):
    """A stale request must not replace the latest OTP."""
    monkeypatch.setattr(
        auth_service, "_otp_digest",
        lambda email, otp, salt: f"{otp}:{salt}",
    )
    auth_db.register_otp_request(EMAIL, "old-request")
    auth_db.register_otp_request(EMAIL, "new-request")

    assert auth_db.save_otp_if_latest(
        email=EMAIL,
        request_id="old-request",
        digest=auth_service._otp_digest(EMAIL, "111111", "old-salt"),
        salt="old-salt",
        expires_at=time.time() + auth_service.OTP_TTL_SECONDS,
    ) is False
    assert auth_db.save_otp_if_latest(
        email=EMAIL,
        request_id="new-request",
        digest=auth_service._otp_digest(EMAIL, "222222", "new-salt"),
        salt="new-salt",
        expires_at=time.time() + auth_service.OTP_TTL_SECONDS,
    ) is True

    assert store.otp_row(EMAIL) == ("222222:new-salt", "new-salt")


def test_created_session_authenticates_until_revoked(store):
    """A new session logs in; after logout the same token no longer works."""
    token = auth_service.create_session(EMAIL)

    assert auth_service.get_session_email(token) == EMAIL

    auth_service.revoke_session(token)

    assert auth_service.get_session_email(token) is None


def test_expired_database_session_is_rejected(store):
    """A session whose stored expiry has passed must not authenticate."""
    token = auth_service._serializer().dumps({
        "email": EMAIL, "sid": "expired-test-session", "iat": int(time.time()),
    })
    auth_db.save_session("expired-test-session", EMAIL, time.time() - 10)

    assert auth_service.get_session_email(token) is None
    assert auth_db.get_session("expired-test-session") is None


def test_session_token_expires_after_max_age(store, monkeypatch):
    """A signed session token older than the maximum age is rejected."""
    token = auth_service.create_session(EMAIL)
    monkeypatch.setattr(auth_service, "SESSION_TTL_SECONDS", 1)

    time.sleep(2.1)

    assert auth_service.get_session_email(token) is None


def test_removed_email_loses_its_session(store, monkeypatch):
    """Taking an address off ALLOWED_EMAILS ends its existing sessions."""
    token = auth_service.create_session(EMAIL)
    monkeypatch.setenv("ALLOWED_EMAILS", "someone-else@example.com")

    assert auth_service.get_session_email(token) is None


def test_cleanup_removes_expired_auth_state(store):
    """Expired OTPs, sessions, cooldowns, and rate records are removed."""
    now = time.time()
    auth_service._otps["expired@example.com"] = {
        "digest": "test-digest", "salt": "test-salt",
        "expires": now - 10, "attempts": 0,
    }
    auth_service._sessions["expired-session"] = {
        "email": EMAIL, "expires": now - 10,
    }
    auth_service._last_otp_request[(EMAIL, CLIENT_IP)] = (
        now - auth_service.OTP_RESEND_COOLDOWN_SECONDS - 1
    )
    auth_service._email_otp_requests["expired@example.com"] = [
        now - auth_service.OTP_RATE_WINDOW_SECONDS - 1
    ]
    auth_service._ip_otp_requests[CLIENT_IP] = [
        now - auth_service.OTP_RATE_WINDOW_SECONDS - 1
    ]

    with auth_service._lock:
        auth_service._cleanup_expired_auth_state(now)

    assert "expired@example.com" not in auth_service._otps
    assert "expired-session" not in auth_service._sessions
    assert (EMAIL, CLIENT_IP) not in auth_service._last_otp_request
    assert "expired@example.com" not in auth_service._email_otp_requests
    assert CLIENT_IP not in auth_service._ip_otp_requests
