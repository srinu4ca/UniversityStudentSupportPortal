from security.hardening import start_authenticated_session


from flask import current_app
from datetime import datetime, timedelta, timezone
import time

from models import EmailOTP
from services.email_service import send_otp_email, queue_recovery_email
from services.otp_service import generate_otp, hash_otp, verify_otp_hash
import re

from flask import Blueprint, g, jsonify, request, session
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash, check_password_hash

from extensions import db, limiter
from models import User, StudentProfile
from security.authorization import login_required

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")

GMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9._%+-]+@gmail\.com$",
    re.IGNORECASE
)

LOGIN_OTP_VALIDITY_SECONDS = 300
LOGIN_OTP_RESEND_COOLDOWN_SECONDS = 60
LOGIN_OTP_MAX_RESENDS = 3
LOGIN_OTP_MAX_ATTEMPTS = 5
LOGIN_PENDING_VALIDITY_SECONDS = 900

def is_trusted_login_origin():
    """Validate the browser origin for login OTP resending."""

    trusted_origin = current_app.config.get(
        "STUDENT_FRONTEND_ORIGIN",
        "http://localhost:5173"
    )

    return request.headers.get("Origin") == trusted_origin

@auth_bp.post("/register")
@limiter.limit("3 per hour")
def register_student():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "message": "A valid JSON request body is required."
        }), 400

    student_id = data.get("student_id")
    first_name = data.get("first_name")
    middle_name = data.get("middle_name", "")
    last_name = data.get("last_name")
    email = data.get("email")
    password = data.get("password")

    required_fields = {
        "student_id": student_id,
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
        "password": password
    }

    for field, value in required_fields.items():
        if not isinstance(value, str) or not value.strip():
            return jsonify({
                "message": f"{field} is required."
            }), 400

    if not isinstance(middle_name, str):
        return jsonify({
            "message": "Invalid middle name."
        }), 400

    student_id = student_id.strip()
    first_name = first_name.strip()
    middle_name = middle_name.strip()
    last_name = last_name.strip()
    email = email.strip().lower()

    if (
        len(student_id) > 50
        or len(first_name) > 100
        or len(middle_name) > 100
        or len(last_name) > 100
    ):
        return jsonify({
            "message": "One or more fields exceed the allowed length."
        }), 400

    if len(email) > 255 or not GMAIL_PATTERN.fullmatch(email):
        return jsonify({
            "message": "A valid @gmail.com address is required."
        }), 400

    if (
        len(password) < 12
        or len(password) > 128
        or not re.search(r"[A-Z]", password)
        or not re.search(r"[0-9]", password)
        or not re.search(r"[^A-Za-z0-9]", password)
    ):
        return jsonify({
            "message": (
                "Password must contain 12–128 characters, "
                "one uppercase letter, one number, "
                "and one special character."
            )
        }), 400

    existing_email = db.session.query(User.id).filter(
        func.lower(User.email) == email
    ).first()

    if existing_email:
        return jsonify({
            "message": "Email address is already registered."
        }), 409

    existing_student = db.session.query(StudentProfile.id).filter_by(
        student_id=student_id
    ).first()

    if existing_student:
        return jsonify({
            "message": "Student ID is already registered."
        }), 409

    try:
        new_user = User(
            email=email,
            password_hash=generate_password_hash(
                password,
                method="scrypt"
            ),
            role="student",
            is_active=False,
            is_email_verified=False
        )

        new_student = StudentProfile(
            user=new_user,
            student_id=student_id,
            first_name=first_name,
            middle_name=middle_name or None,
            last_name=last_name
        )

        db.session.add(new_student)
        db.session.flush()

        otp_code = generate_otp()

        otp_record = EmailOTP(
            user_id=new_user.id,
            purpose="registration",
            otp_hash="0" * 64,
            expires_at=(
                datetime.now(timezone.utc).replace(tzinfo=None)
                + timedelta(minutes=5)
            ),
            attempts=0
        )

        db.session.add(otp_record)
        db.session.flush()

        otp_record.otp_hash = hash_otp(
            new_user.id,
            otp_record.id,
            otp_code
        )

        db.session.commit()

    except IntegrityError:
        db.session.rollback()
        return jsonify({
            "message": "Email or Student ID is already registered."
        }), 409

    except Exception:
        db.session.rollback()
        raise
    try:
        send_otp_email(email, otp_code)

    except Exception:
        current_app.logger.error(
            "OTP email delivery failed for registration"
        )

        return jsonify({
            "status": "delivery_failed",
            "message": (
                "Registration was saved, but the verification email "
                "could not be delivered. Please try resending the OTP."
            )
        }), 503
    return jsonify({
        "status": "pending_verification",
        "message": (
            "Registration successful. "
            "A verification code has been sent to your email."
        )
    }), 201

