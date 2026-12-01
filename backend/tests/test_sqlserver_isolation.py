
"""
Live SQL Server integration infrastructure tests.

All records are synthetic and must remain within the
dedicated SQL Server test database.
"""

from uuid import uuid4
from unittest.mock import Mock

import pytest

from sqlalchemy import inspect, select, func
from sqlalchemy.exc import IntegrityError
from alembic.migration import MigrationContext

from extensions import db
from models import User, StudentProfile, SupportCategory

from conftest import (
    ALLOWED_TEST_DATABASE,
    DatabaseSafetyError,
    verify_test_database,
    assert_test_database_empty,
    clear_test_data,
)


# ---------------------------------------------------------
# Synthetic test record helpers
# ---------------------------------------------------------

def create_synthetic_category():
    """Create a unique disposable support category."""

    category = SupportCategory(
        name=f"Isolation Test {uuid4().hex}",
        description="Synthetic database isolation test record.",
        is_active=True,
    )

    db.session.add(category)
    db.session.commit()

    return category


def create_synthetic_student():
    """Create a synthetic user and dependent student profile."""

    identifier = uuid4().hex

    user = User(
        email=f"isolation-{identifier}@example.invalid",
        password_hash="synthetic-not-a-real-password-hash",
        role="student",
        is_active=True,
        is_email_verified=True,
    )

    db.session.add(user)
    db.session.flush()

    profile = StudentProfile(
        user_id=user.id,
        student_id=f"TEST-{identifier}",
        first_name="Synthetic",
        last_name="Student",
    )

    db.session.add(profile)
    db.session.commit()

    return user, profile


# ---------------------------------------------------------
# Live database identity
# ---------------------------------------------------------

def test_fixture_uses_dedicated_sqlserver_database(
    sqlserver_app,
):
    assert db.engine.dialect.name == "mssql"

    with db.engine.connect() as connection:

        identity = verify_test_database(connection)

        assert identity["database_name"] == (
            ALLOWED_TEST_DATABASE
        )


# ---------------------------------------------------------
# Insert and retrieve synthetic records
# ---------------------------------------------------------

def test_synthetic_record_insert_and_retrieve(
    sqlserver_app,
):
    category = create_synthetic_category()

    category_id = category.id
    category_name = category.name

    db.session.remove()

    retrieved = db.session.get(
        SupportCategory,
        category_id,
    )

    assert retrieved is not None
    assert retrieved.name == category_name
    assert retrieved.is_active is True


# ---------------------------------------------------------
# SQL Server foreign key enforcement
# ---------------------------------------------------------

def test_live_foreign_key_enforcement(sqlserver_app):

    maximum_user_id = db.session.execute(
        select(func.max(User.id))
    ).scalar_one()

    nonexistent_user_id = (
        maximum_user_id or 0
    ) + 1

    profile = StudentProfile(
        user_id=nonexistent_user_id,
        student_id=f"TEST-{uuid4().hex}",
        first_name="Invalid",
        last_name="Relationship",
    )

    db.session.add(profile)

    with pytest.raises(IntegrityError):
        db.session.commit()

    db.session.rollback()

    record_count = db.session.execute(
        select(func.count()).select_from(StudentProfile)
    ).scalar_one()

    assert record_count == 0


# ---------------------------------------------------------
# Unexpected record protection
# ---------------------------------------------------------

def test_nonempty_database_is_rejected(sqlserver_app):

    create_synthetic_category()

    with db.engine.connect() as connection:

        with pytest.raises(
            DatabaseSafetyError,
            match="unexpected records",
        ):
            assert_test_database_empty(connection)


# ---------------------------------------------------------
# Controlled cleanup and dependency ordering
# ---------------------------------------------------------

def test_cleanup_removes_dependent_records(sqlserver_app):

    user, profile = create_synthetic_student()

    user_id = user.id
    profile_id = profile.id

    category = create_synthetic_category()
    category_id = category.id

    clear_test_data()

    assert db.session.get(User, user_id) is None

    assert db.session.get(
        StudentProfile,
        profile_id,
    ) is None

    assert db.session.get(
        SupportCategory,
        category_id,
    ) is None

    with db.engine.connect() as connection:
        assert_test_database_empty(connection)


# ---------------------------------------------------------
# Schema and migration preservation
# ---------------------------------------------------------

def test_cleanup_preserves_schema_and_revision(
    sqlserver_app,
):

    with db.engine.connect() as connection:

        verify_test_database(connection)

        tables_before = set(
            inspect(connection).get_table_names()
        )

        revisions_before = set(
            MigrationContext.configure(
                connection
            ).get_current_heads()
        )

    assert tables_before
    assert revisions_before

    create_synthetic_category()

    clear_test_data()

    with db.engine.connect() as connection:

        verify_test_database(connection)

        tables_after = set(
            inspect(connection).get_table_names()
        )

        revisions_after = set(
            MigrationContext.configure(
                connection
            ).get_current_heads()
        )

        assert tables_after == tables_before
        assert revisions_after == revisions_before

        assert_test_database_empty(connection)


# ---------------------------------------------------------
# Real email delivery protection
# ---------------------------------------------------------

def test_email_delivery_is_mocked(sqlserver_app):

    from routes import auth as auth_module

    assert isinstance(
        auth_module.send_otp_email,
        Mock,
    )

    auth_module.send_otp_email(
        "synthetic@example.invalid",
        "123456",
    )

    auth_module.send_otp_email.assert_called_once_with(
        "synthetic@example.invalid",
        "123456",
    )


# ---------------------------------------------------------
# Fixture teardown verification
# ---------------------------------------------------------

def test_fixture_teardown_removes_records(
    sqlserver_test_app,
    request,
):

    # Register the verification before requesting the
    # function-scoped fixture. Pytest executes finalizers
    # in reverse registration order.
    def verify_after_cleanup():

        with sqlserver_test_app.app_context():

            with db.engine.connect() as connection:

                assert_test_database_empty(connection)

    request.addfinalizer(verify_after_cleanup)

    request.getfixturevalue("sqlserver_app")

    category = create_synthetic_category()

    assert category.id is not None

    # Deliberately leave the record in the database.
    # The sqlserver_app fixture must remove it during teardown.
