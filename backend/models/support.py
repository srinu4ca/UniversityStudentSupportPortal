
"""
Database models for university support services and case management.

These models define support categories, student support requests,
staff assignments and confidential internal case notes.
"""

from uuid import uuid4

from extensions import db
from services.encryption import encrypt_text, decrypt_text
from .user import utc_now


CASE_STATUSES = (
    "New",
    "In Progress",
    "Awaiting Student",
    "Closed",
)


def generate_request_reference():
    """Generate a unique, non-sequential public case reference."""
    return f"SR-{uuid4().hex.upper()}"


class SupportCategory(db.Model):
    """Available university support services."""

    __tablename__ = "support_categories"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    name = db.Column(
        db.Unicode(100),
        unique=True,
        nullable=False
    )

    description = db.Column(
        db.Unicode(500),
        nullable=True
    )

    contact_email = db.Column(
        db.String(255),
        nullable=True
    )

    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=True,
        server_default=db.text("1")
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utc_now
    )

    support_requests = db.relationship(
        "SupportRequest",
        back_populates="category",
        passive_deletes="all"
    )


class SupportRequest(db.Model):
    """A support case submitted by a registered student."""

    __tablename__ = "support_requests"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    request_reference = db.Column(
        db.String(50),
        unique=True,
        nullable=False,
        default=generate_request_reference
    )

    student_profile_id = db.Column(
        db.Integer,
        db.ForeignKey("student_profiles.id"),
        nullable=False,
        index=True
    )

    category_id = db.Column(
        db.Integer,
        db.ForeignKey("support_categories.id"),
        nullable=False,
        index=True
    )

    assigned_staff_id = db.Column(
        db.Integer,
        db.ForeignKey("staff_profiles.id"),
        nullable=True,
        index=True
    )

    subject = db.Column(
        db.Unicode(200),
        nullable=False
    )

    _description_ciphertext = db.deferred(db.Column(
        "description", db.UnicodeText, nullable=False
    ))

    @property
    def description(self):
        return decrypt_text(self._description_ciphertext, "support_requests.description")

    @description.setter
    def description(self, value):
        self._description_ciphertext = encrypt_text(value, "support_requests.description")

    status = db.Column(
        db.String(30),
        nullable=False,
        default="New",
        server_default="New",
        index=True
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utc_now
    )

    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now
    )

    closed_at = db.Column(
        db.DateTime,
        nullable=True
    )

    archived_at = db.Column(
        db.DateTime,
        nullable=True
    )

    is_archived = db.Column(
        db.Boolean,
        nullable=False,
        default=False,
        server_default=db.text("0")
    )

    # Database-level integrity constraints.
    __table_args__ = (
        db.CheckConstraint(
            "status IN ('New', 'In Progress', "
            "'Awaiting Student', 'Closed')",
            name="ck_support_requests_status"
        ),

        db.CheckConstraint(
            "(status = 'Closed' AND closed_at IS NOT NULL) "
            "OR "
            "(status <> 'Closed' AND closed_at IS NULL)",
            name="ck_support_requests_closed_at"
        ),

        db.CheckConstraint(
            "(is_archived = 0 AND archived_at IS NULL) "
            "OR "
            "(is_archived = 1 AND archived_at IS NOT NULL "
            "AND status = 'Closed')",
            name="ck_support_requests_archive"
        ),

        db.Index(
            "ix_support_requests_student_archive",
            "student_profile_id",
            "is_archived"
        ),

        db.Index(
            "ix_support_requests_staff_status",
            "assigned_staff_id",
            "status"
        ),
    )

    student = db.relationship(
        "StudentProfile",
        foreign_keys=[student_profile_id]
    )

    category = db.relationship(
        "SupportCategory",
        back_populates="support_requests"
    )

    assigned_staff = db.relationship(
        "StaffProfile",
        foreign_keys=[assigned_staff_id]
    )

    case_notes = db.relationship(
        "CaseNote",
        back_populates="support_request",
        passive_deletes="all"
    )


class CaseNote(db.Model):
    """
    Confidential internal notes created by authorised staff.

    These notes must never be included in student-facing
    API responses.
    """

    __tablename__ = "case_notes"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    support_request_id = db.Column(
        db.Integer,
        db.ForeignKey("support_requests.id"),
        nullable=False,
        index=True
    )

    staff_profile_id = db.Column(
        db.Integer,
        db.ForeignKey("staff_profiles.id"),
        nullable=False,
        index=True
    )

    _note_ciphertext = db.deferred(db.Column(
        "note", db.UnicodeText, nullable=False
    ))

    @property
    def note(self):
        return decrypt_text(self._note_ciphertext, "case_notes.note")

    @note.setter
    def note(self, value):
        self._note_ciphertext = encrypt_text(value, "case_notes.note")

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utc_now
    )

    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now
    )

    support_request = db.relationship(
        "SupportRequest",
        back_populates="case_notes"
    )

    author = db.relationship(
        "StaffProfile",
        foreign_keys=[staff_profile_id]
    )
