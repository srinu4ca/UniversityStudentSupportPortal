
"""
Student API functionality and security integration tests.

Uses the actual Student API blueprint, RBAC decorators and
SQLAlchemy models with a dedicated Microsoft SQL Server
test database.

Shared integration fixtures enforce database identity
verification, synthetic test data isolation, rate limiter
reset and controlled cleanup.

The operational application database is not targeted.
"""

import pytest

from sqlalchemy import select, func

from extensions import db

from models import (
    User,
    StudentProfile,
    StaffProfile,
    SupportCategory,
    SupportRequest,
    CaseNote,
    AuditLog,
)

from models.user import utc_now


BASE_URL = "/api/student"
TRUSTED_ORIGIN = "http://localhost:5173"

ENDPOINTS = (
    ("GET", "/profile"),
    ("PATCH", "/profile"),
    ("GET", "/support-categories"),
    ("GET", "/support-requests"),
    ("POST", "/support-requests"),
    ("GET", "/support-requests/SR-INVALID"),
)



@pytest.fixture
def app(sqlserver_app):
    """Use the shared, guarded SQL Server integration fixture."""

    return sqlserver_app
  


@pytest.fixture
def client(app):
    """Create a Flask test client."""

    return app.test_client()


@pytest.fixture
def records(app):
    """Create synthetic users, profiles and support records."""

    def create_user(email, role):
        user = User(
            email=email,
            password_hash="test-only-placeholder",
            role=role,
            is_active=True,
            is_email_verified=True,
        )

        db.session.add(user)
        db.session.flush()

        return user

    student_a = create_user(
        "student-a@example.test", "student"
    )

    student_b = create_user(
        "student-b@example.test", "student"
    )

    staff_user = create_user(
        "staff@example.test", "staff"
    )

    admin_user = create_user(
        "admin@example.test", "admin"
    )

    profile_a = StudentProfile(
        user_id=student_a.id,
        student_id="TEST-A",
        first_name="Student",
        last_name="Alpha",
    )

    profile_b = StudentProfile(
        user_id=student_b.id,
        student_id="TEST-B",
        first_name="Student",
        last_name="Beta",
    )

    staff = StaffProfile(
        user_id=staff_user.id,
        staff_id="TEST-STAFF",
        first_name="Support",
        last_name="Officer",
    )

    active_category = SupportCategory(
        name="Academic",
        description="Synthetic academic support",
        is_active=True,
    )

    inactive_category = SupportCategory(
        name="Inactive Category",
        is_active=False,
    )

    staff.department_category = active_category
    db.session.add_all([
        profile_a,
        profile_b,
        staff,
        active_category,
        inactive_category,
    ])

    db.session.flush()

    case_a = SupportRequest(
        student_profile_id=profile_a.id,
        category_id=active_category.id,
        assigned_staff_id=staff.id,
        subject="Student A request",
        description="Synthetic description for Student A",
        status="In Progress",
    )

    case_b = SupportRequest(
        student_profile_id=profile_b.id,
        category_id=active_category.id,
        subject="Student B request",
        description="Synthetic description for Student B",
    )

    archived_case = SupportRequest(
        student_profile_id=profile_a.id,
        category_id=active_category.id,
        subject="Archived request",
        description="Synthetic archived request",
        status="Closed",
        closed_at=utc_now(),
        is_archived=True,
        archived_at=utc_now(),
    )

    db.session.add_all([
        case_a,
        case_b,
        archived_case,
    ])

    db.session.flush()

    note = CaseNote(
        support_request_id=case_a.id,
        staff_profile_id=staff.id,
        note="CONFIDENTIAL_INTERNAL_TEST_NOTE",
    )

    db.session.add(note)
    db.session.commit()

    return {
        "student_a": student_a.id,
        "student_b": student_b.id,
        "staff": staff_user.id,
        "admin": admin_user.id,
        "profile_a": profile_a.id,
        "profile_b": profile_b.id,
        "active_category": active_category.id,
        "inactive_category": inactive_category.id,
        "case_a": case_a.request_reference,
        "case_b": case_b.request_reference,
        "archived_case": archived_case.request_reference,
    }


def authenticate(client, user_id):
    """Simulate an authenticated session after OTP verification."""

    with client.session_transaction() as session:
        session.clear()
        session["user_id"] = user_id


def valid_payload(records):
    """Return a valid synthetic support request."""

    return {
        "category_id": records["active_category"],
        "subject": "Test support request",
        "description": "Synthetic support request description.",
    }


