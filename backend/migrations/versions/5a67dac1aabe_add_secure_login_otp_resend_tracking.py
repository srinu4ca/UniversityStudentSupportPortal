
"""Add secure login OTP resend tracking

Revision ID: 5a67dac1aabe
Revises: 1ab8a4123162
Create Date: 2026-11-28 17:31:13.786736

"""

from alembic import op
import sqlalchemy as sa


# Revision identifiers, used by Alembic.
revision = "5a67dac1aabe"
down_revision = "1ab8a4123162"
branch_labels = None
depends_on = None


def upgrade():
    """Add database-backed OTP resend tracking."""

    op.add_column(
        "email_otps",
        sa.Column(
            "resend_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )

    op.add_column(
        "email_otps",
        sa.Column(
            "last_sent_at",
            sa.DateTime(),
            nullable=True,
        ),
    )

    op.create_check_constraint(
        "ck_email_otps_resend_count",
        "email_otps",
        "resend_count >= 0 AND resend_count <= 3",
    )


def downgrade():
    """Remove OTP resend tracking in reverse dependency order."""

    op.drop_constraint(
        "ck_email_otps_resend_count",
        "email_otps",
        type_="check",
    )

    op.drop_column(
        "email_otps",
        "last_sent_at",
    )

    # SQL Server requires the associated default constraint
    # to be removed before dropping this column.
    op.drop_column(
        "email_otps",
        "resend_count",
        mssql_drop_default=True,
    )
