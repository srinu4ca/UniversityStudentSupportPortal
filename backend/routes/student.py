
"""
Student support request API.

Provides authenticated students with access to their own profile,
active support categories and personal support requests.

Internal staff notes are never exposed through this API.
"""

import re
from datetime import timezone

from flask import Blueprint, current_app, g, jsonify, request
from sqlalchemy import select, true, false
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from extensions import db, limiter
from models import StudentProfile, SupportCategory, SupportRequest
from security.authorization import roles_required


student_bp = Blueprint(
    "student",
    __name__,
    url_prefix="/api/student",
)


MAX_SUBJECT_LENGTH = 200
MAX_DESCRIPTION_LENGTH = 5000
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

REQUEST_REFERENCE_PATTERN = re.compile(
    r"SR-[A-F0-9]{32}"
)

ALLOWED_REQUEST_FIELDS = frozenset({
    "category_id",
    "subject",
    "description",
})


def error_response(message, status_code):
    """Return a consistent API error response."""

    return jsonify({
        "status": "error",
        "message": message,
    }), status_code


def get_student_profile():
    """Resolve student identity from the authenticated session."""

    return db.session.scalar(
        select(StudentProfile).where(
            StudentProfile.user_id == g.current_user.id
        )
    )


def utc_isoformat(value):
    """Serialize database timestamps as UTC ISO 8601 values."""

    if value is None:
        return None

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc).isoformat()


def serialize_category(category):
    """Expose only approved category information."""

    return {
        "id": category.id,
        "name": category.name,
        "description": category.description,
        "contact_email": category.contact_email,
    }


def serialize_support_request(case, include_details=False):
    """Serialize student-visible fields using an explicit allowlist."""

    result = {
        "request_reference": case.request_reference,
        "category": case.category.name,
        "subject": case.subject,
        "status": case.status,
        "created_at": utc_isoformat(case.created_at),
        "updated_at": utc_isoformat(case.updated_at),
        "closed_at": utc_isoformat(case.closed_at),
        "is_archived": case.is_archived,
    }

    if include_details:

        assigned_staff = case.assigned_staff

        result["description"] = case.description

        result["assigned_staff"] = (
            {
                "name": (
                    f"{assigned_staff.first_name} "
                    f"{assigned_staff.last_name}"
                ),
                "department": assigned_staff.department,
            }
            if assigned_staff is not None
            else None
        )

    return result


def database_error_response():
    """Roll back failed transactions without exposing SQL details."""

    db.session.rollback()

    current_app.logger.error(
        "Database operation failed in student API: %s",
        request.endpoint,
    )

    return error_response(
        "Unable to complete your request. Please try again later.",
        500,
    )


@student_bp.after_request
def prevent_sensitive_response_caching(response):
    """Prevent browsers and shared caches storing student API data."""

    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"

    return response


@student_bp.get("/profile")
@roles_required("student")
def get_profile():
    """Retrieve the authenticated student's own profile."""

    try:
        profile = get_student_profile()

        if profile is None:
            return error_response(
                "Student profile is unavailable.",
                404,
            )

        return jsonify({
            "status": "success",
            "profile": {
                "student_id": profile.student_id,
                "first_name": profile.first_name,
                "middle_name": profile.middle_name,
                "last_name": profile.last_name,
                "email": g.current_user.email,
                "course": profile.course,
                "semester": profile.semester,
            },
        }), 200

    except SQLAlchemyError:
        return database_error_response()


@student_bp.get("/support-categories")
@roles_required("student")
def get_support_categories():
    """Retrieve active support categories from the database."""

    try:
        if get_student_profile() is None:
            return error_response(
                "Student profile is unavailable.",
                404,
            )

        categories = db.session.scalars(
            select(SupportCategory)
            .where(SupportCategory.is_active == true())
            .order_by(SupportCategory.id)
        ).all()

        return jsonify({
            "status": "success",
            "categories": [
                serialize_category(category)
                for category in categories
            ],
        }), 200

    except SQLAlchemyError:
        return database_error_response()


