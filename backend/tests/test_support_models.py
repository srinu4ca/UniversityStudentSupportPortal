
"""
Automated database integrity tests for support case management.

Tests use an isolated in-memory database with foreign key
enforcement enabled. No SQL Server records are modified.
"""

import pytest

from flask import Flask
from sqlalchemy import event, select, func
from sqlalchemy.exc import IntegrityError

from extensions import db

from models import (
    User,
    StudentProfile,
    StaffProfile,
    SupportCategory,
    SupportRequest,
    CaseNote,
)

from models.user import utc_now
from models.support import CASE_STATUSES

from scripts.seed_support_categories import (
    DEFAULT_SUPPORT_CATEGORIES,
    seed_support_categories,
)


@pytest.fixture
def app():
    """Create an isolated database for each test."""

    test_app = Flask(__name__)

    test_app.config.update(
        TESTING=True,
        SECRET_KEY="test-only-secret-key",
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )

    db.init_app(test_app)

    with test_app.app_context():

        @event.listens_for(db.engine, "connect")
        def enable_foreign_keys(connection, record):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        db.create_all()

        yield test_app

        db.session.remove()
        db.drop_all()


@pytest.fixture
def records(app):
    """Create synthetic student, staff and category records."""

    student_user = User(
        email="student@example.test",
        password_hash="test-only-placeholder",
        role="student",
        is_active=True,
        is_email_verified=True,
    )

    staff_user = User(
        email="staff@example.test",
        password_hash="test-only-placeholder",
        role="staff",
        is_active=True,
        is_email_verified=True,
    )

    db.session.add_all([student_user, staff_user])
    db.session.flush()

    student = StudentProfile(
        user_id=student_user.id,
        student_id="TEST-STUDENT",
        first_name="Test",
        last_name="Student",
    )

    staff = StaffProfile(
        user_id=staff_user.id,
        staff_id="TEST-STAFF",
        first_name="Test",
        last_name="Staff",
    )

    category = SupportCategory(
        name="Academic",
        description="Synthetic test category",
        is_active=True,
    )

    db.session.add_all([student, staff, category])
    db.session.commit()

    return {
        "student_id": student.id,
        "staff_id": staff.id,
        "category_id": category.id,
    }


def make_request(records, **overrides):
    """Create a support request with optional test overrides."""

    values = {
        "student_profile_id": records["student_id"],
        "category_id": records["category_id"],
        "subject": "Test support request",
        "description": "Synthetic support request description.",
    }

    values.update(overrides)

    return SupportRequest(**values)


def assert_integrity_rejected(record):
    """Verify that the database rejects an invalid record."""

    db.session.add(record)

    with pytest.raises(IntegrityError):
        db.session.commit()

    db.session.rollback()


def test_seed_creates_required_categories(app):
    """All configured categories must be inserted."""

    result = seed_support_categories()

    expected_names = {
        category["name"]
        for category in DEFAULT_SUPPORT_CATEGORIES
    }

    actual_names = set(
        db.session.scalars(
            select(SupportCategory.name)
        ).all()
    )

    assert actual_names == expected_names
    assert result["created"] == len(expected_names)
    assert result["skipped"] == 0


def test_seed_is_idempotent(app):
    """Repeated seeding must not create duplicates."""

    seed_support_categories()
    result = seed_support_categories()

    count = db.session.scalar(
        select(func.count()).select_from(SupportCategory)
    )

    assert result["created"] == 0
    assert result["skipped"] == len(
        DEFAULT_SUPPORT_CATEGORIES
    )
    assert count == len(DEFAULT_SUPPORT_CATEGORIES)


def test_seed_preserves_existing_category(app):
    """Seeding must preserve administrator modifications."""

    seed_support_categories()

    category = db.session.scalar(
        select(SupportCategory).where(
            SupportCategory.name == "Academic"
        )
    )

    category.description = "Updated test description"
    category.contact_email = "academic@example.test"
    category.is_active = False

    db.session.commit()

    seed_support_categories()
    db.session.refresh(category)

    assert category.description == "Updated test description"
    assert category.contact_email == "academic@example.test"
    assert category.is_active is False


def test_duplicate_category_rejected(records):
    """Category names must be unique."""

    duplicate = SupportCategory(name="Academic")

    assert_integrity_rejected(duplicate)


def test_valid_support_request(records):
    """A valid request must be stored successfully."""

    request = make_request(records)

    db.session.add(request)
    db.session.commit()

    assert request.id is not None
    assert request.status == "New"
    assert request.is_archived is False
    assert request.assigned_staff_id is None
    assert request.created_at is not None
    assert request.updated_at is not None
    assert request.request_reference.startswith("SR-")


def test_unique_generated_references(records):
    """Different requests must receive different references."""

    first = make_request(records)
    second = make_request(records)

    db.session.add_all([first, second])
    db.session.commit()

    assert first.request_reference != second.request_reference


