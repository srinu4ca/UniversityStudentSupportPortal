
"""
Unit tests for SQL Server integration testing safety controls.

Database connections and external configuration are mocked.
Neither the operational database nor the dedicated test
database is modified by these tests.
"""

from unittest.mock import Mock, MagicMock

import pytest

import conftest as safety


TEST_SERVER = r"TEST-PC\TESTINSTANCE"
TEST_DRIVER = "ODBC Driver 18 for SQL Server"


# ---------------------------------------------------------
# Isolated configuration fixture
# ---------------------------------------------------------

@pytest.fixture
def valid_configuration(monkeypatch):
    """Provide deterministic synthetic test configuration."""

    monkeypatch.setenv("RUN_SQLSERVER_TESTS", "1")
    monkeypatch.setenv("TEST_DB_SERVER", TEST_SERVER)

    monkeypatch.setenv(
        "TEST_DB_NAME",
        safety.ALLOWED_TEST_DATABASE,
    )

    monkeypatch.setenv("TEST_DB_DRIVER", TEST_DRIVER)

    monkeypatch.setenv(
        "TEST_DB_TRUST_SERVER_CERTIFICATE",
        "no",
    )

    # Do not depend on the real application .env file.
    monkeypatch.setattr(
        safety,
        "dotenv_values",
        lambda *args, **kwargs: {},
    )

    # Do not depend on installed ODBC drivers.
    monkeypatch.setattr(
        safety.pyodbc,
        "drivers",
        lambda: [TEST_DRIVER],
    )


# ---------------------------------------------------------
# Execution authorisation tests
# ---------------------------------------------------------

@pytest.mark.parametrize(
    "permission",
    [None, "", "0", "true", "yes"],
)
def test_explicit_permission_required(
    valid_configuration,
    monkeypatch,
    permission,
):
    if permission is None:
        monkeypatch.delenv(
            "RUN_SQLSERVER_TESTS",
            raising=False,
        )
    else:
        monkeypatch.setenv(
            "RUN_SQLSERVER_TESTS",
            permission,
        )

    with pytest.raises(
        safety.DatabaseSafetyError,
        match="not authorised",
    ):
        safety.get_test_database_url()


# ---------------------------------------------------------
# Database configuration tests
# ---------------------------------------------------------

@pytest.mark.parametrize("server", [None, "", "   "])
def test_missing_server_rejected(
    valid_configuration,
    monkeypatch,
    server,
):
    if server is None:
        monkeypatch.delenv(
            "TEST_DB_SERVER",
            raising=False,
        )
    else:
        monkeypatch.setenv("TEST_DB_SERVER", server)

    with pytest.raises(
        safety.DatabaseSafetyError,
        match="TEST_DB_SERVER",
    ):
        safety.get_test_database_url()


@pytest.mark.parametrize(
    "database",
    [
        None,
        "",
        "UniversityStudentSupportPortal",
        "master",
        "tempdb",
        "UnknownDatabase",
        "UniversityStudentSupportPortal_Test_Backup",
    ],
)
def test_unsafe_database_rejected(
    valid_configuration,
    monkeypatch,
    database,
):
    if database is None:
        monkeypatch.delenv(
            "TEST_DB_NAME",
            raising=False,
        )
    else:
        monkeypatch.setenv("TEST_DB_NAME", database)

    with pytest.raises(
        safety.DatabaseSafetyError,
        match="dedicated SQL Server test database",
    ):
        safety.get_test_database_url()


def test_unavailable_odbc_driver_rejected(
    valid_configuration,
    monkeypatch,
):
    monkeypatch.setenv(
        "TEST_DB_DRIVER",
        "Unavailable Driver",
    )

    with pytest.raises(
        safety.DatabaseSafetyError,
        match="not installed",
    ):
        safety.get_test_database_url()


@pytest.mark.parametrize(
    "certificate_setting",
    ["invalid", "true", "1", ""],
)
def test_invalid_certificate_setting_rejected(
    valid_configuration,
    monkeypatch,
    certificate_setting,
):
    monkeypatch.setenv(
        "TEST_DB_TRUST_SERVER_CERTIFICATE",
        certificate_setting,
    )

    with pytest.raises(
        safety.DatabaseSafetyError,
        match="certificate trust",
    ):
        safety.get_test_database_url()


# ---------------------------------------------------------
# Connection-string injection protection
# ---------------------------------------------------------

@pytest.mark.parametrize(
    "server",
    [
        "TEST-PC;DATABASE=master",
        "TEST-PC;Encrypt=no",
        "TEST-PC{invalid}",
        "TEST-PC\ninvalid",
        "TEST-PC\rinvalid",
    ],
)
def test_connection_string_injection_rejected(
    valid_configuration,
    monkeypatch,
    server,
):
    with pytest.raises(
        safety.DatabaseSafetyError,
        match="Invalid database connection",
    ):
        monkeypatch.setenv("TEST_DB_SERVER", server)
        safety.get_test_database_url()


# ---------------------------------------------------------
# Valid configuration tests
# ---------------------------------------------------------

def test_valid_sqlserver_url(valid_configuration):
    url = safety.get_test_database_url()

    assert url.drivername == "mssql+pyodbc"

    connection_string = url.query["odbc_connect"]

    assert f"DRIVER={{{TEST_DRIVER}}};" in connection_string
    assert f"SERVER={TEST_SERVER};" in connection_string

    assert (
        f"DATABASE={safety.ALLOWED_TEST_DATABASE};"
        in connection_string
    )

    assert "Trusted_Connection=yes;" in connection_string
    assert "Encrypt=yes;" in connection_string
    assert "TrustServerCertificate=no;" in connection_string


