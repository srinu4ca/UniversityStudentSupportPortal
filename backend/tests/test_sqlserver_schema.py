
"""
Live SQL Server test database migration and schema validation.

Schema changes require separate explicit authorisation.
The operational application is never imported.
"""

import os

import pytest

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from flask_migrate import upgrade
from sqlalchemy import inspect, select, func

from extensions import db

from conftest import (
    ALLOWED_TEST_DATABASE,
    MIGRATIONS_DIR,
    verify_test_database,
)


def get_expected_migration_heads():
    """Discover the latest revisions from migration files."""

    config = Config()

    config.set_main_option(
        "script_location",
        str(MIGRATIONS_DIR),
    )

    scripts = ScriptDirectory.from_config(config)

    return set(scripts.get_heads())


def get_current_migration_heads(connection):
    """Read the actual database migration revisions."""

    context = MigrationContext.configure(connection)

    return set(context.get_current_heads())


def test_sqlserver_connection_identity(sqlserver_test_app):
    """Verify the actual SQL Server connection."""

    with sqlserver_test_app.app_context():

        with db.engine.connect() as connection:

            identity = verify_test_database(connection)

            assert (
                identity["database_name"]
                == ALLOWED_TEST_DATABASE
            )

            assert (
                identity["server_name"].casefold()
                == os.environ["TEST_DB_SERVER"].strip().casefold()
            )

            print(
                f"\nVerified server: "
                f"{identity['server_name']}"
            )

            print(
                f"Verified database: "
                f"{identity['database_name']}"
            )


def test_apply_sqlserver_migrations(sqlserver_test_app):
    """Apply migrations only with explicit migration permission."""

    if os.getenv("ALLOW_TEST_DB_MIGRATIONS") != "1":
        pytest.skip(
            "Test database migrations require separate permission."
        )

    with sqlserver_test_app.app_context():

        with db.engine.connect() as connection:

            verify_test_database(connection)

            inspector = inspect(connection)

            existing_tables = set(
                inspector.get_table_names()
            )

            current_heads = get_current_migration_heads(
                connection
            )

            expected_heads = get_expected_migration_heads()

            # A database already at the latest revision
            # does not require another migration.
            if current_heads == expected_heads:
                print("\nTest database already at migration head.")
                return

            # Refuse to bootstrap a non-empty or partially
            # migrated database without manual investigation.
            assert not existing_tables, (
                "Migration blocked: test database is not empty."
            )

            assert not current_heads, (
                "Migration blocked: unexpected migration history."
            )

        # The dedicated test Flask application is active.
        # Its SQLAlchemy engine has connection safety guards.
        upgrade(
            directory=str(MIGRATIONS_DIR),
            revision="head",
        )

        with db.engine.connect() as connection:

            verify_test_database(connection)

            actual_heads = get_current_migration_heads(
                connection
            )

            assert actual_heads == expected_heads

            print(
                f"\nApplied migration revisions: "
                f"{sorted(actual_heads)}"
            )


def test_sqlserver_migration_revision(sqlserver_test_app):
    """Verify the database is at the latest migration revision."""

    with sqlserver_test_app.app_context():

        with db.engine.connect() as connection:

            verify_test_database(connection)

            expected_heads = get_expected_migration_heads()

            actual_heads = get_current_migration_heads(
                connection
            )

            assert expected_heads

            assert actual_heads == expected_heads

            print(
                f"\nExpected revisions: {sorted(expected_heads)}"
            )

            print(
                f"Actual revisions: {sorted(actual_heads)}"
            )


def test_sqlserver_model_tables_exist(sqlserver_test_app):
    """Verify migrated tables against SQLAlchemy model metadata."""

    with sqlserver_test_app.app_context():

        with db.engine.connect() as connection:

            verify_test_database(connection)

            expected_tables = {
                table.name
                for table in db.metadata.sorted_tables
            }

            actual_tables = set(
                inspect(connection).get_table_names()
            )

            assert expected_tables

            missing_tables = expected_tables - actual_tables

            assert not missing_tables, (
                f"Missing model tables: {sorted(missing_tables)}"
            )

            assert "alembic_version" in actual_tables

            unexpected_tables = (
                actual_tables
                - expected_tables
                - {"alembic_version"}
            )

            assert not unexpected_tables, (
                f"Unexpected tables: {sorted(unexpected_tables)}"
            )

            print(
                f"\nModel tables: {sorted(expected_tables)}"
            )

            print(
                f"Database tables: {sorted(actual_tables)}"
            )


def test_sqlserver_model_columns_exist(sqlserver_test_app):
    """Verify migrated column names against model metadata."""

    with sqlserver_test_app.app_context():

        with db.engine.connect() as connection:

            verify_test_database(connection)

            inspector = inspect(connection)

            for table in db.metadata.sorted_tables:

                expected_columns = {
                    column.name
                    for column in table.columns
                }

                actual_columns = {
                    column["name"]
                    for column in inspector.get_columns(
                        table.name,
                        schema=table.schema,
                    )
                }

                assert actual_columns == expected_columns, (
                    f"Column mismatch in table {table.name}. "
                    f"Missing: "
                    f"{sorted(expected_columns - actual_columns)}. "
                    f"Unexpected: "
                    f"{sorted(actual_columns - expected_columns)}."
                )


def test_sqlserver_model_tables_are_empty(sqlserver_test_app):
    """Ensure the test database contains no application records."""

    with sqlserver_test_app.app_context():

        with db.engine.connect() as connection:

            verify_test_database(connection)

            for table in db.metadata.sorted_tables:

                record_count = connection.execute(
                    select(func.count()).select_from(table)
                ).scalar_one()

                assert record_count == 0, (
                    f"Unexpected records in {table.name}."
                )

                print(
                    f"\n{table.name}: {record_count} records"
                )
