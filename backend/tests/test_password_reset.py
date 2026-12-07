"""Password recovery regression tests using the guarded SQL Server fixtures."""
from unittest.mock import Mock

import pytest
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db
from models import EmailOTP, User
from routes import auth

ORIGIN = "http://localhost:5173"
BASE = "/api/auth/password-reset"
OLD_PASSWORD = "SyntheticOld123!"
NEW_PASSWORD = "SyntheticNew123!"


@pytest.fixture
def recovery(sqlserver_app, monkeypatch):
    mail = Mock()
    monkeypatch.setattr(auth, "queue_recovery_email", mail)
    with sqlserver_app.app_context():
        user = User(
            email="recovery@example.test", role="student", is_active=True,
            is_email_verified=True, password_hash=generate_password_hash(OLD_PASSWORD),
        )
        db.session.add(user)
        db.session.flush()
        email, user_id = user.email, user.id
        db.session.commit()
    return sqlserver_app, email, user_id, mail


def post(client, action, **data):
    return client.post(f"{BASE}/{action}", json=data, headers={"Origin": ORIGIN})


def request_code(client, email, mail):
    assert post(client, "request", email=email).status_code == 202
    return mail.call_args.args[1]


def test_reset_requires_verification_and_revokes_existing_session(recovery):
    app, email, user_id, mail = recovery
    previous_client = app.test_client()
    with previous_client.session_transaction() as session:
        session["user_id"] = user_id
    assert previous_client.get("/api/auth/session").status_code == 200

    client = app.test_client()
    assert post(client, "complete", password=NEW_PASSWORD).status_code == 400
    code = request_code(client, email, mail)
    assert post(client, "verify", email=email, code=code).status_code == 200
    assert post(app.test_client(), "verify", email=email, code=code).status_code == 400
    assert post(client, "complete", password=NEW_PASSWORD).status_code == 200
    mail.assert_called_with(email)
    assert post(client, "complete", password=NEW_PASSWORD).status_code == 400
    assert previous_client.get("/api/auth/session").status_code == 401
    assert client.get("/api/auth/session").status_code == 401

    with app.app_context():
        user = db.session.get(User, user_id)
        assert user.auth_version == 1
        assert check_password_hash(user.password_hash, NEW_PASSWORD)
        assert not check_password_hash(user.password_hash, OLD_PASSWORD)


def test_request_response_does_not_expose_account_and_resend_has_cooldown(recovery):
    app, email, _, mail = recovery
    client = app.test_client()
    unknown = post(client, "request", email="absent@example.test")
    assert mail.call_count == 0
    known = post(client, "request", email=email)
    resend = post(client, "request", email=email)
    assert known.status_code == unknown.status_code == resend.status_code == 202
    assert known.get_json() == unknown.get_json() == resend.get_json()
    assert mail.call_count == 1


def test_reset_otp_attempt_limit_is_stored_in_database(recovery):
    app, email, user_id, mail = recovery
    code = request_code(app.test_client(), email, mail)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        assert post(app.test_client(), "verify", email=email, code=wrong).status_code == 400
    assert post(app.test_client(), "verify", email=email, code=code).status_code == 400
    with app.app_context():
        otp = EmailOTP.query.filter_by(user_id=user_id, purpose="password_reset").one()
        assert otp.attempts == 5
        assert otp.consumed_at is not None
