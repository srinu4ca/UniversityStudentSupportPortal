
"""
Seed the default university support service categories.

The script is idempotent: existing categories are preserved,
and only missing categories are inserted.

Usage:
    python -m scripts.seed_support_categories
"""

from sqlalchemy import select

from extensions import db
from models import SupportCategory


DEFAULT_SUPPORT_CATEGORIES = (
    {
        "name": "Academic",
        "description": (
            "Support with academic studies, coursework, "
            "assessments and learning-related concerns."
        ),
    },
    {
        "name": "Financial",
        "description": (
            "Support with financial difficulties, funding "
            "and money-related concerns."
        ),
    },
    {
        "name": "Wellbeing",
        "description": (
            "Support with personal wellbeing, emotional "
            "health and university life."
        ),
    },
    {
        "name": "Disability",
        "description": (
            "Support with accessibility, disabilities "
            "and reasonable adjustments."
        ),
    },
    {
        "name": "Accommodation",
        "description": (
            "Support with student accommodation "
            "and housing-related concerns."
        ),
    },
    {
        "name": "Other",
        "description": (
            "General support enquiries not covered "
            "by another support category."
        ),
    },
)


def seed_support_categories():
    """Insert missing categories in a single transaction."""

    created = 0
    skipped = 0

    try:
        existing_names = {
            name.strip().casefold()
            for name in db.session.scalars(
                select(SupportCategory.name)
            ).all()
        }

        for category_data in DEFAULT_SUPPORT_CATEGORIES:
            name = category_data["name"]
            normalized_name = name.strip().casefold()

            if normalized_name in existing_names:
                skipped += 1
                continue

            category = SupportCategory(
                name=name,
                description=category_data["description"],
                contact_email=None,
                is_active=True,
            )

            db.session.add(category)

            existing_names.add(normalized_name)
            created += 1

        db.session.commit()

        return {
            "created": created,
            "skipped": skipped,
            "configured": len(DEFAULT_SUPPORT_CATEGORIES),
        }

    except Exception:
        db.session.rollback()
        raise


def main():
    """Execute the seed operation using the Flask application."""

    from app import app

    with app.app_context():
        try:
            result = seed_support_categories()

        except Exception:
            app.logger.exception(
                "Support category seeding failed."
            )

            print(
                "Seeding failed. "
                "Database changes have been rolled back."
            )

            return 1

        print("Support category seeding completed.")
        print(f"Configured: {result['configured']}")
        print(f"Created:    {result['created']}")
        print(f"Skipped:    {result['skipped']}")

        return 0


if __name__ == "__main__":
    raise SystemExit(main())