@student_bp.post("/support-requests")
@roles_required("student")
@limiter.limit("10 per hour")
def create_support_request():
    """Create a support request for the authenticated student."""

    # Reject cross-origin submissions from untrusted websites.
    trusted_origin = current_app.config.get(
        "STUDENT_FRONTEND_ORIGIN"
    )

    if (
        not trusted_origin
        or request.headers.get("Origin") != trusted_origin
    ):
        return error_response(
            "Request origin is not permitted.",
            403,
        )

    # Reject ordinary HTML form submissions.
    if not request.is_json:
        return error_response(
            "Content-Type must be application/json.",
            415,
        )

    # Bound the request body before JSON parsing.
    max_body_size = 64 * 1024

    if (
        request.content_length is not None
        and request.content_length > max_body_size
    ):
        return error_response(
            "Request body is too large.",
            413,
        )

    request.max_content_length = max_body_size

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return error_response(
            "A valid JSON object is required.",
            400,
        )

    # Prevent mass assignment and unexpected input fields.
    if set(data) != ALLOWED_REQUEST_FIELDS:
        return error_response(
            "Only category_id, subject and description are permitted "
            "and all three fields are required.",
            400,
        )

    category_id = data["category_id"]
    subject = data["subject"]
    description = data["description"]

    if (
        not isinstance(category_id, int)
        or isinstance(category_id, bool)
        or category_id <= 0
        or category_id > 2147483647
    ):
        return error_response(
            "Please select a valid support category.",
            400,
        )

    if not isinstance(subject, str):
        return error_response(
            "Subject must be text.",
            400,
        )

    if not isinstance(description, str):
        return error_response(
            "Description must be text.",
            400,
        )

    subject = subject.strip()
    description = description.strip()

    # SQL Server NVARCHAR lengths are measured in UTF-16 units.
    try:
        subject_length = len(subject.encode("utf-16-le")) // 2
        description_length = len(
            description.encode("utf-16-le")
        ) // 2

    except UnicodeEncodeError:
        return error_response(
            "Invalid text encoding.",
            400,
        )

    if not subject or subject_length > MAX_SUBJECT_LENGTH:
        return error_response(
            f"Subject must contain between 1 and "
            f"{MAX_SUBJECT_LENGTH} characters.",
            400,
        )

    if (
        not description
        or description_length > MAX_DESCRIPTION_LENGTH
    ):
        return error_response(
            f"Description must contain between 1 and "
            f"{MAX_DESCRIPTION_LENGTH} characters.",
            400,
        )

    if "\x00" in subject or "\x00" in description:
        return error_response(
            "Invalid characters in request text.",
            400,
        )

    try:
        profile = get_student_profile()

        if profile is None:
            return error_response(
                "Student profile is unavailable.",
                404,
            )

        category = db.session.scalar(
            select(SupportCategory).where(
                SupportCategory.id == category_id,
                SupportCategory.is_active == true(),
            )
        )

        if category is None:
            return error_response(
                "The selected support category is unavailable.",
                400,
            )

        # Ownership and initial case state are controlled by Flask.
        support_request = SupportRequest(
            student_profile_id=profile.id,
            category_id=category.id,
            subject=subject,
            description=description,
            status="New",
            assigned_staff_id=None,
            is_archived=False,
        )

        db.session.add(support_request)
        db.session.flush()

        result = serialize_support_request(
            support_request,
            include_details=True,
        )

        db.session.commit()

        return jsonify({
            "status": "success",
            "message": "Support request submitted successfully.",
            "request": result,
        }), 201

    except SQLAlchemyError:
        return database_error_response()


@student_bp.get("/support-requests")
@roles_required("student")
def get_support_requests():
    """Retrieve a paginated list of the student's own requests."""

    page = request.args.get("page", "1")
    per_page = request.args.get(
        "per_page",
        str(DEFAULT_PAGE_SIZE),
    )

    if (
        not re.fullmatch(r"[0-9]{1,6}", page)
        or not re.fullmatch(r"[0-9]{1,3}", per_page)
    ):
        return error_response(
            "Invalid pagination parameters.",
            400,
        )

    page = int(page)
    per_page = int(per_page)

    if page < 1 or not 1 <= per_page <= MAX_PAGE_SIZE:
        return error_response(
            "Invalid pagination parameters.",
            400,
        )

    try:
        profile = get_student_profile()

        if profile is None:
            return error_response(
                "Student profile is unavailable.",
                404,
            )

        statement = (
            select(SupportRequest)
            .options(
                joinedload(SupportRequest.category)
            )
            .where(
                SupportRequest.student_profile_id == profile.id,
                SupportRequest.is_archived == false(),
            )
            .order_by(
                SupportRequest.updated_at.desc(),
                SupportRequest.id.desc(),
            )
        )

        pagination = db.paginate(
            statement,
            page=page,
            per_page=per_page,
            max_per_page=MAX_PAGE_SIZE,
            error_out=False,
        )

        return jsonify({
            "status": "success",
            "requests": [
                serialize_support_request(case)
                for case in pagination.items
            ],
            "pagination": {
                "page": pagination.page,
                "per_page": pagination.per_page,
                "total": pagination.total,
                "pages": pagination.pages,
                "has_next": pagination.has_next,
                "has_prev": pagination.has_prev,
            },
        }), 200

    except SQLAlchemyError:
        return database_error_response()


@student_bp.get("/support-requests/<string:reference>")
@roles_required("student")
def get_support_request_details(reference):
    """Retrieve one case only when it belongs to the student."""

    if not REQUEST_REFERENCE_PATTERN.fullmatch(reference):
        return error_response(
            "Support request not found.",
            404,
        )

    try:
        profile = get_student_profile()

        if profile is None:
            return error_response(
                "Student profile is unavailable.",
                404,
            )

        # Ownership is enforced within the database query.
        support_request = db.session.scalar(
            select(SupportRequest)
            .options(
                joinedload(SupportRequest.category),
                joinedload(SupportRequest.assigned_staff),
            )
            .where(
                SupportRequest.request_reference == reference,
                SupportRequest.student_profile_id == profile.id,
                SupportRequest.is_archived == false(),
            )
        )

        if support_request is None:
            return error_response(
                "Support request not found.",
                404,
            )

        return jsonify({
            "status": "success",
            "request": serialize_support_request(
                support_request,
                include_details=True,
            ),
        }), 200

    except SQLAlchemyError:
        return database_error_response()