@auth_bp.post("/verify-otp")
@limiter.limit("10 per minute")
def verify_email_otp():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "message": "A valid JSON request is required."
        }), 400

    email = str(data.get("email") or "").strip().lower()
    otp_code = str(data.get("otp") or "").strip()

    if not email or not re.fullmatch(r"[0-9]{6}", otp_code):
        return jsonify({
            "message": "Email and a six-digit OTP are required."
        }), 400

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    try:
        user = User.query.filter_by(
            email=email,
            role="student"
        ).first()

        if user is None:
            return jsonify({
                "message": "Invalid or expired verification code."
            }), 400

        if user.is_email_verified:
            return jsonify({
                "message": "This email is already verified."
            }), 409

        otp_record = (
            EmailOTP.query
            .filter(
                EmailOTP.user_id == user.id,
                EmailOTP.purpose == "registration",
                EmailOTP.consumed_at.is_(None)
            )
            .order_by(EmailOTP.created_at.desc(), EmailOTP.id.desc())
            .first()
        )

        if otp_record is None or otp_record.expires_at <= now:
            return jsonify({
                "message": "Invalid or expired verification code."
            }), 400

        if otp_record.attempts >= 5:
            return jsonify({
                "message": "Maximum verification attempts reached."
            }), 429

        is_valid = verify_otp_hash(
            user.id,
            otp_record.id,
            otp_code,
            otp_record.otp_hash
        )

        if not is_valid:
            # Conditional update prevents attempts from exceeding 5
            # when requests arrive concurrently.
            result = db.session.execute(
                update(EmailOTP)
                .where(
                    EmailOTP.id == otp_record.id,
                    EmailOTP.consumed_at.is_(None),
                    EmailOTP.expires_at > now,
                    EmailOTP.attempts < 5
                )
                .values(attempts=EmailOTP.attempts + 1)
            )
            db.session.commit()

            if result.rowcount == 0:
                return jsonify({
                    "message": "Verification code is no longer valid."
                }), 400

            return jsonify({
                "message": "Invalid verification code."
            }), 400

        # Atomically consume the code so it cannot be reused.
        result = db.session.execute(
            update(EmailOTP)
            .where(
                EmailOTP.id == otp_record.id,
                EmailOTP.consumed_at.is_(None),
                EmailOTP.expires_at > now,
                EmailOTP.attempts < 5
            )
            .values(consumed_at=now)
        )

        if result.rowcount != 1:
            db.session.rollback()
            return jsonify({
                "message": "Verification code is no longer valid."
            }), 400

        user.is_email_verified = True
        user.is_active = True

        db.session.commit()

        return jsonify({
            "status": "success",
            "message": "Email verified successfully. Your account is now active."
        }), 200

    except Exception:
        db.session.rollback()
        current_app.logger.error("OTP verification failed")

        return jsonify({
            "message": "Verification failed. Please try again."
        }), 500


