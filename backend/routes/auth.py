
from functools import wraps
from flask import current_app
from datetime import datetime, timedelta, timezone
import time

from models import EmailOTP
from services.email_service import send_otp_email
from services.otp_service import generate_otp, hash_otp, verify_otp_hash
import re

from flask import Blueprint, jsonify, request, session
from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash, check_password_hash

from extensions import db, limiter
from models import User, StudentProfile

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")

GMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9._%+-]+@gmail\.com$",
    re.IGNORECASE
)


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
        current_app.logger.exception(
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
        current_app.logger.exception("OTP verification failed")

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
            current_app.logger.exception(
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
        current_app.logger.exception("Resend OTP failed")

        return jsonify({
            "message": "Unable to process OTP resend request."
        }), 500


@auth_bp.post("/login")
@limiter.limit("5 per minute")
def login_student():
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

    if not email or not password or len(email) > 255 or len(password) > 128:
        return jsonify({
            "message": "Invalid email or password."
        }), 401

    # A new login attempt must not retain any authenticated session.
    session.clear()

    try:
        user = User.query.filter_by(
            email=email,
            role="student"
        ).first()

        if user is None or not check_password_hash(
            user.password_hash, password
        ):
            return jsonify({
                "message": "Invalid email or password."
            }), 401

        if not user.is_active or not user.is_email_verified:
            return jsonify({
                "message": "Please complete email verification."
            }), 403

        now = datetime.now(timezone.utc).replace(tzinfo=None)

        # Prevent rapid repeated OTP generation for this account.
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
            seconds_elapsed = (
                now - latest_login_otp.created_at
            ).total_seconds()

            if seconds_elapsed < 60:
                return jsonify({
                    "message": "Please wait before requesting another login OTP.",
                    "retry_after": max(
                        1,
                        int(60 - seconds_elapsed + 0.999)
                    )
                }), 429

        otp_code = generate_otp()

        new_otp = EmailOTP(
            user_id=user.id,
            purpose="login",
            otp_hash="0" * 64,
            expires_at=now + timedelta(minutes=5),
            attempts=0,
            created_at=now
        )

        # Invalidate only previous LOGIN OTPs.
        # Registration OTP records must remain untouched.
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

        db.session.commit()

        # Send the OTP using the existing email service.
        try:
            send_otp_email(user.email, otp_code)
        except Exception:
            current_app.logger.exception(
                "Login OTP email delivery failed"
            )

            return jsonify({
                "message": (
                    "Unable to deliver the login verification code. "
                    "Please try again later."
                )
            }), 503

        # Store only pending authentication information.
        # DO NOT create session["user_id"] here.
        session.clear()
        session["pending_login_user_id"] = user.id
        session["pending_login_otp_id"] = new_otp.id
        session["pending_login_expires"] = int(time.time()) + 300
        session.permanent = True

        return jsonify({
            "status": "otp_required",
            "message": "A login verification code has been sent to your email.",
            "expires_in": 300,
            "retry_after": 60
        }), 200

    except Exception:
        db.session.rollback()
        current_app.logger.exception("Student login failed")

        return jsonify({
            "message": "Unable to log in. Please try again."
        }), 500



@auth_bp.post("/verify-login-otp")
@limiter.limit("10 per minute")
def verify_login_otp():
    data = request.get_json(silent=True)
    
    # An already authenticated student must not use the
    # pending-login OTP verification endpoint again.
    # Preserve their existing authenticated session.
    if session.get("user_id") is not None:
        return jsonify({
            "message": "You are already logged in."
        }), 409


    if not isinstance(data, dict):
        return jsonify({
            "message": "A valid JSON request is required."
        }), 400

    otp_code = data.get("otp")

    if (
        not isinstance(otp_code, str)
        or not re.fullmatch(r"\d{6}", otp_code)
    ):
        return jsonify({
            "message": "Enter a valid six-digit verification code."
        }), 400

    pending_user_id = session.get("pending_login_user_id")
    pending_otp_id = session.get("pending_login_otp_id")
    pending_expires = session.get("pending_login_expires")

    if not all(
        isinstance(value, int) and not isinstance(value, bool)
        for value in (
            pending_user_id,
            pending_otp_id,
            pending_expires
        )
    ):
        session.clear()
        return jsonify({
            "message": "Your login session has expired. Please log in again."
        }), 401

    if int(time.time()) >= pending_expires:
        session.clear()
        return jsonify({
            "message": "Your login session has expired. Please log in again."
        }), 401

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    try:
        user = db.session.get(User, pending_user_id)

        if (
            user is None
            or user.role != "student"
            or not user.is_active
            or not user.is_email_verified
        ):
            session.clear()
            return jsonify({
                "message": "Your account cannot complete login."
            }), 403

        # SQL Server row lock serializes concurrent attempts
        # against this OTP record.
        otp_record = (
            EmailOTP.query
            .filter(
                EmailOTP.id == pending_otp_id,
                EmailOTP.user_id == pending_user_id,
                EmailOTP.purpose == "login"
            )
            .with_for_update()
            .first()
        )

        if otp_record is None or otp_record.consumed_at is not None:
            session.clear()
            return jsonify({
                "message": "This verification code is no longer valid."
            }), 401

        if now >= otp_record.expires_at:
            session.clear()
            return jsonify({
                "message": "This verification code has expired."
            }), 401

        if otp_record.attempts >= 5:
            session.clear()
            return jsonify({
                "message": "Too many incorrect attempts. Please log in again."
            }), 429

        if not verify_otp_hash(
            pending_user_id,
            otp_record.id,
            otp_code,
            otp_record.otp_hash
        ):
            otp_record.attempts += 1
            remaining = 5 - otp_record.attempts
            db.session.commit()

            if remaining == 0:
                session.clear()

            return jsonify({
                "message": "Incorrect verification code.",
                "attempts_remaining": remaining
            }), 400

        # Atomically consume the OTP.
        # Only one concurrent request may succeed.
        result = db.session.execute(
            update(EmailOTP)
            .where(
                EmailOTP.id == otp_record.id,
                EmailOTP.user_id == pending_user_id,
                EmailOTP.purpose == "login",
                EmailOTP.consumed_at.is_(None),
                EmailOTP.attempts < 5,
                EmailOTP.expires_at > now
            )
            .values(consumed_at=now)
        )

        if result.rowcount != 1:
            db.session.rollback()
            session.clear()
            return jsonify({
                "message": "This verification code is no longer valid."
            }), 401

        db.session.commit()

        # Authentication is granted ONLY after OTP verification.
        session.clear()
        session["user_id"] = user.id
        session.permanent = True

        return jsonify({
            "status": "success",
            "message": "Login successful.",
            "user": {
                "id": user.id,
                "email": user.email,
                "role": user.role
            }
        }), 200

    except Exception:
        db.session.rollback()
        current_app.logger.exception(
            "Login OTP verification failed"
        )
        return jsonify({
            "message": "Unable to verify your code. Please try again."
        }), 500


def student_login_required(view_function):
    @wraps(view_function)
    def wrapped_view(*args, **kwargs):
        user_id = session.get("user_id")

        if user_id is None:
            return jsonify({
                "message": "Please log in to continue."
            }), 401

        user = db.session.get(User, user_id)

        if (
            user is None
            or user.role != "student"
            or not user.is_active
            or not user.is_email_verified
        ):
            session.clear()
            return jsonify({
                "message": "Access denied."
            }), 403

        return view_function(*args, **kwargs)

    return wrapped_view


@auth_bp.get("/session")
@student_login_required
def check_student_session():
    user = db.session.get(User, session["user_id"])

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
    session.clear()

    return jsonify({
        "status": "success",
        "message": "Logged out successfully."
    }), 200
