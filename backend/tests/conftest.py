
"""
Shared SQL Server integration testing configuration.

Integration tests must use the dedicated test database.
The operational application database must never be used
for automated test setup or cleanup.
"""

import os
from pathlib import Path
from unittest.mock import Mock

import pytest
import pyodbc

from dotenv import dotenv_values
from flask import Flask
from sqlalchemy import text, event, select, func
from sqlalchemy.engine import URL

from extensions import db, migrate, limiter


# ---------------------------------------------------------
# Configuration and database safety constants
# ---------------------------------------------------------

BACKEND_DIR = Path(__file__).resolve().parents[1]

MIGRATIONS_DIR = BACKEND_DIR / "migrations"

ALLOWED_TEST_DATABASE = "UniversityStudentSupportPortal_Test"

TRUSTED_ORIGIN = "http://localhost:5173"


class DatabaseSafetyError(RuntimeError):
    """Raised when a database safety validation fails."""


# ---------------------------------------------------------
# Test database configuration
# ---------------------------------------------------------

def get_test_database_url():
    """Build an explicitly authorised SQL Server test URL."""

    if os.getenv("RUN_SQLSERVER_TESTS") != "1":
        raise DatabaseSafetyError(
            "SQL Server integration testing is not authorised. "
            "Set RUN_SQLSERVER_TESTS=1 explicitly."
        )

    server = os.getenv("TEST_DB_SERVER", "").strip()
    database = os.getenv("TEST_DB_NAME", "").strip()

    if not server:
        raise DatabaseSafetyError(
            "TEST_DB_SERVER must be configured."
        )

    if database != ALLOWED_TEST_DATABASE:
        raise DatabaseSafetyError(
            "Only the dedicated SQL Server test database "
            "is permitted."
        )

    # Read connection settings without modifying the .env file
    # or loading application secrets into the environment.
    settings = dotenv_values(BACKEND_DIR / ".env")

    driver = os.getenv(
        "TEST_DB_DRIVER",
        settings.get("DB_DRIVER") or ""
    )

    trust_certificate = os.getenv(
        "TEST_DB_TRUST_SERVER_CERTIFICATE",
        settings.get("DB_TRUST_SERVER_CERTIFICATE") or "no"
    ).lower()

    if driver not in pyodbc.drivers():
        raise DatabaseSafetyError(
            "The configured ODBC driver is not installed."
        )

    if trust_certificate not in {"yes", "no"}:
        raise DatabaseSafetyError(
            "Invalid certificate trust configuration."
        )

    # Reject unexpected ODBC connection-string delimiters.
    for value in (server, database, driver):
        if any(character in value for character in ";{}\r\n"):
            raise DatabaseSafetyError(
                "Invalid database connection configuration."
            )

    connection_string = (
        f"DRIVER={{{driver}}};"
        f"SERVER={server};"
        f"DATABASE={database};"
        "Trusted_Connection=yes;"
        "Encrypt=yes;"
        f"TrustServerCertificate={trust_certificate};"
    )

    return URL.create(
        "mssql+pyodbc",
        query={"odbc_connect": connection_string}
    )


# ---------------------------------------------------------
# Actual database identity verification
# ---------------------------------------------------------

def validate_database_identity(
    actual_database,
    actual_server,
    expected_server,
):
    """Reject unexpected database or server identities."""

    if actual_database != ALLOWED_TEST_DATABASE:
        raise DatabaseSafetyError(
            "Unsafe database connection detected. "
            "Operation blocked."
        )

    if (
        not actual_server
        or not expected_server
        or actual_server.casefold() != expected_server.casefold()
    ):
        raise DatabaseSafetyError(
            "Unexpected SQL Server instance. "
            "Operation blocked."
        )


def verify_test_database(connection):
    """Verify the actual connected SQL Server database."""

    if os.getenv("RUN_SQLSERVER_TESTS") != "1":
        raise DatabaseSafetyError(
            "SQL Server integration testing is not authorised."
        )

    if connection.dialect.name != "mssql":
        raise DatabaseSafetyError(
            "Microsoft SQL Server is required."
        )

    result = connection.execute(
        text(
            "SELECT DB_NAME() AS database_name, "
            "CAST(SERVERPROPERTY('ServerName') "
            "AS NVARCHAR(128)) AS server_name"
        )
    ).mappings().one()

    validate_database_identity(
        actual_database=result["database_name"],
        actual_server=result["server_name"],
        expected_server=os.getenv(
            "TEST_DB_SERVER", ""
        ).strip(),
    )

    return dict(result)


# ---------------------------------------------------------
# Connection-level protection
# ---------------------------------------------------------