def test_duplicate_request_reference_rejected(records):
    """The database must reject duplicate case references."""

    first = make_request(records)

    db.session.add(first)
    db.session.commit()

    duplicate = make_request(
        records,
        request_reference=first.request_reference,
    )

    assert_integrity_rejected(duplicate)


@pytest.mark.parametrize("status", CASE_STATUSES)
def test_valid_case_statuses(records, status):
    """Every supported case status must be accepted."""

    request = make_request(
        records,
        status=status,
        closed_at=utc_now() if status == "Closed" else None,
    )

    db.session.add(request)
    db.session.commit()

    assert request.status == status


@pytest.mark.parametrize(
    "status",
    ["Invalid", "Pending", "Deleted"],
)
def test_invalid_case_statuses(records, status):
    """Unsupported statuses must be rejected."""

    request = make_request(records, status=status)

    assert_integrity_rejected(request)


def test_closed_case_requires_timestamp(records):
    """Closed cases must include a closure timestamp."""

    request = make_request(
        records,
        status="Closed",
        closed_at=None,
    )

    assert_integrity_rejected(request)


def test_open_case_rejects_closure_timestamp(records):
    """Open cases must not contain closure timestamps."""

    request = make_request(
        records,
        status="New",
        closed_at=utc_now(),
    )

    assert_integrity_rejected(request)


def test_valid_closed_case_archive(records):
    """A closed case can be archived."""

    request = make_request(
        records,
        status="Closed",
        closed_at=utc_now(),
        is_archived=True,
        archived_at=utc_now(),
    )

    db.session.add(request)
    db.session.commit()

    assert request.is_archived is True
    assert request.archived_at is not None


def test_open_case_cannot_be_archived(records):
    """An unresolved case cannot be archived."""

    request = make_request(
        records,
        status="In Progress",
        is_archived=True,
        archived_at=utc_now(),
    )

    assert_integrity_rejected(request)


def test_archive_requires_timestamp(records):
    """Archived cases must contain an archive timestamp."""

    request = make_request(
        records,
        status="Closed",
        closed_at=utc_now(),
        is_archived=True,
        archived_at=None,
    )

    assert_integrity_rejected(request)


def test_unarchived_case_rejects_archive_timestamp(records):
    """Unarchived cases must not have archive timestamps."""

    request = make_request(
        records,
        is_archived=False,
        archived_at=utc_now(),
    )

    assert_integrity_rejected(request)


@pytest.mark.parametrize(
    "foreign_key",
    [
        "student_profile_id",
        "category_id",
        "assigned_staff_id",
    ],
)
def test_invalid_foreign_keys(records, foreign_key):
    """Requests cannot reference nonexistent records."""

    request = make_request(
        records,
        **{foreign_key: -1},
    )

    assert_integrity_rejected(request)


def test_staff_assignment(records):
    """A request can be assigned to an existing staff member."""

    request = make_request(
        records,
        assigned_staff_id=records["staff_id"],
    )

    db.session.add(request)
    db.session.commit()

    assert request.assigned_staff.id == records["staff_id"]


def test_case_note_relationships(records):
    """Internal notes must reference valid cases and staff."""

    request = make_request(records)

    db.session.add(request)
    db.session.flush()

    note = CaseNote(
        support_request_id=request.id,
        staff_profile_id=records["staff_id"],
        note="Synthetic confidential internal note.",
    )

    db.session.add(note)
    db.session.commit()

    assert note.support_request.id == request.id
    assert note.author.id == records["staff_id"]
    assert note in request.case_notes


@pytest.mark.parametrize(
    "foreign_key",
    ["support_request_id", "staff_profile_id"],
)
def test_invalid_case_note_foreign_keys(records, foreign_key):
    """Notes cannot reference nonexistent cases or staff."""

    request = make_request(records)

    db.session.add(request)
    db.session.flush()

    values = {
        "support_request_id": request.id,
        "staff_profile_id": records["staff_id"],
        "note": "Synthetic internal note.",
    }

    values[foreign_key] = -1

    assert_integrity_rejected(CaseNote(**values))


def test_case_with_notes_cannot_be_deleted(records):
    """Deleting a case must not silently remove its notes."""

    request = make_request(records)

    db.session.add(request)
    db.session.flush()

    note = CaseNote(
        support_request_id=request.id,
        staff_profile_id=records["staff_id"],
        note="Synthetic internal note.",
    )

    db.session.add(note)
    db.session.commit()

    request_id = request.id
    note_id = note.id

    db.session.delete(request)

    with pytest.raises(IntegrityError):
        db.session.commit()

    db.session.rollback()

    assert db.session.get(SupportRequest, request_id) is not None
    assert db.session.get(CaseNote, note_id) is not None