@auth_bp.post("/resend-otp")
@limiter.limit("5 per hour")
def resend_email_otp():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "message": "A valid JSON request is required."
        }), 400

    email = data.get("email")

    if not isinstance(email, str):
        return jsonify({
            "message": "A valid email address is required."
        }), 400

    email = email.strip().lower()

    if not GMAIL_PATTERN.fullmatch(email):
        return jsonify({
            "message": "A valid Gmail address is required."
        }), 400

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    try:
        user = User.query.filter_by(
            email=email,
            role="student"
        ).first()

        if user is None:
            return jsonify({
                "message": "No pending verification account found."
            }), 404

        if user.is_email_verified:
            return jsonify({
                "message": "This account is already verified."
            }), 409

        latest_otp = (
            EmailOTP.query
            .filter_by(user_id=user.id, purpose="registration")
            .order_by(
                EmailOTP.created_at.desc(),
                EmailOTP.id.desc()
            )
            .first()
        )

        # Prevent resending within 60 seconds.
        if latest_otp is not None:
            seconds_elapsed = (
                now - latest_otp.created_at
            ).total_seconds()

            if seconds_elapsed < 60:
                return jsonify({
                    "message": (
                        "Please wait before requesting another OTP."
                    ),
                    "retry_after": max(
                        1, int(60 - seconds_elapsed + 0.999)
                    )
                }), 429

        # Generate a fresh OTP.
        otp_code = generate_otp()

        new_otp = EmailOTP(
            user_id=user.id,
            purpose="registration",
            otp_hash="0" * 64,
            expires_at=now + timedelta(minutes=5),
            attempts=0,
            created_at=now
        )

        # Invalidate any previous unused OTPs.
        db.session.execute(
            update(EmailOTP)
            .where(
                EmailOTP.user_id == user.id,
                EmailOTP.purpose == "registration",
                EmailOTP.consumed_at.is_(None)
            )
            .values(consumed_at=now)
        )

        db.session.add(new_otp)
        db.session.flush()

        new_otp.otp_hash = hash_otp(
            user.id,
            new_otp.id,
            otp_code
        )

        db.session.commit()

        # Email the new OTP.
        try:
            send_otp_email(email, otp_code)

        except Exception:
            current_app.logger.error(
                "Failed to deliver resent OTP"
            )

            return jsonify({
                "message": (
                    "Unable to send the verification email. "
                    "Please try again later."
                )
            }), 503

        return jsonify({
            "status": "success",
            "message": (
                "A new verification code has been sent "
                "to your email."
            )
        }), 200

    except Exception:
        db.session.rollback()
        current_app.logger.error("Resend OTP failed")

        return jsonify({
            "message": "Unable to process OTP resend request."
        }), 500



