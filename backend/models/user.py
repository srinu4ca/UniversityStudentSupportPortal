
from datetime import datetime, timezone

from extensions import db


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)

    email = db.Column(
        db.String(255),
        unique=True,
        nullable=False
    )

    password_hash = db.Column(
        db.String(255),
        nullable=False
    )

    auth_version = db.Column(db.Integer, nullable=False, default=0, server_default=db.text("0"))

    role = db.Column(
        db.String(20),
        nullable=False,
        default="student"
    )

    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    is_email_verified = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utc_now
    )

    __table_args__ = (
        db.CheckConstraint(
            "role IN ('student', 'staff', 'admin')",
            name="ck_users_role"
        ),
    )

    student_profile = db.relationship(
        "StudentProfile",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan"
    )

    staff_profile = db.relationship(
        "StaffProfile",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan"
    )


class StudentProfile(db.Model):
    __tablename__ = "student_profiles"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        unique=True,
        nullable=False
    )

    student_id = db.Column(
        db.String(50),
        unique=True,
        nullable=False
    )

    first_name = db.Column(db.String(100), nullable=False)
    middle_name = db.Column(db.String(100), nullable=True)
    last_name = db.Column(db.String(100), nullable=False)

    course = db.Column(db.String(150), nullable=True)
    semester = db.Column(db.String(50), nullable=True)

    user = db.relationship(
        "User",
        back_populates="student_profile"
    )


class StaffProfile(db.Model):
    __tablename__ = "staff_profiles"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        unique=True,
        nullable=False
    )

    staff_id = db.Column(
        db.String(50),
        unique=True,
        nullable=False
    )

    first_name = db.Column(db.String(100), nullable=False)
    last_name = db.Column(db.String(100), nullable=False)

    department_id = db.Column(db.Integer, db.ForeignKey("support_categories.id", name="fk_staff_department"), nullable=False, index=True)
    department_category = db.relationship("SupportCategory")

    @property
    def department(self):
        return self.department_category.name if self.department_category else None

    user = db.relationship(
        "User",
        back_populates="staff_profile"
    )
    
class EmailOTP(db.Model):
    __tablename__ = "email_otps"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    otp_hash = db.Column(
        db.String(64),
        nullable=False
    )

    purpose = db.Column(
        db.String(20),
        nullable=False,
        default="registration",
        server_default="registration"
    )

    expires_at = db.Column(
        db.DateTime,
        nullable=False
    )

    attempts = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    # Number of replacement login OTPs issued for this challenge.
    resend_count = db.Column(
        db.Integer,
        nullable=False,
        default=0,
        server_default=db.text("0")
    )

    # Most recent OTP issuance time used for resend cooldown.
    last_sent_at = db.Column(
        db.DateTime,
        nullable=True
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utc_now
    )

    consumed_at = db.Column(
        db.DateTime,
        nullable=True
    )

    user = db.relationship(
        "User",
        backref=db.backref(
            "email_otps",
            lazy=True
        )
    )

    __table_args__ = (
        db.CheckConstraint(
            "attempts >= 0 AND attempts <= 5",
            name="ck_email_otps_attempts"
        ),

        db.CheckConstraint(
            "purpose IN ('registration', 'login', 'password_reset')",
            name="ck_email_otps_purpose"
        ),

        db.CheckConstraint(
            "resend_count >= 0 AND resend_count <= 3",
            name="ck_email_otps_resend_count"
        ),
    )