def submit_request(
    client,
    payload,
    origin=TRUSTED_ORIGIN,
):
    """Submit a JSON support request."""

    return client.post(
        f"{BASE_URL}/support-requests",
        json=payload,
        headers={"Origin": origin},
    )


def request_count():
    """Count persisted support requests."""

    return db.session.scalar(
        select(func.count()).select_from(SupportRequest)
    )


@pytest.mark.parametrize("method,path", ENDPOINTS)
def test_unauthenticated_access(client, method, path):
    response = client.open(
        f"{BASE_URL}{path}",
        method=method,
    )

    assert response.status_code == 401


def test_pending_otp_session_rejected(client, records):
    with client.session_transaction() as session:
        session["pending_login_user_id"] = records["student_a"]

    response = client.get(f"{BASE_URL}/profile")

    assert response.status_code == 401


@pytest.mark.parametrize("role", ["staff", "admin"])
@pytest.mark.parametrize("method,path", ENDPOINTS)
def test_non_student_roles_rejected(
    client, records, role, method, path
):
    authenticate(client, records[role])

    response = client.open(
        f"{BASE_URL}{path}",
        method=method,
    )

    assert response.status_code == 403


def test_own_student_profile(client, records):
    authenticate(client, records["student_a"])

    response = client.get(f"{BASE_URL}/profile")

    assert response.status_code == 200

    profile = response.get_json()["profile"]

    assert profile["student_id"] == "TEST-A"
    assert profile["last_name"] == "Alpha"
    assert profile["email"] == "student-a@example.test"
    assert "password_hash" not in profile


def test_active_categories_only(client, records):
    authenticate(client, records["student_a"])

    response = client.get(
        f"{BASE_URL}/support-categories"
    )

    assert response.status_code == 200

    categories = response.get_json()["categories"]

    assert len(categories) == 1
    assert categories[0]["id"] == records["active_category"]
    assert categories[0]["name"] == "Academic"


def test_successful_request_creation(client, records):
    authenticate(client, records["student_a"])

    before = request_count()

    response = submit_request(
        client,
        valid_payload(records),
    )

    assert response.status_code == 201
    assert request_count() == before + 1

    result = response.get_json()["request"]

    case = db.session.scalar(
        select(SupportRequest).where(
            SupportRequest.request_reference
            == result["request_reference"]
        )
    )

    assert case is not None
    assert case.student_profile_id == records["profile_a"]
    assert case.category_id == records["active_category"]
    assert case.status == "New"
    assert case.assigned_staff_id is None
    assert case.is_archived is False
    assert case.closed_at is None
    assert case.created_at is not None


def test_submission_trims_whitespace(client, records):
    authenticate(client, records["student_a"])

    payload = valid_payload(records)
    payload["subject"] = "  Test subject  "
    payload["description"] = "  Test description  "

    response = submit_request(client, payload)

    assert response.status_code == 201

    result = response.get_json()["request"]

    assert result["subject"] == "Test subject"
    assert result["description"] == "Test description"


@pytest.mark.parametrize(
    "field,value",
    [
        ("category_id", True),
        ("category_id", "1"),
        ("category_id", 0),
        ("category_id", -1),
        ("category_id", 2147483648),
        ("subject", ""),
        ("subject", "   "),
        ("subject", None),
        ("subject", 123),
        ("subject", "x" * 201),
        ("subject", "\x00invalid"),
        ("description", ""),
        ("description", "   "),
        ("description", None),
        ("description", 123),
        ("description", "x" * 5001),
        ("description", "\x00invalid"),
    ],
)
def test_invalid_submission_fields(
    client, records, field, value
):
    authenticate(client, records["student_a"])

    before = request_count()

    payload = valid_payload(records)
    payload[field] = value

    response = submit_request(client, payload)

    assert response.status_code == 400
    assert request_count() == before


@pytest.mark.parametrize(
    "field",
    ["category_id", "subject", "description"],
)
def test_missing_required_fields(client, records, field):
    authenticate(client, records["student_a"])

    before = request_count()

    payload = valid_payload(records)
    del payload[field]

    response = submit_request(client, payload)

    assert response.status_code == 400
    assert request_count() == before


@pytest.mark.parametrize(
    "field,value",
    [
        ("student_profile_id", 999),
        ("assigned_staff_id", 999),
        ("status", "Closed"),
        ("is_archived", True),
        ("request_reference", "FORGED-REFERENCE"),
        ("closed_at", "2026-01-01"),
    ],
)
def test_mass_assignment_rejected(
    client, records, field, value
):
    authenticate(client, records["student_a"])

    before = request_count()

    payload = valid_payload(records)
    payload[field] = value

    response = submit_request(client, payload)

    assert response.status_code == 400
    assert request_count() == before