@auth_bp.post("/login")
@limiter.limit("5 per minute")
def login_student():
    """Validate credentials and establish pending OTP authentication."""

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "message": "A valid JSON request is required."
        }), 400

    email = data.get("email")
    password = data.get("password")

    if not isinstance(email, str) or not isinstance(password, str):
        return jsonify({
            "message": "Email and password are required."
        }), 400

    email = email.strip().lower()

    if (
        not email
        or not password
        or len(email) > 255
        or len(password) > 128
    ):
        return jsonify({
            "message": "Invalid email or password."
        }), 401

    session.clear()

    try:
        user = User.query.filter_by(
            email=email
        ).first()

        if user is None or user.role not in {"student", "staff", "admin"} or not check_password_hash(
            user.password_hash, password
        ):
            from services.audit import record
            record("login_failed", "authentication", outcome="denied")
            db.session.commit()
            return jsonify({
                "message": "Invalid email or password."
            }), 401

        if not user.is_active or (not user.is_email_verified and user.role not in {"staff", "admin"}):
            from services.audit import record
            record("login_denied", "authentication", outcome="denied")
            db.session.commit()
            return jsonify({
                "message": "Please complete email verification."
            }), 403

        now = datetime.now(timezone.utc).replace(tzinfo=None)

        latest_login_otp = (
            EmailOTP.query
            .filter(
                EmailOTP.user_id == user.id,
                EmailOTP.purpose == "login"
            )
            .order_by(
                EmailOTP.created_at.desc(),
                EmailOTP.id.desc()
            )
            .first()
        )

        if latest_login_otp is not None:

            last_issued = (
                latest_login_otp.last_sent_at
                or latest_login_otp.created_at
            )

            seconds_elapsed = (
                now - last_issued
            ).total_seconds()

            if seconds_elapsed < LOGIN_OTP_RESEND_COOLDOWN_SECONDS:

                retry_after = max(
                    1,
                    int(
                        LOGIN_OTP_RESEND_COOLDOWN_SECONDS
                        - seconds_elapsed + 0.999
                    )
                )

                return jsonify({
                    "message": (
                        "Please wait before requesting another login OTP."
                    ),
                    "retry_after": retry_after
                }), 429

        otp_code = generate_otp()

        pending_deadline = (
            int(now.replace(tzinfo=timezone.utc).timestamp())
            + LOGIN_PENDING_VALIDITY_SECONDS
        )

        new_otp = EmailOTP(
            user_id=user.id,
            purpose="login",
            otp_hash="0" * 64,
            expires_at=now + timedelta(
                seconds=LOGIN_OTP_VALIDITY_SECONDS
            ),
            attempts=0,
            resend_count=0,
            last_sent_at=now,
            created_at=now
        )

        # Invalidate previous login challenges only.
        db.session.execute(
            update(EmailOTP)
            .where(
                EmailOTP.user_id == user.id,
                EmailOTP.purpose == "login",
                EmailOTP.consumed_at.is_(None)
            )
            .values(consumed_at=now)
        )

        db.session.add(new_otp)
        db.session.flush()

        new_otp.otp_hash = hash_otp(
            user.id,
            new_otp.id,
            otp_code
        )

        user_id = user.id
        login_role = user.role
        auth_version = user.auth_version
        user_email = user.email
        otp_id = new_otp.id

        db.session.commit()

        try:
            send_otp_email(user_email, otp_code)

        except Exception:
            current_app.logger.error(
                "Login OTP email delivery failed"
            )

            return jsonify({
                "message": (
                    "Unable to deliver the login verification code. "
                    "Please try again later."
                )
            }), 503

        # Store pending authentication only.
        session.clear()
        session["pending_login_role"] = login_role
        session["pending_auth_version"] = auth_version
        session["pending_login_user_id"] = user_id
        session["pending_login_otp_id"] = otp_id
        session["pending_login_expires"] = pending_deadline
        session.permanent = True

        return jsonify({
            "status": "otp_required",
            "message": (
                "A login verification code has been sent to your email."
            ),
            "expires_in": LOGIN_OTP_VALIDITY_SECONDS,
            "retry_after": LOGIN_OTP_RESEND_COOLDOWN_SECONDS,
            "resends_remaining": LOGIN_OTP_MAX_RESENDS,
            "pending_expires_in": max(
                0, pending_deadline - int(time.time())
            )
        }), 200

    except Exception:
        db.session.rollback()

        current_app.logger.error("Student login failed")

        return jsonify({
            "message": "Unable to log in. Please try again."
        }), 500


def get_pending_login_challenge():
    """
    Validate the pending session, account and login challenge.

    Returns:
        (user, otp_record, deadline, error_response)
    """

    if session.get("user_id") is not None:
        return None, None, None, (
            jsonify({
                "message": "You are already logged in."
            }), 409
        )

    pending_user_id = session.get("pending_login_user_id")
    pending_otp_id = session.get("pending_login_otp_id")
    pending_expires = session.get("pending_login_expires")

    values = (
        pending_user_id,
        pending_otp_id,
        pending_expires
    )

    if not all(
        isinstance(value, int)
        and not isinstance(value, bool)
        and value > 0
        for value in values
    ):
        session.clear()

        return None, None, None, (
            jsonify({
                "message": (
                    "Your login session has expired. "
                    "Please log in again."
                )
            }), 401
        )

    user = db.session.get(User, pending_user_id)

    if (
        user is None
        or user.role not in {"student", "staff", "admin"}
        or user.role != session.get("pending_login_role")
        or user.auth_version != session.get("pending_auth_version", 0)
        or not user.is_active
        or (not user.is_email_verified and user.role not in {"staff", "admin"})
    ):
        session.clear()

        return None, None, None, (
            jsonify({
                "message": "Your account cannot complete login."
            }), 403
        )

    otp_record = EmailOTP.query.filter_by(
        id=pending_otp_id,
        user_id=pending_user_id,
        purpose="login"
    ).first()

    if otp_record is None or otp_record.consumed_at is not None:
        session.clear()

        return None, None, None, (
            jsonify({
                "message": (
                    "This login challenge is no longer valid. "
                    "Please log in again."
                )
            }), 401
        )

    # The database creation time independently bounds the session.
    database_deadline = (
        otp_record.created_at
        + timedelta(seconds=LOGIN_PENDING_VALIDITY_SECONDS)
    )

    session_deadline = datetime.fromtimestamp(
        pending_expires,
        tz=timezone.utc
    ).replace(tzinfo=None)

    deadline = min(database_deadline, session_deadline)

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    if now >= deadline:
        session.clear()

        return None, None, None, (
            jsonify({
                "message": (
                    "Your login session has expired. "
                    "Please log in again."
                )
            }), 401
        )

    if otp_record.attempts >= LOGIN_OTP_MAX_ATTEMPTS:
        session.clear()

        return None, None, None, (
            jsonify({
                "message": (
                    "Too many incorrect attempts. "
                    "Please log in again."
                ),
                "attempts_remaining": 0
            }), 429
        )

    return user, otp_record, deadline, None



