
"""
Login OTP functionality and security integration tests.

Tests the actual Flask authentication endpoints, OTP hashing,
pending authentication sessions and database security controls.

Uses the dedicated Microsoft SQL Server test database through
shared, guarded integration fixtures.

All accounts and OTP values are synthetic. Email delivery is
mocked, and test records are removed through controlled cleanup.

The operational application database is not targeted.
"""

from datetime import datetime, timedelta, timezone
from itertools import count
from unittest.mock import Mock

import pytest

from sqlalchemy import select
from werkzeug.security import generate_password_hash
from extensions import db
from models import User, EmailOTP
from routes import auth as auth_module
from services.otp_service import (
    generate_otp,
    hash_otp,
    verify_otp_hash,
)


BASE_URL = "/api/auth"
TRUSTED_ORIGIN = "http://localhost:5173"

TEST_EMAIL = "student@example.test"
OTHER_EMAIL = "other@example.test"
TEST_PASSWORD = "SyntheticTest123!"

PENDING_KEYS = (
    "pending_login_role",
    "pending_login_user_id",
    "pending_login_otp_id",
    "pending_login_expires",
)


def utc_now():
    """Return naive UTC for database timestamp comparisons."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------
# Test fixtures
# ---------------------------------------------------------


@pytest.fixture
def app(sqlserver_app):
    """Use the shared, guarded SQL Server integration fixture."""

    return sqlserver_app
  

@pytest.fixture
def client(app):
    """Create a Flask test client."""
    return app.test_client()


@pytest.fixture
def mailer(monkeypatch, app):
    """Prevent real email delivery."""

    mocked_mailer = Mock()

    monkeypatch.setattr(
        auth_module,
        "send_otp_email",
        mocked_mailer
    )

    return mocked_mailer


@pytest.fixture
def accounts(app):
    """Create synthetic student, staff and admin accounts."""

    password_hash = generate_password_hash(
        TEST_PASSWORD,
        method="scrypt"
    )

    def create_user(
        email,
        role="student",
        active=True,
        verified=True,
    ):
        user = User(
            email=email,
            password_hash=password_hash,
            role=role,
            is_active=active,
            is_email_verified=verified,
        )

        db.session.add(user)
        db.session.flush()

        return user.id

    records = {
        "student": create_user(TEST_EMAIL),
        "other": create_user(OTHER_EMAIL),
        "inactive": create_user(
            "inactive@example.test",
            active=False,
        ),
        "unverified": create_user(
            "unverified@example.test",
            verified=False,
        ),
        "staff": create_user(
            "staff@example.test",
            role="staff",
        ),
        "admin": create_user(
            "admin@example.test",
            role="admin",
        ),
    }

    db.session.commit()

    return records


@pytest.fixture
def pending(client, accounts, mailer, monkeypatch):
    """Establish pending authentication through real login."""

    sequence = count(100001)

    monkeypatch.setattr(
        auth_module,
        "generate_otp",
        lambda: f"{next(sequence):06d}"
    )

    response = login(client)

    assert response.status_code == 200
    assert response.get_json()["status"] == "otp_required"

    with client.session_transaction() as session:
        otp_id = session["pending_login_otp_id"]
        deadline = session["pending_login_expires"]

    return {
        "otp_id": otp_id,
        "user_id": accounts["student"],
        "deadline": deadline,
        "original_code": mailer.call_args.args[1],
    }


# ---------------------------------------------------------
# Reusable test helpers
# ---------------------------------------------------------

def login(client, email=TEST_EMAIL, password=TEST_PASSWORD):
    return client.post(
        f"{BASE_URL}/login",
        json={
            "email": email,
            "password": password,
        },
        headers={"Origin": TRUSTED_ORIGIN},
    )


def verify(client, code):
    return client.post(
        f"{BASE_URL}/verify-login-otp",
        json={"otp": code},
        headers={"Origin": TRUSTED_ORIGIN},
    )


def resend(client, origin=TRUSTED_ORIGIN, payload=None):

    headers = {}

    if origin is not None:
        headers["Origin"] = origin

    return client.post(
        f"{BASE_URL}/resend-login-otp",
        json={} if payload is None else payload,
        headers=headers,
    )


def get_challenge(pending):
    """Reload the current OTP record."""

    db.session.expire_all()

    return db.session.get(
        EmailOTP,
        pending["otp_id"]
    )


def allow_resend(pending):
    """Simulate an elapsed resend cooldown."""

    record = get_challenge(pending)

    record.last_sent_at = (
        utc_now()
        - timedelta(
            seconds=(
                auth_module.LOGIN_OTP_RESEND_COOLDOWN_SECONDS
                + 1
            )
        )
    )

    db.session.commit()


def assert_not_authenticated(client):

    with client.session_transaction() as session:
        assert "user_id" not in session

    response = client.get(f"{BASE_URL}/session")

    assert response.status_code == 401


def assert_pending_cleared(client):

    with client.session_transaction() as session:

        for key in PENDING_KEYS:
            assert key not in session


def create_registration_otp(user_id):

    record = EmailOTP(
        user_id=user_id,
        purpose="registration",
        otp_hash="0" * 64,
        attempts=0,
        expires_at=utc_now() + timedelta(minutes=5),
    )

    db.session.add(record)
    db.session.flush()

    record.otp_hash = hash_otp(
        user_id,
        record.id,
        "654321"
    )

    record_id = record.id

    db.session.commit()

    return record_id


# ---------------------------------------------------------
# OTP cryptographic service tests
# ---------------------------------------------------------

def test_generated_otp_format(app):

    for _ in range(50):
        code = generate_otp()

        assert len(code) == 6
        assert code.isascii()
        assert code.isdigit()


def test_otp_hash_format(app):

    digest = hash_otp(1, 1, "123456")

    assert len(digest) == 64
    assert all(c in "0123456789abcdef" for c in digest)
    assert digest != "123456"


def test_correct_otp_hash_verification(app):

    digest = hash_otp(1, 1, "123456")

    assert verify_otp_hash(
        1, 1, "123456", digest
    )


def test_incorrect_otp_hash_rejected(app):

    digest = hash_otp(1, 1, "123456")

    assert not verify_otp_hash(
        1, 1, "000000", digest
    )


def test_hash_bound_to_user(app):

    digest = hash_otp(1, 1, "123456")

    assert not verify_otp_hash(
        2, 1, "123456", digest
    )


def test_hash_bound_to_challenge(app):

    digest = hash_otp(1, 1, "123456")

    assert not verify_otp_hash(
        1, 2, "123456", digest
    )


# ---------------------------------------------------------
# Password authentication and pending session tests
# ---------------------------------------------------------

def test_valid_login_creates_pending_session(
    client, pending, mailer
):
    record = get_challenge(pending)

    assert record.purpose == "login"
    assert record.attempts == 0
    assert record.resend_count == 0
    assert record.consumed_at is None
    assert record.last_sent_at == record.created_at

    assert record.expires_at - record.created_at == (
        timedelta(
            seconds=auth_module.LOGIN_OTP_VALIDITY_SECONDS
        )
    )

    assert record.otp_hash != pending["original_code"]

    assert verify_otp_hash(
        record.user_id,
        record.id,
        pending["original_code"],
        record.otp_hash
    )

    mailer.assert_called_once_with(
        TEST_EMAIL,
        pending["original_code"]
    )

    with client.session_transaction() as session:
        assert session["pending_login_user_id"] == (
            pending["user_id"]
        )
        assert "user_id" not in session


def test_pending_session_cannot_access_session_endpoint(
    client, pending
):
    assert_not_authenticated(client)


@pytest.mark.parametrize(
    "email,password,expected",
    [
        (TEST_EMAIL, "IncorrectPassword!", 401),
        ("unknown@example.test", TEST_PASSWORD, 401),
        ("inactive@example.test", TEST_PASSWORD, 403),
        ("unverified@example.test", TEST_PASSWORD, 403),
    ],
)
def test_invalid_login_rejected(
    client, accounts, mailer, email, password, expected
):
    response = login(client, email, password)

    assert response.status_code == expected
    mailer.assert_not_called()

    assert_not_authenticated(client)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        [],
        {"email": 123, "password": TEST_PASSWORD},
        {"email": TEST_EMAIL, "password": None},
    ],
)
def test_invalid_login_payload(
    client, accounts, mailer, payload
):
    response = client.post(
        f"{BASE_URL}/login",
        json=payload,
    )

    assert response.status_code == 400
    mailer.assert_not_called()


def test_initial_email_delivery_failure(
    client, accounts, mailer
):
    mailer.side_effect = RuntimeError(
        "Synthetic email failure"
    )

    response = login(client)

    assert response.status_code == 503

    assert_not_authenticated(client)
    assert_pending_cleared(client)


def test_new_login_cooldown(
    client, pending, mailer
):
    response = login(client)

    assert response.status_code == 429
    assert response.get_json()["retry_after"] > 0
    assert mailer.call_count == 1


# ---------------------------------------------------------
# OTP verification tests
# ---------------------------------------------------------

def test_correct_otp_authenticates_student(
    client, pending
):
    response = verify(
        client,
        pending["original_code"]
    )

    assert response.status_code == 200
    assert response.get_json()["status"] == "success"

    record = get_challenge(pending)

    assert record.consumed_at is not None

    assert_pending_cleared(client)

    session_response = client.get(
        f"{BASE_URL}/session"
    )

    assert session_response.status_code == 200

    result = session_response.get_json()

    assert result["authenticated"] is True
    assert result["user"]["role"] == "student"
    assert result["user"]["id"] == pending["user_id"]


def test_incorrect_otp_increments_attempts(
    client, pending
):
    response = verify(client, "999999")

    assert response.status_code == 400
    assert response.get_json()["attempts_remaining"] == 4

    assert get_challenge(pending).attempts == 1

    assert_not_authenticated(client)


@pytest.mark.parametrize(
    "code",
    [
        "",
        "12345",
        "1234567",
        "abcdef",
        "12345a",
        123456,
        None,
        "１２３４５６",
    ],
)
def test_invalid_otp_format(
    client, pending, code
):
    response = verify(client, code)

    assert response.status_code == 400
    assert get_challenge(pending).attempts == 0


def test_expired_otp_preserves_pending_session(
    client, pending
):
    record = get_challenge(pending)

    record.expires_at = (
        utc_now() - timedelta(seconds=1)
    )

    db.session.commit()

    response = verify(
        client,
        pending["original_code"]
    )

    assert response.status_code == 400
    assert response.get_json()["code"] == "otp_expired"

    with client.session_transaction() as session:
        assert session["pending_login_otp_id"] == (
            pending["otp_id"]
        )

    assert_not_authenticated(client)


def test_verification_without_pending_session(client):

    response = verify(client, "123456")

    assert response.status_code == 401


def test_consumed_challenge_cannot_be_replayed(
    app, client, pending
):
    with client.session_transaction() as session:
        previous_session = dict(session)

    response = verify(
        client,
        pending["original_code"]
    )

    assert response.status_code == 200

    replay_client = app.test_client()

    with replay_client.session_transaction() as session:
        session.update(previous_session)

    replay = verify(
        replay_client,
        pending["original_code"]
    )

    assert replay.status_code == 401
    assert_not_authenticated(replay_client)


# ---------------------------------------------------------
# Resend authorization and origin validation
# ---------------------------------------------------------

def test_resend_requires_pending_session(
    client, mailer
):
    response = resend(client)

    assert response.status_code == 401
    mailer.assert_not_called()


@pytest.mark.parametrize(
    "origin",
    [
        None,
        "null",
        "https://untrusted.example.test",
        "http://localhost:5174",
    ],
)
def test_untrusted_resend_origin_rejected(
    client, pending, mailer, origin
):
    allow_resend(pending)

    response = resend(client, origin=origin)

    assert response.status_code == 403
    assert mailer.call_count == 1
    assert get_challenge(pending).resend_count == 0


def test_authenticated_user_cannot_resend(
    client, pending, mailer
):
    response = verify(
        client,
        pending["original_code"]
    )

    assert response.status_code == 200

    response = resend(client)

    assert response.status_code == 409
    assert mailer.call_count == 1

    assert client.get(
        f"{BASE_URL}/session"
    ).status_code == 200


def test_other_users_challenge_rejected(
    client, pending, accounts, mailer
):
    with client.session_transaction() as session:
        session["pending_login_user_id"] = accounts["other"]

    response = resend(client)

    assert response.status_code == 401
    assert mailer.call_count == 1


def test_registration_challenge_rejected(
    client, pending, mailer
):
    registration_id = create_registration_otp(
        pending["user_id"]
    )

    with client.session_transaction() as session:
        session["pending_login_otp_id"] = registration_id

    response = resend(client)

    assert response.status_code == 401
    assert mailer.call_count == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("is_active", False),
        ("is_email_verified", False),
        ("role", "staff"),
    ],
)
def test_account_status_rechecked_before_resend(
    client, pending, mailer, field, value
):
    user = db.session.get(
        User,
        pending["user_id"]
    )

    setattr(user, field, value)
    db.session.commit()

    response = resend(client)

    assert response.status_code == 403
    assert mailer.call_count == 1
    assert_pending_cleared(client)


# ---------------------------------------------------------
# Resend functionality and database integrity
# ---------------------------------------------------------

def test_resend_cooldown_enforced(
    client, pending, mailer
):
    response = resend(client)

    assert response.status_code == 429

    result = response.get_json()

    assert 0 < result["retry_after"] <= 60
    assert result["resends_remaining"] == 3

    assert get_challenge(pending).resend_count == 0
    assert mailer.call_count == 1


def test_successful_resend_rotates_hash(
    client, pending, mailer
):
    record = get_challenge(pending)

    original_hash = record.otp_hash
    original_created_at = record.created_at

    allow_resend(pending)

    response = resend(client)

    assert response.status_code == 200

    result = response.get_json()

    assert result["status"] == "success"
    assert result["resends_remaining"] == 2
    assert result["retry_after"] == 60

    record = get_challenge(pending)

    assert record.id == pending["otp_id"]
    assert record.otp_hash != original_hash
    assert record.created_at == original_created_at
    assert record.resend_count == 1
    assert record.attempts == 0
    assert record.consumed_at is None

    replacement = mailer.call_args.args[1]

    assert replacement != pending["original_code"]

    assert verify_otp_hash(
        record.user_id,
        record.id,
        replacement,
        record.otp_hash
    )

    with client.session_transaction() as session:
        assert session["pending_login_expires"] == (
            pending["deadline"]
        )

    assert_not_authenticated(client)


def test_previous_otp_rejected_after_resend(
    client, pending
):
    allow_resend(pending)

    assert resend(client).status_code == 200

    response = verify(
        client,
        pending["original_code"]
    )

    assert response.status_code == 400
    assert get_challenge(pending).attempts == 1

    assert_not_authenticated(client)


def test_replacement_otp_authenticates(
    client, pending, mailer
):
    allow_resend(pending)

    assert resend(client).status_code == 200

    replacement = mailer.call_args.args[1]

    response = verify(client, replacement)

    assert response.status_code == 200
    assert get_challenge(pending).consumed_at is not None


def test_resend_recipient_cannot_be_overridden(
    client, pending, accounts, mailer
):
    allow_resend(pending)

    response = resend(
        client,
        payload={
            "email": OTHER_EMAIL,
            "user_id": accounts["other"],
            "resend_count": 0,
            "attempts": 0,
        }
    )

    assert response.status_code == 200

    # Client-supplied identity fields are ignored.
    assert mailer.call_args.args[0] == TEST_EMAIL

    record = get_challenge(pending)

    assert record.user_id == accounts["student"]
    assert record.resend_count == 1


def test_resend_does_not_modify_registration_otp(
    client, pending
):
    registration_id = create_registration_otp(
        pending["user_id"]
    )

    registration = db.session.get(
        EmailOTP,
        registration_id
    )

    original_hash = registration.otp_hash

    allow_resend(pending)

    assert resend(client).status_code == 200

    db.session.expire_all()

    registration = db.session.get(
        EmailOTP,
        registration_id
    )

    assert registration.otp_hash == original_hash
    assert registration.consumed_at is None
    assert registration.resend_count == 0


def test_resend_after_individual_otp_expiry(
    client, pending, mailer
):
    record = get_challenge(pending)

    record.expires_at = (
        utc_now() - timedelta(seconds=1)
    )

    db.session.commit()

    allow_resend(pending)

    assert resend(client).status_code == 200

    replacement = mailer.call_args.args[1]

    assert verify(client, replacement).status_code == 200


def test_maximum_three_resends(
    client, pending, mailer
):
    for expected_remaining in (2, 1, 0):

        allow_resend(pending)

        response = resend(client)

        assert response.status_code == 200

        assert response.get_json()["resends_remaining"] == (
            expected_remaining
        )

    allow_resend(pending)

    blocked = resend(client)

    assert blocked.status_code == 429
    assert blocked.get_json()["resends_remaining"] == 0

    assert get_challenge(pending).resend_count == 3

    # One original email plus three replacement emails.
    assert mailer.call_count == 4

    # The latest valid OTP remains usable.
    replacement = mailer.call_args.args[1]

    assert verify(client, replacement).status_code == 200


# ---------------------------------------------------------
# Cumulative failed attempts and session deadlines
# ---------------------------------------------------------

def test_attempts_preserved_after_resend(
    client, pending
):
    for _ in range(2):
        assert verify(client, "999999").status_code == 400

    allow_resend(pending)

    response = resend(client)

    assert response.status_code == 200
    assert response.get_json()["attempts_remaining"] == 3

    assert get_challenge(pending).attempts == 2


def test_five_attempt_limit_across_resends(
    client, pending, mailer
):
    for _ in range(2):
        assert verify(client, "999999").status_code == 400

    allow_resend(pending)

    assert resend(client).status_code == 200

    for expected_remaining in (2, 1, 0):

        response = verify(client, "999999")

        assert response.status_code == 400

        assert response.get_json()["attempts_remaining"] == (
            expected_remaining
        )

    record = get_challenge(pending)

    assert record.attempts == 5
    assert record.resend_count == 1
    assert record.consumed_at is not None

    assert_pending_cleared(client)
    assert_not_authenticated(client)

    replacement = mailer.call_args.args[1]

    assert verify(client, replacement).status_code == 401
    assert resend(client).status_code == 401


@pytest.mark.parametrize("operation", ["verify", "resend"])
def test_expired_pending_session_rejected(
    client, pending, mailer, operation
):
    with client.session_transaction() as session:
        session["pending_login_expires"] = (
            int(datetime.now(timezone.utc).timestamp()) - 1
        )

    if operation == "verify":
        response = verify(
            client,
            pending["original_code"]
        )
    else:
        response = resend(client)

    assert response.status_code == 401
    assert_pending_cleared(client)
    assert mailer.call_count == 1


def test_database_absolute_deadline_enforced(
    client, pending, mailer
):
    record = get_challenge(pending)

    record.created_at = (
        utc_now()
        - timedelta(
            seconds=(
                auth_module.LOGIN_PENDING_VALIDITY_SECONDS
                + 1
            )
        )
    )

    db.session.commit()

    response = resend(client)

    assert response.status_code == 401
    assert_pending_cleared(client)
    assert mailer.call_count == 1



def test_replacement_expiry_cannot_extend_deadline(
    client, pending
):
    record = get_challenge(pending)

    record.created_at = (
        utc_now()
        - timedelta(minutes=14)
    )

    # Persist the timestamp before calculating the deadline.
    db.session.commit()

    # Reload the actual SQL Server timestamp to account
    # for database-specific datetime precision.
    db.session.refresh(record)

    deadline = (
        record.created_at
        + timedelta(
            seconds=auth_module.LOGIN_PENDING_VALIDITY_SECONDS
        )
    )

    allow_resend(pending)

    response = resend(client)

    assert response.status_code == 200

    record = get_challenge(pending)

    assert record.expires_at <= deadline

    assert 0 < response.get_json()["expires_in"] <= 60



# ---------------------------------------------------------
# Email delivery failure and rate limiting
# ---------------------------------------------------------

def test_resend_email_failure_preserves_security(
    client, pending, mailer
):
    original_hash = get_challenge(pending).otp_hash

    allow_resend(pending)

    mailer.side_effect = RuntimeError(
        "Synthetic replacement email failure"
    )

    response = resend(client)

    assert response.status_code == 503
    assert response.get_json()["resends_remaining"] == 2

    record = get_challenge(pending)

    assert record.otp_hash != original_hash
    assert record.resend_count == 1
    assert record.attempts == 0

    # The original code must not become valid again.
    assert verify(
        client,
        pending["original_code"]
    ).status_code == 400

    assert_not_authenticated(client)


def test_resend_endpoint_rate_limit(
    client, pending, mailer
):
    for _ in range(5):

        response = resend(client)

        assert response.status_code == 429
        assert "retry_after" in response.get_json()

    # Cooldown is now satisfied, but the endpoint's
    # independent request-rate limit must still apply.
    allow_resend(pending)

    blocked = resend(client)

    assert blocked.status_code == 429
    assert get_challenge(pending).resend_count == 0
    assert mailer.call_count == 1


def test_verification_endpoint_rate_limit(
    client, pending
):
    for _ in range(10):

        response = verify(client, "invalid")

        assert response.status_code == 400

    blocked = verify(
        client,
        pending["original_code"]
    )

    assert blocked.status_code == 429
    assert get_challenge(pending).consumed_at is None

    assert_not_authenticated(client)


# ---------------------------------------------------------
# Conditional update conflict handling
# ---------------------------------------------------------

@pytest.mark.parametrize(
    "operation",
    ["correct_otp", "incorrect_otp", "resend"],
)
def test_conditional_update_conflict(
    client, pending, mailer, monkeypatch, operation
):
    """
    Simulate a stale conditional update returning zero rows.

    This verifies conflict handling, not actual concurrent
    SQL Server transaction behaviour.
    """

    allow_resend(pending)

    original_execute = db.session.execute

    def simulate_conflict(statement, *args, **kwargs):

        if getattr(statement, "is_update", False):
            return Mock(rowcount=0)

        return original_execute(
            statement,
            *args,
            **kwargs
        )

    monkeypatch.setattr(
        db.session,
        "execute",
        simulate_conflict
    )

    if operation == "resend":
        response = resend(client)

    elif operation == "correct_otp":
        response = verify(
            client,
            pending["original_code"]
        )

    else:
        response = verify(client, "999999")

    assert response.status_code == 409
    assert mailer.call_count == 1

    record = get_challenge(pending)

    assert record.attempts == 0
    assert record.resend_count == 0
    assert record.consumed_at is None

    assert_not_authenticated(client)


# ---------------------------------------------------------
# Logout regression
# ---------------------------------------------------------

def test_logout_after_otp_authentication(
    client, pending
):
    assert verify(
        client,
        pending["original_code"]
    ).status_code == 200

    response = client.post(
        f"{BASE_URL}/logout"
    )

    assert response.status_code == 200

    assert_not_authenticated(client)
    assert_pending_cleared(client)


@pytest.mark.parametrize("role", ["staff", "admin"])
def test_staff_login_requires_otp(client, accounts, mailer, role):
    response = login(client, f"{role}@example.test", TEST_PASSWORD)
    assert response.status_code == 200
    assert_not_authenticated(client)
    code = mailer.call_args.args[1]
    response = client.post(f"{BASE_URL}/verify-login-otp", json={"otp": code}, headers={"Origin": TRUSTED_ORIGIN})
    assert response.status_code == 200
    assert client.get(f"{BASE_URL}/session").get_json()["user"]["role"] == role
    assert client.get("/api/student/profile").status_code == 403