def test_inactive_category_rejected(client, records):
    authenticate(client, records["student_a"])

    before = request_count()

    payload = valid_payload(records)
    payload["category_id"] = records["inactive_category"]

    response = submit_request(client, payload)

    assert response.status_code == 400
    assert request_count() == before


def test_nonexistent_category_rejected(client, records):
    authenticate(client, records["student_a"])

    before = request_count()

    highest_id = db.session.scalar(
        select(func.max(SupportCategory.id))
    )

    payload = valid_payload(records)
    payload["category_id"] = highest_id + 1

    response = submit_request(client, payload)

    assert response.status_code == 400
    assert request_count() == before


def test_malformed_json_rejected(client, records):
    authenticate(client, records["student_a"])

    before = request_count()

    response = client.post(
        f"{BASE_URL}/support-requests",
        data="{invalid-json",
        content_type="application/json",
        headers={"Origin": TRUSTED_ORIGIN},
    )

    assert response.status_code == 400
    assert request_count() == before


def test_json_array_rejected(client, records):
    authenticate(client, records["student_a"])

    response = submit_request(client, [])

    assert response.status_code == 400


def test_non_json_submission_rejected(client, records):
    authenticate(client, records["student_a"])

    before = request_count()

    response = client.post(
        f"{BASE_URL}/support-requests",
        data=valid_payload(records),
        headers={"Origin": TRUSTED_ORIGIN},
    )

    assert response.status_code == 415
    assert request_count() == before


@pytest.mark.parametrize(
    "origin",
    [
        "https://untrusted.example.test",
        "null",
        "http://localhost:5174",
    ],
)
def test_untrusted_origin_rejected(client, records, origin):
    authenticate(client, records["student_a"])

    before = request_count()

    response = submit_request(
        client,
        valid_payload(records),
        origin=origin,
    )

    assert response.status_code == 403
    assert request_count() == before


def test_missing_origin_rejected(client, records):
    authenticate(client, records["student_a"])

    before = request_count()

    response = client.post(
        f"{BASE_URL}/support-requests",
        json=valid_payload(records),
    )

    assert response.status_code == 403
    assert request_count() == before


def test_oversized_body_rejected(client, records):
    authenticate(client, records["student_a"])

    before = request_count()

    payload = valid_payload(records)
    payload["description"] = "x" * (65 * 1024)

    response = submit_request(client, payload)

    assert response.status_code == 413
    assert request_count() == before


def test_student_list_ownership(client, records):
    authenticate(client, records["student_a"])

    response = client.get(
        f"{BASE_URL}/support-requests"
    )

    assert response.status_code == 200

    result = response.get_json()

    references = {
        case["request_reference"]
        for case in result["requests"]
    }

    assert references == {records["case_a"]}
    assert result["pagination"]["total"] == 1


def test_other_student_list_ownership(client, records):
    authenticate(client, records["student_b"])

    response = client.get(
        f"{BASE_URL}/support-requests"
    )

    assert response.status_code == 200

    references = {
        case["request_reference"]
        for case in response.get_json()["requests"]
    }

    assert references == {records["case_b"]}


def test_own_request_details(client, records):
    authenticate(client, records["student_a"])

    reference = records["case_a"]

    response = client.get(
        f"{BASE_URL}/support-requests/{reference}"
    )

    assert response.status_code == 200

    case = response.get_json()["request"]

    assert case["request_reference"] == reference
    assert case["subject"] == "Student A request"
    assert case["description"] == (
        "Synthetic description for Student A"
    )

    assert case["assigned_staff"]["name"] == (
        "Support Officer"
    )


@pytest.mark.parametrize(
    "student,reference",
    [
        ("student_a", "case_b"),
        ("student_b", "case_a"),
    ],
)
def test_cross_student_access_rejected(
    client, records, student, reference
):
    authenticate(client, records[student])

    response = client.get(
        f"{BASE_URL}/support-requests/{records[reference]}"
    )

    assert response.status_code == 404


def test_unknown_request_rejected(client, records):
    authenticate(client, records["student_a"])

    from uuid import uuid4

    reference = f"SR-{uuid4().hex.upper()}"

    response = client.get(
        f"{BASE_URL}/support-requests/{reference}"
    )

    assert response.status_code == 404


def test_invalid_reference_rejected(client, records):
    authenticate(client, records["student_a"])

    response = client.get(
        f"{BASE_URL}/support-requests/SR-INVALID"
    )

    assert response.status_code == 404