@auth_bp.post("/verify-login-otp")
@limiter.limit("10 per minute")
def verify_login_otp():
    """Verify and atomically consume the current login OTP."""

    if session.get("user_id") is not None:
        return jsonify({
            "message": "You are already logged in."
        }), 409

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "message": "A valid JSON request is required."
        }), 400

    otp_code = data.get("otp")

    if (
        not isinstance(otp_code, str)
        or not re.fullmatch(r"[0-9]{6}", otp_code)
    ):
        return jsonify({
            "message": "Enter a valid six-digit verification code."
        }), 400

    try:
        user, otp_record, deadline, error = (
            get_pending_login_challenge()
        )

        if error is not None:
            return error

        now = datetime.now(timezone.utc).replace(tzinfo=None)

        if now >= deadline:
            session.clear()

            return jsonify({
                "message": (
                    "Your login session has expired. "
                    "Please log in again."
                )
            }), 401

        if now >= otp_record.expires_at:

            # Preserve the pending session so a replacement
            # OTP can still be requested.
            return jsonify({
                "message": (
                    "This verification code has expired. "
                    "Please request a new OTP."
                ),
                "code": "otp_expired"
            }), 400

        current_hash = otp_record.otp_hash
        current_attempts = otp_record.attempts
        current_resends = otp_record.resend_count

        is_correct = verify_otp_hash(
            user.id,
            otp_record.id,
            otp_code,
            current_hash
        )

        now = datetime.now(timezone.utc).replace(tzinfo=None)

        if now >= deadline:
            session.clear()

            return jsonify({
                "message": "Your login session has expired."
            }), 401

        # Compare the current database state with the state
        # used to verify the OTP. A concurrent resend or
        # verification must not bypass these conditions.
        statement = update(EmailOTP).where(
            EmailOTP.id == otp_record.id,
            EmailOTP.user_id == user.id,
            EmailOTP.purpose == "login",
            EmailOTP.consumed_at.is_(None),
            EmailOTP.otp_hash == current_hash,
            EmailOTP.resend_count == current_resends,
            EmailOTP.attempts == current_attempts,
            EmailOTP.attempts < LOGIN_OTP_MAX_ATTEMPTS,
            EmailOTP.expires_at > now
        )

        if not is_correct:

            next_attempts = current_attempts + 1

            values = {
                "attempts": next_attempts
            }

            if next_attempts >= LOGIN_OTP_MAX_ATTEMPTS:
                values["consumed_at"] = now

            result = db.session.execute(
                statement.values(**values)
            )

            if result.rowcount != 1:
                db.session.rollback()

                return jsonify({
                    "message": (
                        "The verification state has changed. "
                        "Please try again."
                    )
                }), 409

            from services.audit import record
            record("otp_failed", "authentication", actor=user, outcome="denied")
            db.session.commit()

            remaining = (
                LOGIN_OTP_MAX_ATTEMPTS - next_attempts
            )

            if remaining == 0:
                session.clear()

            return jsonify({
                "message": (
                    "Incorrect verification code."
                    if remaining > 0
                    else "Attempt limit reached. Please log in again."
                ),
                "attempts_remaining": remaining
            }), 400

        result = db.session.execute(
            statement.values(consumed_at=now)
        )

        if result.rowcount != 1:
            db.session.rollback()

            return jsonify({
                "message": (
                    "The verification state has changed. "
                    "Please try again."
                )
            }), 409

        auth_version = user.auth_version
        user.is_email_verified = True
        from services.audit import record
        record("login_success", "user", user.id, actor=user)
        user_data = {
            "id": user.id,
            "email": user.email,
            "role": user.role
        }

        db.session.commit()

        # Authentication is granted only after successful
        # atomic OTP consumption.
        start_authenticated_session(user_data["id"])
        session["auth_version"] = auth_version

        return jsonify({
            "status": "success",
            "message": "Login successful.",
            "user": user_data
        }), 200

    except Exception:
        db.session.rollback()

        current_app.logger.error(
            "Login OTP verification failed"
        )

        return jsonify({
            "message": "Unable to verify your code. Please try again."
        }), 500