def install_connection_guard(engine):
    """Validate database identity on every pool checkout."""

    if engine.dialect.name != "mssql":
        raise DatabaseSafetyError(
            "Only SQL Server engines are permitted."
        )

    expected_server = os.getenv(
        "TEST_DB_SERVER", ""
    ).strip()

    @event.listens_for(engine, "checkout")
    def guard_connection(
        dbapi_connection,
        connection_record,
        connection_proxy,
    ):
        if os.getenv("RUN_SQLSERVER_TESTS") != "1":
            raise DatabaseSafetyError(
                "SQL Server testing is not authorised."
            )

        cursor = dbapi_connection.cursor()

        try:
            cursor.execute(
                "SELECT DB_NAME(), "
                "CAST(SERVERPROPERTY('ServerName') "
                "AS NVARCHAR(128))"
            )

            row = cursor.fetchone()

            if row is None:
                raise DatabaseSafetyError(
                    "Unable to verify database identity."
                )

            validate_database_identity(
                actual_database=row[0],
                actual_server=row[1],
                expected_server=expected_server,
            )

        finally:
            cursor.close()


# ---------------------------------------------------------
# Dedicated Flask test application
# ---------------------------------------------------------

def create_sqlserver_test_app():
    """Create a Flask application using only the test database."""

    # Legacy route/business-logic fixture: intentionally does not install
    # browser middleware. test_security_hardening.py exercises that layer.
    # Full integrated middleware + SQL Server tests remain required.
    test_app = Flask(__name__)

    test_app.config.update(
        TESTING=True,
        DATA_ENCRYPTION_KEY_BYTES=os.urandom(32),
        ENCRYPTION_DATABASE_NAME=ALLOWED_TEST_DATABASE,
        ENCRYPTION_DATABASE_SERVER=os.getenv("TEST_DB_SERVER", "").strip(),
        SECRET_KEY="synthetic-test-only-session-secret",
        SQLALCHEMY_DATABASE_URI=get_test_database_url(),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={
            "pool_pre_ping": True,
            "hide_parameters": True,
        },
        STUDENT_FRONTEND_ORIGIN=TRUSTED_ORIGIN,
        RATELIMIT_STORAGE_URI="memory://",
        RATELIMIT_ENABLED=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=1800,
    )

    db.init_app(test_app)

    migrate.init_app(
        test_app,
        db,
        directory=str(MIGRATIONS_DIR),
    )

    limiter.init_app(test_app)

    # Register all database models.
    import models

    # Register the actual application blueprints.
    from routes.auth import auth_bp
    from routes.student import student_bp
    from routes.staff import staff_bp

    test_app.register_blueprint(auth_bp)
    test_app.register_blueprint(student_bp)
    test_app.register_blueprint(staff_bp)
    from routes.admin import admin_bp
    test_app.register_blueprint(admin_bp)

    with test_app.app_context():
        install_connection_guard(db.engine)

    return test_app


# ---------------------------------------------------------
# Controlled test-data cleanup
# ---------------------------------------------------------

def clear_test_data():
    """
    Remove synthetic records while preserving the schema.

    SQLAlchemy metadata determines foreign key dependency
    ordering. The Alembic version table is not modified.
    """

    db.session.remove()

    with db.engine.begin() as connection:

        verify_test_database(connection)

        for table in reversed(db.metadata.sorted_tables):
            connection.execute(table.delete())


def assert_test_database_empty(connection):
    """Reject unexpected records before integration testing."""

    verify_test_database(connection)

    populated_tables = []

    for table in db.metadata.sorted_tables:

        record_count = connection.execute(
            select(func.count()).select_from(table)
        ).scalar_one()

        if record_count:
            populated_tables.append(table.name)

    if populated_tables:
        raise DatabaseSafetyError(
            "Test database contains unexpected records. "
            "Automatic testing blocked. "
            f"Populated tables: {', '.join(populated_tables)}"
        )


# ---------------------------------------------------------
# Reusable Pytest fixtures
# ---------------------------------------------------------


@pytest.fixture(scope="session")
def sqlserver_test_app():
    """Provide one dedicated SQL Server Flask test application."""

    if os.getenv("RUN_SQLSERVER_TESTS") != "1":
        pytest.skip(
            "SQL Server integration tests require explicit opt-in."
        )

    test_app = create_sqlserver_test_app()

    try:
        with test_app.app_context():

            with db.engine.connect() as connection:
                assert_test_database_empty(connection)

        yield test_app

    finally:
        with test_app.app_context():
            db.session.remove()
            db.engine.dispose()



@pytest.fixture
def sqlserver_app(sqlserver_test_app, monkeypatch):
    """Provide isolated synthetic data for each integration test."""

    from routes import auth as auth_module

    monkeypatch.setenv(
        "OTP_SECRET_KEY",
        "synthetic-test-only-otp-secret"
    )

    monkeypatch.setattr(
        auth_module,
        "send_otp_email",
        Mock(),
    )

    with sqlserver_test_app.app_context():

        with db.engine.connect() as connection:
            assert_test_database_empty(connection)

        limiter.reset()

        try:
            yield sqlserver_test_app

        finally:
            db.session.remove()

            try:
                clear_test_data()

            finally:
                limiter.reset()


@pytest.fixture
def sqlserver_client(sqlserver_app):
    """Provide a Flask client backed by the SQL Server test database."""

    return sqlserver_app.test_client()