def test_no_application_database_fallback(
    valid_configuration,
    monkeypatch,
):
    monkeypatch.delenv(
        "TEST_DB_NAME",
        raising=False,
    )

    monkeypatch.setenv(
        "DB_NAME",
        "UniversityStudentSupportPortal",
    )

    with pytest.raises(safety.DatabaseSafetyError):
        safety.get_test_database_url()


# ---------------------------------------------------------
# Actual database identity validation
# ---------------------------------------------------------

@pytest.mark.parametrize(
    "actual_database",
    [
        None,
        "",
        "UniversityStudentSupportPortal",
        "master",
        "UnknownDatabase",
    ],
)
def test_wrong_actual_database_rejected(actual_database):
    with pytest.raises(
        safety.DatabaseSafetyError,
        match="Unsafe database connection",
    ):
        safety.validate_database_identity(
            actual_database=actual_database,
            actual_server=TEST_SERVER,
            expected_server=TEST_SERVER,
        )


@pytest.mark.parametrize(
    "actual_server",
    [
        None,
        "",
        r"OTHER-PC\OTHERINSTANCE",
    ],
)
def test_wrong_actual_server_rejected(actual_server):
    with pytest.raises(
        safety.DatabaseSafetyError,
        match="Unexpected SQL Server",
    ):
        safety.validate_database_identity(
            actual_database=safety.ALLOWED_TEST_DATABASE,
            actual_server=actual_server,
            expected_server=TEST_SERVER,
        )


def test_missing_expected_server_rejected():
    with pytest.raises(
        safety.DatabaseSafetyError,
        match="Unexpected SQL Server",
    ):
        safety.validate_database_identity(
            actual_database=safety.ALLOWED_TEST_DATABASE,
            actual_server=TEST_SERVER,
            expected_server="",
        )


def test_valid_database_identity_accepted():
    safety.validate_database_identity(
        actual_database=safety.ALLOWED_TEST_DATABASE,
        actual_server=TEST_SERVER,
        expected_server=TEST_SERVER,
    )


def test_server_identity_is_case_insensitive():
    safety.validate_database_identity(
        actual_database=safety.ALLOWED_TEST_DATABASE,
        actual_server=TEST_SERVER.lower(),
        expected_server=TEST_SERVER.upper(),
    )


# ---------------------------------------------------------
# Live connection verification logic (mocked)
# ---------------------------------------------------------

def make_mock_connection(database, server):
    connection = Mock()
    connection.dialect.name = "mssql"

    connection.execute.return_value.mappings.return_value.one.return_value = {
        "database_name": database,
        "server_name": server,
    }

    return connection


def test_non_sqlserver_connection_rejected(
    valid_configuration,
):
    connection = Mock()
    connection.dialect.name = "sqlite"

    with pytest.raises(
        safety.DatabaseSafetyError,
        match="Microsoft SQL Server is required",
    ):
        safety.verify_test_database(connection)

    connection.execute.assert_not_called()


def test_connection_verification_requires_permission(
    valid_configuration,
    monkeypatch,
):
    monkeypatch.delenv(
        "RUN_SQLSERVER_TESTS",
        raising=False,
    )

    connection = Mock()

    with pytest.raises(
        safety.DatabaseSafetyError,
        match="not authorised",
    ):
        safety.verify_test_database(connection)

    connection.execute.assert_not_called()


def test_actual_operational_connection_rejected(
    valid_configuration,
):
    connection = make_mock_connection(
        "UniversityStudentSupportPortal",
        TEST_SERVER,
    )

    with pytest.raises(
        safety.DatabaseSafetyError,
        match="Unsafe database connection",
    ):
        safety.verify_test_database(connection)


def test_actual_wrong_server_connection_rejected(
    valid_configuration,
):
    connection = make_mock_connection(
        safety.ALLOWED_TEST_DATABASE,
        r"OTHER-PC\OTHERINSTANCE",
    )

    with pytest.raises(
        safety.DatabaseSafetyError,
        match="Unexpected SQL Server",
    ):
        safety.verify_test_database(connection)


def test_valid_connection_verification(
    valid_configuration,
):
    connection = make_mock_connection(
        safety.ALLOWED_TEST_DATABASE,
        TEST_SERVER,
    )

    result = safety.verify_test_database(connection)

    assert result["database_name"] == (
        safety.ALLOWED_TEST_DATABASE
    )

    assert result["server_name"] == TEST_SERVER

    connection.execute.assert_called_once()

    statement = str(connection.execute.call_args.args[0])

    assert "DB_NAME()" in statement
    assert "SERVERPROPERTY('ServerName')" in statement


def test_non_sqlserver_engine_guard_rejected():
    engine = Mock()
    engine.dialect.name = "sqlite"

    with pytest.raises(
        safety.DatabaseSafetyError,
        match="Only SQL Server engines",
    ):
        safety.install_connection_guard(engine)


# ---------------------------------------------------------
# Cleanup safety
# ---------------------------------------------------------

def test_cleanup_blocked_on_operational_database(
    valid_configuration,
    monkeypatch,
):
    connection = make_mock_connection(
        "UniversityStudentSupportPortal",
        TEST_SERVER,
    )

    fake_db = MagicMock()

    fake_db.engine.begin.return_value.__enter__.return_value = (
        connection
    )

    monkeypatch.setattr(safety, "db", fake_db)

    with pytest.raises(
        safety.DatabaseSafetyError,
        match="Unsafe database connection",
    ):
        safety.clear_test_data()

    # Only the identity verification query may execute.
    # No DELETE statement must be issued.
    connection.execute.assert_called_once()

    statement = str(connection.execute.call_args.args[0])

    assert "DB_NAME()" in statement
    assert "DELETE" not in statement.upper()