@auth_bp.post("/resend-login-otp")
@limiter.limit("5 per hour")
def resend_login_otp():
    """Issue a replacement OTP for a valid pending login."""

    if not is_trusted_login_origin():
        return jsonify({
            "message": "Request origin is not permitted."
        }), 403

    try:
        user, otp_record, deadline, error = (
            get_pending_login_challenge()
        )

        if error is not None:
            return error

        now = datetime.now(timezone.utc).replace(tzinfo=None)

        if now >= deadline:
            session.clear()

            return jsonify({
                "message": (
                    "Your login session has expired. "
                    "Please log in again."
                )
            }), 401

        if otp_record.resend_count >= LOGIN_OTP_MAX_RESENDS:
            return jsonify({
                "message": (
                    "Maximum OTP resends reached. "
                    "Use your latest valid code or log in again."
                ),
                "resends_remaining": 0
            }), 429

        last_issued = (
            otp_record.last_sent_at
            or otp_record.created_at
        )

        elapsed = (now - last_issued).total_seconds()

        if elapsed < LOGIN_OTP_RESEND_COOLDOWN_SECONDS:

            retry_after = max(
                1,
                int(
                    LOGIN_OTP_RESEND_COOLDOWN_SECONDS
                    - elapsed + 0.999
                )
            )

            return jsonify({
                "message": (
                    "Please wait before requesting another OTP."
                ),
                "retry_after": retry_after,
                "resends_remaining": (
                    LOGIN_OTP_MAX_RESENDS
                    - otp_record.resend_count
                )
            }), 429

        current_hash = otp_record.otp_hash
        current_resends = otp_record.resend_count
        current_attempts = otp_record.attempts

        # Ensure the replacement differs from the current OTP.
        new_code = generate_otp()

        while verify_otp_hash(
            user.id,
            otp_record.id,
            new_code,
            current_hash
        ):
            new_code = generate_otp()

        new_hash = hash_otp(
            user.id,
            otp_record.id,
            new_code
        )

        new_expiry = min(
            now + timedelta(
                seconds=LOGIN_OTP_VALIDITY_SECONDS
            ),
            deadline
        )

        next_resends = current_resends + 1

        user_email = user.email

        # Rotate the OTP atomically. Do not reset attempts,
        # created_at or the pending authentication deadline.
        result = db.session.execute(
            update(EmailOTP)
            .where(
                EmailOTP.id == otp_record.id,
                EmailOTP.user_id == user.id,
                EmailOTP.purpose == "login",
                EmailOTP.consumed_at.is_(None),
                EmailOTP.otp_hash == current_hash,
                EmailOTP.attempts == current_attempts,
                EmailOTP.attempts < LOGIN_OTP_MAX_ATTEMPTS,
                EmailOTP.resend_count == current_resends,
                EmailOTP.resend_count < LOGIN_OTP_MAX_RESENDS,
                func.coalesce(
                    EmailOTP.last_sent_at,
                    EmailOTP.created_at
                ) <= now - timedelta(
                    seconds=LOGIN_OTP_RESEND_COOLDOWN_SECONDS
                )
            )
            .values(
                otp_hash=new_hash,
                expires_at=new_expiry,
                resend_count=next_resends,
                last_sent_at=now
            )
        )

        if result.rowcount != 1:
            db.session.rollback()

            return jsonify({
                "message": (
                    "The login verification state has changed. "
                    "Please try again."
                )
            }), 409

        db.session.commit()

        remaining_resends = (
            LOGIN_OTP_MAX_RESENDS - next_resends
        )

        try:
            send_otp_email(user_email, new_code)

        except Exception:

            current_app.logger.error(
                "Replacement login OTP email delivery failed"
            )

            # Do not restore the old OTP or reset security
            # counters after an email delivery failure.
            return jsonify({
                "message": (
                    "Unable to deliver the replacement code. "
                    "Please wait before trying again."
                ),
                "retry_after": LOGIN_OTP_RESEND_COOLDOWN_SECONDS,
                "resends_remaining": remaining_resends
            }), 503

        response_time = datetime.now(
            timezone.utc
        ).replace(tzinfo=None)

        return jsonify({
            "status": "success",
            "message": (
                "A new login verification code has been sent "
                "to your email."
            ),
            "expires_in": max(
                0,
                int((new_expiry - response_time).total_seconds())
            ),
            "retry_after": LOGIN_OTP_RESEND_COOLDOWN_SECONDS,
            "resends_remaining": remaining_resends,
            "attempts_remaining": (
                LOGIN_OTP_MAX_ATTEMPTS - current_attempts
            ),
            "pending_expires_in": max(
                0,
                int((deadline - response_time).total_seconds())
            )
        }), 200

    except Exception:
        db.session.rollback()

        current_app.logger.error(
            "Login OTP resend failed"
        )

        return jsonify({
            "message": "Unable to resend your verification code."
        }), 500



