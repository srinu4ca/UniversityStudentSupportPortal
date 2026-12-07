
"""
Automated security tests for authentication and role-based
access control.

Database lookups are mocked to prevent changes to real
user accounts and the SQL Server database.
"""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from flask import Flask, g, jsonify

from extensions import db
from security.authorization import (
    login_required,
    roles_required,
)


@pytest.fixture
def app():
    """Create an isolated Flask application for testing."""

    test_app = Flask(__name__)

    test_app.config.update(
        TESTING=True,
        SECRET_KEY="test-only-secret-key",
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )

    db.init_app(test_app)

    @test_app.get("/protected")
    @login_required
    def protected_endpoint():
        return jsonify({
            "role": g.current_user.role
        }), 200

    @test_app.get("/student")
    @roles_required("student")
    def student_endpoint():
        return jsonify({"status": "success"}), 200

    @test_app.get("/staff")
    @roles_required("staff")
    def staff_endpoint():
        return jsonify({"status": "success"}), 200

    @test_app.get("/admin")
    @roles_required("admin")
    def admin_endpoint():
        return jsonify({"status": "success"}), 200

    @test_app.get("/staff-admin")
    @roles_required("staff", "admin")
    def staff_admin_endpoint():
        return jsonify({"status": "success"}), 200

    return test_app


@pytest.fixture
def client(app):
    """Create a Flask HTTP test client."""

    return app.test_client()


def make_user(
    role="student",
    is_active=True,
    is_email_verified=True,
    auth_version=0,
):
    """Create a simulated database user."""

    return SimpleNamespace(
        id=1,
        role=role,
        is_active=is_active,
        is_email_verified=is_email_verified,
        auth_version=auth_version,
    )


def authenticate(client, user_id=1, auth_version=0):
    """Simulate an already authenticated session."""

    with client.session_transaction() as session:
        session["user_id"] = user_id
        session["auth_version"] = auth_version


@pytest.mark.parametrize(
    "endpoint",
    [
        "/protected",
        "/student",
        "/staff",
        "/admin",
        "/staff-admin",
    ],
)
def test_unauthenticated_access(client, endpoint):
    """Anonymous users cannot access protected endpoints."""

    response = client.get(endpoint)

    assert response.status_code == 401


def test_pending_otp_session(client):
    """Pending OTP authentication must not grant access."""

    with client.session_transaction() as session:
        session["pending_login_user_id"] = 1
        session["pending_login_otp_id"] = 10

    response = client.get("/protected")

    assert response.status_code == 401


@pytest.mark.parametrize(
    "role",
    ["student", "staff", "admin"],
)
def test_authenticated_roles(app, client, role):
    """All valid authenticated roles can access shared resources."""

    authenticate(client)

    with app.app_context():
        with patch.object(
            db.session,
            "get",
            return_value=make_user(role=role),
        ):
            response = client.get("/protected")

    assert response.status_code == 200
    assert response.get_json()["role"] == role


@pytest.mark.parametrize(
    "role,endpoint,expected_status",
    [
        ("student", "/student", 200),
        ("student", "/staff", 403),
        ("student", "/admin", 403),
        ("staff", "/student", 403),
        ("staff", "/staff", 200),
        ("staff", "/admin", 403),
        ("admin", "/student", 403),
        ("admin", "/staff", 403),
        ("admin", "/admin", 200),
        ("student", "/staff-admin", 403),
        ("staff", "/staff-admin", 200),
        ("admin", "/staff-admin", 200),
    ],
)
def test_role_permission_matrix(
    app,
    client,
    role,
    endpoint,
    expected_status,
):
    """Verify permitted and forbidden role combinations."""

    authenticate(client)

    with app.app_context():
        with patch.object(
            db.session,
            "get",
            return_value=make_user(role=role),
        ):
            response = client.get(endpoint)

    assert response.status_code == expected_status


@pytest.mark.parametrize(
    "user_id",
    [None, 0, -1, True, "1"],
)
def test_invalid_session_user_id(client, user_id):
    """Malformed session identities must be rejected."""

    authenticate(client, user_id)

    response = client.get("/protected")

    assert response.status_code == 401


@pytest.mark.parametrize(
    "user,expected_status",
    [
        (None, 401),
        (make_user(is_active=False), 403),
        (make_user(is_email_verified=False), 403),
        (make_user(role="unknown"), 403),
    ],
)
def test_invalid_account_status(
    app,
    client,
    user,
    expected_status,
):
    """Reject deleted, inactive or invalid accounts."""

    authenticate(client)

    with app.app_context():
        with patch.object(
            db.session,
            "get",
            return_value=user,
        ):
            response = client.get("/protected")

    assert response.status_code == expected_status

    with client.session_transaction() as session:
        assert "user_id" not in session


def test_client_supplied_role_ignored(app, client):
    """Client-supplied roles cannot override database roles."""

    authenticate(client)

    with client.session_transaction() as session:
        session["role"] = "admin"

    with app.app_context():
        with patch.object(
            db.session,
            "get",
            return_value=make_user(role="student"),
        ):
            response = client.get(
                "/admin?role=admin",
                headers={"X-Role": "admin"},
            )

    assert response.status_code == 403


def test_forbidden_access_preserves_session(app, client):
    """A role denial must not log out a valid user."""

    authenticate(client)

    with app.app_context():
        with patch.object(
            db.session,
            "get",
            return_value=make_user(role="student"),
        ):
            response = client.get("/admin")

    assert response.status_code == 403

    with client.session_transaction() as session:
        assert session["user_id"] == 1


@pytest.mark.parametrize(
    "roles",
    [(), ("invalid",), ("student", "invalid")],
)
def test_invalid_role_configuration(roles):
    """Reject incorrectly configured security decorators."""

    with pytest.raises(ValueError):
        roles_required(*roles)


@pytest.mark.parametrize("session_version,expected_status", [(0, 401), (1, 200)])
def test_session_version_enforced(app, client, session_version, expected_status):
    """A password reset revokes older sessions while allowing fresh sign-ins."""
    authenticate(client, auth_version=session_version)

    with app.app_context():
        with patch.object(db.session, "get", return_value=make_user(auth_version=1)):
            response = client.get("/protected")

    assert response.status_code == expected_status
    with client.session_transaction() as session:
        if expected_status == 401:
            assert "user_id" not in session
            assert "auth_version" not in session
        else:
            assert session["user_id"] == 1
            assert session["auth_version"] == 1