def test_archived_request_details_rejected(client, records):
    authenticate(client, records["student_a"])

    reference = records["archived_case"]

    response = client.get(
        f"{BASE_URL}/support-requests/{reference}"
    )

    assert response.status_code == 404


def test_internal_notes_never_exposed(client, records):
    authenticate(client, records["student_a"])

    reference = records["case_a"]

    responses = [
        client.get(f"{BASE_URL}/support-requests"),
        client.get(
            f"{BASE_URL}/support-requests/{reference}"
        ),
    ]

    for response in responses:
        assert response.status_code == 200

        body = response.get_data(as_text=True)

        assert "CONFIDENTIAL_INTERNAL_TEST_NOTE" not in body
        assert "case_notes" not in body
        assert "staff_profile_id" not in body
        assert "password_hash" not in body


def test_request_pagination(client, records):
    authenticate(client, records["student_a"])

    response = submit_request(
        client,
        valid_payload(records),
    )

    assert response.status_code == 201

    first_page = client.get(
        f"{BASE_URL}/support-requests?page=1&per_page=1"
    )

    second_page = client.get(
        f"{BASE_URL}/support-requests?page=2&per_page=1"
    )

    assert first_page.status_code == 200
    assert second_page.status_code == 200

    first = first_page.get_json()
    second = second_page.get_json()

    assert len(first["requests"]) == 1
    assert len(second["requests"]) == 1

    assert first["pagination"]["total"] == 2
    assert first["pagination"]["has_next"] is True
    assert second["pagination"]["has_prev"] is True

    assert (
        first["requests"][0]["request_reference"]
        != second["requests"][0]["request_reference"]
    )


@pytest.mark.parametrize(
    "query",
    [
        "page=0",
        "page=-1",
        "page=abc",
        "per_page=0",
        "per_page=101",
        "per_page=abc",
    ],
)
def test_invalid_pagination_rejected(
    client, records, query
):
    authenticate(client, records["student_a"])

    response = client.get(
        f"{BASE_URL}/support-requests?{query}"
    )

    assert response.status_code == 400


def test_sensitive_response_cache_protection(client, records):
    authenticate(client, records["student_a"])

    response = client.get(f"{BASE_URL}/profile")

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_submission_rate_limit(client, records):
    authenticate(client, records["student_a"])

    before = request_count()

    for _ in range(10):
        response = submit_request(
            client,
            valid_payload(records),
        )

        assert response.status_code == 201

    blocked = submit_request(
        client,
        valid_payload(records),
    )

    assert blocked.status_code == 429
    assert request_count() == before + 10


def test_profile_update_ownership_and_audit(client, records):
    authenticate(client, records["student_a"])
    response = client.patch(f"{BASE_URL}/profile", json={"first_name": "  Updated  ", "middle_name": None, "course": "Computing"}, headers={"Origin": TRUSTED_ORIGIN})
    assert response.status_code == 200
    assert response.get_json()["profile"]["first_name"] == "Updated"
    db.session.expire_all()
    assert db.session.get(StudentProfile, records["profile_a"]).first_name == "Updated"
    assert db.session.get(StudentProfile, records["profile_b"]).first_name == "Student"
    event = db.session.scalar(select(AuditLog).where(AuditLog.event == "student_profile_updated"))
    assert event.actor_id == records["student_a"]
    assert event.target_id == str(records["profile_a"])

@pytest.mark.parametrize("payload", [{"first_name": " "}, {"last_name": None}, {"course": 12}, {"first_name": "x"*101}, {"role": "admin"}, {"student_id": "OTHER"}, {"email": "other@example.test"}, {"user_id": 2}, {"is_active": False}, {"is_email_verified": False}, {"password_hash": "x"}, {}, {"first_name": "Good", "semester": []}])
def test_invalid_profile_update(client, records, payload):
    authenticate(client, records["student_a"])
    response = client.patch(f"{BASE_URL}/profile", json=payload, headers={"Origin": TRUSTED_ORIGIN})
    assert response.status_code == 400
    db.session.expire_all()
    assert db.session.get(StudentProfile, records["profile_a"]).first_name == "Student"

@pytest.mark.parametrize("origin", [None, "https://untrusted.example"])
def test_profile_update_origin(client, records, origin):
    authenticate(client, records["student_a"])
    headers = {"Origin": origin} if origin else {}
    assert client.patch(f"{BASE_URL}/profile", json={"first_name": "Changed"}, headers=headers).status_code == 403