@auth_bp.get("/session")
@login_required
def check_authenticated_session():
    """
    Return the current authenticated user's identity and role.

    Supports Student, Staff and Admin accounts.
    """

    user = g.current_user

    return jsonify({
        "authenticated": True,
        "user": {
            "id": user.id,
            "email": user.email,
            "role": user.role
        }
    }), 200


@auth_bp.post("/logout")
def logout_student():
    from services.audit import record
    uid = session.get("user_id")
    user = db.session.get(User, uid) if isinstance(uid, int) else None
    session.clear()
    if user:
        try:
            record("logout", "user", user.id, actor=user)
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.error("Logout audit failed")

    return jsonify({
        "status": "success",
        "message": "Logged out successfully."
    }), 200


RESET_PURPOSE = "password_reset"
RESET_RESPONSE = "If recovery is available for that email, a code will be sent."
RESET_INVALID = "The password reset code or session is invalid or expired."
RESET_MAX_ATTEMPTS = 5


def reset_payload():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def reset_account(*, email=None, user_id=None):
    """Serialise reset actions for one account across browser sessions."""
    statement = select(User).with_hint(User, "WITH (UPDLOCK, HOLDLOCK)", dialect_name="mssql")
    statement = statement.where(User.email == email) if email is not None else statement.where(User.id == user_id)
    user = db.session.scalars(statement).first()
    if (
        user is None or not user.is_active
        or user.role not in {"student", "staff", "admin"}
        or (user.role == "student" and not user.is_email_verified)
    ):
        return None
    return user


def latest_reset_otp(user_id):
    return (
        EmailOTP.query.filter_by(user_id=user_id, purpose=RESET_PURPOSE)
        .order_by(EmailOTP.created_at.desc(), EmailOTP.id.desc())
        .first()
    )


def reset_email(data):
    email = data.get("email")
    if isinstance(email, str) and len(email) <= 255:
        return email.strip().lower()
    return ""


