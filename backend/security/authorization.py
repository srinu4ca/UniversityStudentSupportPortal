
"""
Reusable authentication and role-based access control.

Protected endpoints must validate the authenticated session,
account status and permitted roles before processing requests.
"""

from functools import wraps

from flask import g, jsonify, session

from extensions import db
from models import User


VALID_ROLES = frozenset({"student", "staff", "admin"})


def login_required(view_function):
    """
    Require a valid authenticated user.

    Pending OTP sessions are not authenticated sessions.
    Account status is checked against the database.
    """

    @wraps(view_function)
    def wrapped_view(*args, **kwargs):

        user_id = session.get("user_id")

        # Reject missing or invalid authenticated session IDs.
        if (
            not isinstance(user_id, int)
            or isinstance(user_id, bool)
            or user_id <= 0
        ):
            return jsonify({
                "message": "Please log in to continue."
            }), 401

        # Retrieve the current user from the database.
        user = db.session.get(User, user_id)

        # Reject sessions belonging to deleted accounts.
        if user is None:
            session.clear()

            return jsonify({
                "message": "Please log in to continue."
            }), 401

        # Reject inactive, unverified or invalid-role accounts.
        if (
            not user.is_active
            or not user.is_email_verified
            or user.role not in VALID_ROLES
        ):
            session.clear()

            return jsonify({
                "message": "Access denied."
            }), 403

        if session.get("auth_version", 0) != user.auth_version:
            session.clear()
            return jsonify({"message": "Please log in to continue."}), 401

        # Make the validated user available during this request.
        g.current_user = user

        return view_function(*args, **kwargs)

    return wrapped_view


def roles_required(*allowed_roles):
    """
    Require authentication and at least one permitted role.

    Example:
        @roles_required("admin")

        @roles_required("staff", "admin")
    """

    permitted_roles = frozenset(allowed_roles)

    # Detect invalid permission configuration during development.
    if (
        not permitted_roles
        or not permitted_roles.issubset(VALID_ROLES)
    ):
        raise ValueError(
            "At least one valid role must be specified."
        )

    def decorator(view_function):

        @wraps(view_function)
        @login_required
        def wrapped_view(*args, **kwargs):

            # Never trust a role supplied by the frontend.
            if g.current_user.role not in permitted_roles:
                return jsonify({
                    "message": (
                        "You do not have permission "
                        "to access this resource."
                    )
                }), 403

            return view_function(*args, **kwargs)

        return wrapped_view

    return decorator