@auth_bp.post("/password-reset/request")
@limiter.limit("8 per hour")
def request_password_reset():
    email = reset_email(reset_payload())
    if not email:
        return jsonify(message="Enter your email address."), 400
    session.pop("password_reset", None)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    delivery = None

    try:
        user = reset_account(email=email)
        if user is not None:
            latest = latest_reset_otp(user.id)
            issued = EmailOTP.query.filter(
                EmailOTP.user_id == user.id,
                EmailOTP.purpose == RESET_PURPOSE,
                EmailOTP.created_at > now - timedelta(hours=1),
            ).count()
            if issued < 4 and (latest is None or now >= latest.created_at + timedelta(seconds=60)):
                db.session.execute(
                    update(EmailOTP).where(
                        EmailOTP.user_id == user.id,
                        EmailOTP.purpose == RESET_PURPOSE,
                        EmailOTP.consumed_at.is_(None),
                    ).values(consumed_at=now)
                )
                code = generate_otp()
                otp = EmailOTP(
                    user_id=user.id, purpose=RESET_PURPOSE, otp_hash="",
                    created_at=now, expires_at=now + timedelta(minutes=5),
                )
                db.session.add(otp)
                db.session.flush()
                otp.otp_hash = hash_otp(user.id, otp.id, code)
                delivery = (user.email, code)
        db.session.commit()
    except Exception:
        db.session.rollback()
        delivery = None
        current_app.logger.error("Password reset request could not be recorded")

    # SMTP runs outside the HTTP request so mail delivery does not affect its response.
    if delivery is not None:
        queue_recovery_email(*delivery)
    return jsonify(message=RESET_RESPONSE), 202


@auth_bp.post("/password-reset/verify")
@limiter.limit("15 per hour")
def verify_password_reset():
    data = reset_payload()
    email, code = reset_email(data), data.get("code")
    if not email or not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
        return jsonify(message="Enter your email and six-digit code."), 400
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    try:
        user = reset_account(email=email)
        otp = latest_reset_otp(user.id) if user is not None else None
        if otp is None or otp.consumed_at is not None or otp.expires_at <= now or otp.attempts >= RESET_MAX_ATTEMPTS:
            db.session.rollback()
            return jsonify(message=RESET_INVALID), 400
        if not verify_otp_hash(user.id, otp.id, code, otp.otp_hash):
            otp.attempts += 1
            if otp.attempts >= RESET_MAX_ATTEMPTS:
                otp.consumed_at = now
            db.session.commit()
            return jsonify(message=RESET_INVALID), 400

        otp.consumed_at = now
        proof = {"user": user.id, "otp": otp.id, "version": user.auth_version, "expires": int(time.time()) + 300}
        db.session.commit()
        session["password_reset"] = proof
        return jsonify(message="Code verified. Choose a new password."), 200
    except Exception:
        db.session.rollback()
        current_app.logger.error("Password reset verification failed")
        return jsonify(message="Unable to verify the code. Please try again."), 503


@auth_bp.post("/password-reset/complete")
@limiter.limit("10 per hour")
def complete_password_reset():
    password = reset_payload().get("password")
    if (
        not isinstance(password, str) or not 12 <= len(password) <= 128
        or not re.search(r"[A-Z]", password)
        or not re.search(r"[0-9]", password)
        or not re.search(r"[^A-Za-z0-9]", password)
    ):
        return jsonify(message="Use 12–128 characters, including an uppercase letter, a number and a special character."), 400

    proof = session.get("password_reset")
    if not isinstance(proof, dict) or proof.get("expires", 0) <= int(time.time()):
        session.pop("password_reset", None)
        return jsonify(message=RESET_INVALID), 400

    try:
        user = reset_account(user_id=proof["user"])
        otp = latest_reset_otp(user.id) if user is not None else None
        if (
            otp is None or otp.id != proof["otp"] or otp.consumed_at is None
            or user.auth_version != proof["version"]
        ):
            db.session.rollback()
            session.pop("password_reset", None)
            return jsonify(message=RESET_INVALID), 400

        from services.audit import record
        user.password_hash = generate_password_hash(password, method="scrypt")
        user.auth_version += 1
        record("password_reset_completed", "user", user.id, actor=user)
        email = user.email
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.error("Password reset could not be completed")
        return jsonify(message="Unable to reset the password. Please try again."), 503

    session.clear()
    queue_recovery_email(email)
    return jsonify(message="Password updated. Sign in with your new password."), 200
